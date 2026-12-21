"""Task pages. Every page needs a login, is never cached, and works without JavaScript.

Dates and times are shown in ``DJ_TASKS_TIME_ZONE``, whatever the site's TIME_ZONE is.

Buttons POST to small action views, which then go back to the page they came from
(the ``next`` field), so one tap does one thing.
"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import days
from .forms import AreaForm, CaptureForm, NextFilterForm, StepForm, TaskForm
from .models import Area, Task


def page(view):
    @login_required
    @never_cache
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        # Show every date and time on these pages in the tasks time zone. Without this, Django's
        # date/time template filters turn them back into the site's TIME_ZONE (UTC in toolkit).
        with timezone.override(days.get_zone()):
            return view(request, *args, **kwargs)

    return wrapper


def safe_next(request, target):
    return url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure())


def go_back(request, default="dj_tasks:today"):
    target = request.POST.get("next", "")
    if safe_next(request, target):
        return redirect(target)
    return redirect(default)


def own_task(request, pk, **filters):
    return get_object_or_404(Task, pk=pk, user=request.user, **filters)


def minutes_text(minutes):
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def nav_counts(user):
    return {"inbox_count": Task.objects.filter(user=user, parent__isnull=True, status=Task.Status.INBOX).count()}


def time_panel(tasks, today):
    """Today's calendar events and free time, or None without dj-google-calendar."""
    events = days.day_events(today)
    if events is None:
        return None
    zone = days.get_zone()
    gaps, free_minutes = days.free_time(today, events)
    planned = sum(t.estimate_minutes or 0 for t in tasks)
    return {
        "events": [
            {
                "title": e.summary or "(no title)",
                "all_day": e.all_day,
                "start": e.start_at.astimezone(zone),
                "end": e.end_at.astimezone(zone),
            }
            for e in events
        ],
        "gaps": gaps,
        "free": minutes_text(free_minutes),
        "planned": minutes_text(planned),
        "unestimated": sum(1 for t in tasks if not t.estimate_minutes),
        "over": planned > free_minutes,
    }


@page
@require_GET
def today(request):
    day = days.local_today()
    moved = days.rollover(day, user=request.user)
    if moved:
        messages.info(request, f"{moved} unfinished task{'s' if moved != 1 else ''} moved on to today. That's fine.")
    tasks = list(days.today_tasks(request.user, day))
    done = days.done_today(request.user, day)
    context = {
        "day": day,
        "tasks": tasks,
        "limit": days.today_limit(),
        "done_tasks": [t for t in done if not t.is_step],
        "steps_done": sum(1 for t in done if t.is_step),
        "capture_form": CaptureForm(),
        "time": time_panel(tasks, day),
        **nav_counts(request.user),
    }
    return render(request, "dj_tasks/today.html", context)


@page
@require_http_methods(["GET", "POST"])
def capture(request):
    """One box. GET gives a page to bookmark on a phone; POST saves to the Inbox."""
    form = CaptureForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            Task.objects.create(user=request.user, title=form.cleaned_data["title"])
            messages.success(request, "Saved to Inbox.")
            if request.POST.get("next"):
                return go_back(request)
            return redirect("dj_tasks:capture")
    return render(request, "dj_tasks/capture.html", {"form": form, **nav_counts(request.user)})


@page
@require_GET
def inbox(request):
    tasks = Task.objects.filter(user=request.user, parent__isnull=True, status=Task.Status.INBOX).order_by(
        "created_at", "pk"
    )
    return render(
        request,
        "dj_tasks/inbox.html",
        {"tasks": tasks, "capture_form": CaptureForm(), **nav_counts(request.user)},
    )


@page
@require_GET
def next_list(request):
    """Next tasks not on Today, filtered by what I have right now. Waiting tasks below."""
    day = days.local_today()
    form = NextFilterForm(request.GET or None, user=request.user)
    tasks = (
        Task.objects.filter(user=request.user, parent__isnull=True, status=Task.Status.NEXT)
        .exclude(planned_for=day)
        .select_related("area")
        .order_by("-is_frog", "due_date", "created_at", "pk")
    )
    if form.is_valid():
        if form.cleaned_data["area"]:
            tasks = tasks.filter(area=form.cleaned_data["area"])
        if form.cleaned_data["energy"]:
            tasks = tasks.filter(Q(energy=form.cleaned_data["energy"]) | Q(energy=""))
        if form.cleaned_data["minutes"]:
            tasks = tasks.filter(estimate_minutes__lte=form.cleaned_data["minutes"])
    waiting = Task.objects.filter(user=request.user, parent__isnull=True, status=Task.Status.WAITING)
    context = {
        "tasks": tasks,
        "waiting": waiting,
        "form": form,
        "today_full": days.today_tasks(request.user, day).count() >= days.today_limit(),
        **nav_counts(request.user),
    }
    return render(request, "dj_tasks/next.html", context)


