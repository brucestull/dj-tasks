"""Days, rollover and free time.

"Today" is the date in ``DJ_TASKS_TIME_ZONE`` (default: ``TIME_ZONE``), so a site
that runs in UTC still starts a new day at the user's midnight.
"""

from datetime import datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.apps import apps
from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import Task

DEFAULT_TODAY_LIMIT = 5


def get_zone():
    name = getattr(settings, "DJ_TASKS_TIME_ZONE", None) or settings.TIME_ZONE
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return dt_timezone.utc


def local_now():
    return timezone.now().astimezone(get_zone())


def local_today():
    return local_now().date()


def today_limit():
    return int(getattr(settings, "DJ_TASKS_TODAY_LIMIT", DEFAULT_TODAY_LIMIT))


def day_bounds(day):
    """Start and end of ``day`` (midnight to midnight) as aware datetimes."""
    zone = get_zone()
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
    return start, end


def _clock(name, default):
    value = getattr(settings, name, default)
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def rollover(today=None, user=None):
    """Move unfinished tasks from earlier days onto ``today``. Returns how many moved.

    Quietly: nothing is marked overdue. ``rollover_count`` goes up by one per move,
    so the weekly review can spot tasks that keep slipping.
    """
    today = today or local_today()
    tasks = Task.objects.filter(parent__isnull=True, status=Task.Status.NEXT, planned_for__lt=today)
    if user is not None:
        tasks = tasks.filter(user=user)
    return tasks.update(planned_for=today, rollover_count=F("rollover_count") + 1)


def today_tasks(user, today):
    return Task.objects.filter(
        user=user, parent__isnull=True, status=Task.Status.NEXT, planned_for=today
    ).select_related("area").order_by("-is_frog", "position", "pk")


def done_today(user, today):
    start, end = day_bounds(today)
    return Task.objects.filter(
        user=user, status=Task.Status.DONE, completed_at__gte=start, completed_at__lt=end
    ).order_by("completed_at")


def calendar_model():
    """dj-google-calendar's CalendarEvent, or None when that app is not installed."""
    try:
        return apps.get_model("dj_google_calendar", "CalendarEvent")
    except LookupError:
        return None


def day_events(day):
    """Calendar events that touch ``day``, or None when there is no calendar app."""
    model = calendar_model()
    if model is None:
        return None
    start, end = day_bounds(day)
    return list(model.objects.filter(start_at__lt=end, end_at__gt=start).order_by("start_at", "end_at"))


def free_time(day, events, now=None):
    """Free gaps between DJ_TASKS_DAY_START and DJ_TASKS_DAY_END (default 08:00-22:00).

    All-day events don't count as busy (birthdays, reminders). For today, time that
    has already passed is not free. Returns ``(gaps, free_minutes)``; each gap is a
    ``(start, end)`` pair of aware datetimes in the tasks time zone.
    """
    zone = get_zone()
    window_start = datetime.combine(day, _clock("DJ_TASKS_DAY_START", "08:00"), tzinfo=zone)
    window_end = datetime.combine(day, _clock("DJ_TASKS_DAY_END", "22:00"), tzinfo=zone)
    now = (now or timezone.now()).astimezone(zone)
    cursor = max(window_start, now)
    gaps = []
    busy = sorted((e.start_at.astimezone(zone), e.end_at.astimezone(zone)) for e in events if not e.all_day)
    for start, end in busy:
        if end <= cursor:
            continue
        if start >= window_end:
            break
        if start > cursor:
            gaps.append((cursor, start))
        cursor = end
    if cursor < window_end:
        gaps.append((cursor, window_end))
    minutes = sum(int((end - start).total_seconds() // 60) for start, end in gaps)
    return gaps, minutes