@page
@require_http_methods(["GET", "POST"])
def task_edit(request, pk):
    task = own_task(request, pk, parent__isnull=True)
    form = TaskForm(request.POST or None, instance=task, user=request.user)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        if task.status != Task.Status.NEXT and task.status != Task.Status.DONE:
            task.planned_for = None
        if task.status == Task.Status.DONE and task.completed_at is None:
            task.completed_at = timezone.now()
        elif task.status != Task.Status.DONE:
            task.completed_at = None
        task.save()
        messages.success(request, "Saved.")
        return go_back(request, default=reverse("dj_tasks:edit", args=[task.pk]))
    back = request.GET.get("next", "")
    context = {
        "task": task,
        "back": back if safe_next(request, back) else "",
        "form": form,
        "steps": task.ordered_steps(),
        "step_form": StepForm(),
        **nav_counts(request.user),
    }
    return render(request, "dj_tasks/task_edit.html", context)


@page
@require_POST
def task_today(request, pk):
    task = own_task(request, pk, parent__isnull=True)
    day = days.local_today()
    planned = days.today_tasks(request.user, day)
    limit = days.today_limit()
    if task.planned_for == day and task.status == Task.Status.NEXT:
        messages.info(request, "Already on Today.")
    elif task.status == Task.Status.INBOX and not task.next_action:
        messages.error(request, "Give it a first step before putting it on Today.")
    elif planned.count() >= limit:
        messages.error(request, f"Today already has {limit} tasks. Finish one or take one off first.")
    else:
        task.status = Task.Status.NEXT
        task.planned_for = day
        task.position = (planned.aggregate(top=Max("position"))["top"] or 0) + 1
        task.save(update_fields=["status", "planned_for", "position", "updated_at"])
        messages.success(request, f"On Today: {task.title}")
    return go_back(request)


@page
@require_POST
def task_unplan(request, pk):
    task = own_task(request, pk, parent__isnull=True)
    task.planned_for = None
    task.save(update_fields=["planned_for", "updated_at"])
    messages.info(request, f"Off Today: {task.title}")
    return go_back(request)


@page
@require_POST
def task_done(request, pk):
    task = own_task(request, pk)
    task.mark_done()
    messages.success(request, f"Done: {task.title} 🎉")
    return go_back(request)


@page
@require_POST
def task_undo(request, pk):
    task = own_task(request, pk)
    task.mark_not_done()
    if not task.is_step and task.planned_for is None:
        task.planned_for = days.local_today()
        task.save(update_fields=["planned_for", "updated_at"])
    messages.info(request, f"Not done yet: {task.title}")
    return go_back(request)


@page
@require_POST
def task_drop(request, pk):
    task = own_task(request, pk, parent__isnull=True)
    task.status = Task.Status.DROPPED
    task.planned_for = None
    task.save(update_fields=["status", "planned_for", "updated_at"])
    messages.info(request, f"Dropped: {task.title}")
    return go_back(request)


@page
@require_POST
def step_add(request, pk):
    task = own_task(request, pk, parent__isnull=True)
    form = StepForm(request.POST)
    if form.is_valid():
        top = task.steps.aggregate(top=Max("position"))["top"] or 0
        Task.objects.create(
            user=request.user,
            parent=task,
            title=form.cleaned_data["title"],
            status=Task.Status.NEXT,
            area=task.area,
            position=top + 1,
        )
    else:
        messages.error(request, "A step needs a few words.")
    return redirect("dj_tasks:edit", pk=task.pk)


@page
@require_POST
def step_delete(request, pk):
    step = own_task(request, pk, parent__isnull=False)
    parent_pk = step.parent_id
    step.delete()
    return redirect("dj_tasks:edit", pk=parent_pk)


@page
@require_http_methods(["GET", "POST"])
def areas(request):
    form = AreaForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Area added: {form.instance.name}")
        return redirect("dj_tasks:areas")
    context = {"areas": Area.objects.filter(user=request.user), "form": form, **nav_counts(request.user)}
    return render(request, "dj_tasks/areas.html", context)


@page
@require_POST
def area_archive(request, pk):
    area = get_object_or_404(Area, pk=pk, user=request.user)
    area.is_archived = not area.is_archived
    area.save(update_fields=["is_archived"])
    return redirect("dj_tasks:areas")
