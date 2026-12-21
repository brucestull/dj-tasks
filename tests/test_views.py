from datetime import datetime, time, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from dj_tasks import days, views
from dj_tasks.models import Area, Task
from tests.fake_calendar.models import CalendarEvent


class Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("tiny")
        self.other = get_user_model().objects.create_user("other")
        self.client.force_login(self.user)
        self.today = days.local_today()

    def task(self, title="Task", **fields):
        fields.setdefault("user", self.user)
        return Task.objects.create(title=title, **fields)

    def planned(self, title="Planned", **fields):
        return self.task(title, status="next", planned_for=self.today, first_step="Start", **fields)

    def post(self, name, pk=None, data=None, **kwargs):
        url = reverse(f"dj_tasks:{name}", args=[pk] if pk else [])
        return self.client.post(url, data or {}, **kwargs)

    def messages(self, response):
        return [str(m) for m in response.context["messages"]] if response.context else []


class AccessTests(Base):
    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("admin:login"), response["Location"])

    def test_never_cached(self):
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertIn("no-cache", response["Cache-Control"])

    def test_other_users_tasks_are_404(self):
        theirs = self.task(user=self.other)
        self.assertEqual(self.client.get(reverse("dj_tasks:edit", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.post("done", theirs.pk).status_code, 404)
        area = Area.objects.create(user=self.other, name="Theirs")
        self.assertEqual(self.post("area-archive", area.pk).status_code, 404)

    def test_actions_are_post_only(self):
        task = self.task()
        self.assertEqual(self.client.get(reverse("dj_tasks:done", args=[task.pk])).status_code, 405)
        self.assertEqual(self.client.post(reverse("dj_tasks:today")).status_code, 405)

    def test_page_fits_above_mobile_keyboard(self):
        # Chrome on Android otherwise lets the on-screen keyboard cover the bottom of the page.
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertContains(
            response,
            '<meta name="viewport" content="width=device-width, initial-scale=1, interactive-widget=resizes-content">',
            html=False,
        )
        self.assertContains(response, "env(safe-area-inset-bottom)")

    def test_minutes_text(self):
        self.assertEqual(views.minutes_text(95), "1h 35m")
        self.assertEqual(views.minutes_text(120), "2h")
        self.assertEqual(views.minutes_text(40), "40m")


class TodayTests(Base):
    def test_empty_today(self):
        with mock.patch("dj_tasks.views.days.day_events", return_value=None):
            response = self.client.get(reverse("dj_tasks:today"))
        self.assertContains(response, "Nothing on Today yet")
        self.assertContains(response, "Nothing yet. Small steps count.")
        self.assertIsNone(response.context["time"])
        self.assertNotContains(response, "Free today")

    def test_today_list_frog_first_and_next_step(self):
        plain = self.planned("Plain", position=1)
        frog = self.planned("Frog", is_frog=True, position=2, estimate_minutes=30)
        step = self.task("Open the box", parent=plain, status="next")
        self.planned("Steps finished", position=3)
        finished = Task.objects.get(title="Steps finished")
        self.task("Only step", parent=finished, status="done")
        self.task("Tomorrow", status="next", planned_for=self.today + timedelta(1))
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertEqual([t.title for t in response.context["tasks"]], ["Frog", "Plain", "Steps finished"])
        self.assertContains(response, "Next: <b>Open the box</b>", html=False)
        self.assertContains(response, "All steps done. Finish it?")
        self.assertContains(response, reverse("dj_tasks:done", args=[step.pk]))
        self.assertContains(response, "🐸")
        self.assertEqual(frog.pk, response.context["tasks"][0].pk)

    def test_rollover_message(self):
        self.task("Old", status="next", planned_for=self.today - timedelta(1))
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertIn("1 unfinished task moved on to today. That's fine.", self.messages(response))
        self.task("Old 2", status="next", planned_for=self.today - timedelta(1))
        self.task("Old 3", status="next", planned_for=self.today - timedelta(2))
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertIn("2 unfinished tasks moved on to today. That's fine.", self.messages(response))

    def test_done_today_section(self):
        done = self.planned("Finished")
        done.mark_done()
        parent = self.planned("Parent")
        self.task("Step", parent=parent, status="next").mark_done()
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertEqual(response.context["done_tasks"], [done])
        self.assertEqual(response.context["steps_done"], 1)
        self.assertContains(response, "1 step finished today.")

    def test_time_panel(self):
        self.planned("Big", estimate_minutes=900)
        self.planned("No estimate")
        zone = days.get_zone()
        start = datetime.combine(self.today, time(23, 0), tzinfo=zone)
        CalendarEvent.objects.create(summary="", start_at=start, end_at=start + timedelta(minutes=30))
        CalendarEvent.objects.create(
            summary="Birthday",
            all_day=True,
            start_at=datetime.combine(self.today, time.min, tzinfo=zone),
            end_at=datetime.combine(self.today + timedelta(1), time.min, tzinfo=zone),
        )
        response = self.client.get(reverse("dj_tasks:today"))
        panel = response.context["time"]
        self.assertTrue(panel["over"])
        self.assertEqual(panel["planned"], "15h")
        self.assertEqual(panel["unestimated"], 1)
        self.assertEqual([e["title"] for e in panel["events"]], ["Birthday", "(no title)"])
        self.assertContains(response, "planned more than your free time")
        self.assertContains(response, "All day")

    def test_times_show_in_tasks_time_zone(self):
        # The site runs in UTC (tests.settings.TIME_ZONE); tasks use America/New_York.
        zone = days.get_zone()
        start = datetime.combine(self.today, time(9, 0), tzinfo=zone)
        CalendarEvent.objects.create(summary="Dentist", start_at=start, end_at=start + timedelta(minutes=30))
        response = self.client.get(reverse("dj_tasks:today"))
        self.assertContains(response, "9:00 AM–9:30 AM · Dentist")
        self.assertNotContains(response, "2:00 PM–2:30 PM")

    def test_time_panel_with_room_and_gaps(self):
        self.planned("Small", estimate_minutes=5)
        with mock.patch("dj_tasks.views.days.free_time", return_value=([("a", "b")], 600)), mock.patch(
            "dj_tasks.views.days.day_events", return_value=[]
        ):
            response = self.client.get(reverse("dj_tasks:today"))
        self.assertFalse(response.context["time"]["over"])
        self.assertContains(response, "No calendar events today.")
        self.assertContains(response, "Free:")


class CaptureTests(Base):
    def test_capture_page(self):
        response = self.client.get(reverse("dj_tasks:capture"))
        self.assertContains(response, "autofocus")

    def test_capture_back_to_page(self):
        response = self.post("capture", data={"title": "Buy stamps", "next": reverse("dj_tasks:inbox")})
        self.assertRedirects(response, reverse("dj_tasks:inbox"))
        task = Task.objects.get()
        self.assertEqual((task.title, task.status, task.user), ("Buy stamps", "inbox", self.user))

    def test_capture_page_stays(self):
        response = self.post("capture", data={"title": "Buy stamps"}, follow=True)
        self.assertRedirects(response, reverse("dj_tasks:capture"))
        self.assertIn("Saved to Inbox.", self.messages(response))

    def test_unsafe_next_goes_to_today(self):
        response = self.post("capture", data={"title": "x", "next": "https://evil.example/"})
        self.assertRedirects(response, reverse("dj_tasks:today"), fetch_redirect_response=False)

    def test_empty_capture(self):
        response = self.post("capture", data={"title": ""})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Task.objects.exists())


class InboxAndNextTests(Base):
    def test_inbox(self):
        self.task("New thing")
        self.task("Not inbox", status="next")
        response = self.client.get(reverse("dj_tasks:inbox"))
        self.assertEqual([t.title for t in response.context["tasks"]], ["New thing"])
        self.assertContains(response, "Inbox (1)")

    def test_empty_inbox(self):
        self.assertContains(self.client.get(reverse("dj_tasks:inbox")), "Inbox is empty")

    def test_next_filters(self):
        home = Area.objects.create(user=self.user, name="Home")
        quick = self.task("Quick low", status="next", area=home, energy="low", estimate_minutes=10, first_step="Go")
        self.task("Any energy", status="next", area=home, estimate_minutes=10, first_step="Go")
        self.task("Long", status="next", area=home, energy="low", estimate_minutes=120, first_step="Go")
        self.task("High", status="next", area=home, energy="high", estimate_minutes=5, first_step="Go")
        self.task("Elsewhere", status="next", energy="low", estimate_minutes=5, first_step="Go")
        self.planned("On today")
        self.task("Waiting on Bob", status="waiting")
        url = reverse("dj_tasks:next")
        everything = self.client.get(url)
        self.assertEqual(len(everything.context["tasks"]), 5)
        self.assertContains(everything, "Waiting on Bob")
        response = self.client.get(url, {"area": home.pk, "energy": "low", "minutes": 30})
        self.assertEqual({t.title for t in response.context["tasks"]}, {quick.title, "Any energy"})
        blank = self.client.get(url, {"area": "", "energy": "", "minutes": ""})
        self.assertEqual(len(blank.context["tasks"]), 5)
        bad = self.client.get(url, {"minutes": 0})
        self.assertEqual(len(bad.context["tasks"]), 5)
        self.assertFalse(everything.context["today_full"])

    @override_settings(DJ_TASKS_TODAY_LIMIT=1)
    def test_next_when_today_full(self):
        self.planned()
        self.task("Later", status="next", first_step="Go")
        response = self.client.get(reverse("dj_tasks:next"))
        self.assertTrue(response.context["today_full"])
        self.assertContains(response, "Today is full")
        self.assertNotContains(response, "Add to Today")

    def test_empty_next(self):
        self.assertContains(self.client.get(reverse("dj_tasks:next")), "No Next tasks match.")


class EditTests(Base):
    def form(self, **overrides):
        data = {"title": "Taxes", "status": "inbox", "first_step": "", "notes": ""}
        data.update(overrides)
        return data

    def test_get_with_safe_and_unsafe_back(self):
        task = self.task("Taxes", rollover_count=3)
        url = reverse("dj_tasks:edit", args=[task.pk])
        response = self.client.get(url, {"next": reverse("dj_tasks:inbox")})
        self.assertEqual(response.context["back"], reverse("dj_tasks:inbox"))
        self.assertContains(response, "moved on 3 times")
        self.assertContains(response, "No steps.")
        self.assertEqual(self.client.get(url, {"next": "https://evil.example/"}).context["back"], "")

    def test_steps_are_not_edited_here(self):
        parent = self.task()
        step = self.task("Step", parent=parent)
        self.assertEqual(self.client.get(reverse("dj_tasks:edit", args=[step.pk])).status_code, 404)

    def test_next_needs_a_first_step(self):
        task = self.task("Taxes")
        response = self.post("edit", task.pk, self.form(status="next"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Write the very first step")

    def test_next_with_steps_needs_no_first_step(self):
        task = self.task("Taxes")
        self.task("Find the W-2", parent=task, status="next")
        response = self.post("edit", task.pk, self.form(status="next", next=reverse("dj_tasks:inbox")))
        self.assertRedirects(response, reverse("dj_tasks:inbox"))
        self.assertEqual(Task.objects.get(pk=task.pk).status, "next")

    def test_save_without_back_stays_on_page(self):
        task = self.task("Taxes")
        response = self.post("edit", task.pk, self.form(status="next", first_step="Find the W-2"))
        self.assertRedirects(response, reverse("dj_tasks:edit", args=[task.pk]))

    def test_area_must_be_mine_and_active(self):
        task = self.task("Taxes")
        theirs = Area.objects.create(user=self.other, name="Theirs")
        response = self.post("edit", task.pk, self.form(area=theirs.pk))
        self.assertIn("area", response.context["form"].errors)

    def test_waiting_takes_it_off_today(self):
        task = self.planned()
        self.post("edit", task.pk, self.form(status="waiting"))
        task.refresh_from_db()
        self.assertIsNone(task.planned_for)

    def test_done_and_back(self):
        task = self.planned()
        self.post("edit", task.pk, self.form(status="done"))
        task.refresh_from_db()
        first_completed = task.completed_at
        self.assertIsNotNone(first_completed)
        self.assertEqual(task.planned_for, self.today)
        self.post("edit", task.pk, self.form(status="done", title="Renamed"))
        task.refresh_from_db()
        self.assertEqual(task.completed_at, first_completed)
        self.post("edit", task.pk, self.form(status="next", first_step="Again"))
        task.refresh_from_db()
        self.assertIsNone(task.completed_at)
        self.assertContains(self.client.get(reverse("dj_tasks:edit", args=[task.pk])), "Done</button>")
        task.mark_done()
        self.assertContains(self.client.get(reverse("dj_tasks:edit", args=[task.pk])), "Not done</button>")


class ActionTests(Base):
    def test_add_to_today(self):
        first = self.task("First", status="next", first_step="Go")
        second = self.task("Second", status="waiting")
        self.post("today-add", first.pk)
        self.post("today-add", second.pk)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.planned_for, first.position), (self.today, 1))
        self.assertEqual((second.status, second.position), ("next", 2))

    def test_add_to_today_already_there(self):
        task = self.planned()
        response = self.post("today-add", task.pk, follow=True)
        self.assertIn("Already on Today.", self.messages(response))

    def test_inbox_task_needs_next_action(self):
        task = self.task("Vague")
        response = self.post("today-add", task.pk, follow=True)
        self.assertIn("Give it a first step before putting it on Today.", self.messages(response))
        task.refresh_from_db()
        self.assertIsNone(task.planned_for)

    def test_inbox_task_with_first_step_goes_on_today(self):
        task = self.task("Clear", first_step="Do it")
        self.post("today-add", task.pk)
        task.refresh_from_db()
        self.assertEqual((task.status, task.planned_for), ("next", self.today))

    @override_settings(DJ_TASKS_TODAY_LIMIT=1)
    def test_today_limit(self):
        self.planned()
        task = self.task("One more", status="next", first_step="Go")
        response = self.post("today-add", task.pk, {"next": reverse("dj_tasks:next")}, follow=True)
        self.assertRedirects(response, reverse("dj_tasks:next"))
        self.assertIn("Today already has 1 tasks. Finish one or take one off first.", self.messages(response))

    def test_unplan(self):
        task = self.planned()
        self.post("unplan", task.pk)
        task.refresh_from_db()
        self.assertIsNone(task.planned_for)

    def test_done_and_undo(self):
        task = self.planned()
        response = self.post("done", task.pk, follow=True)
        self.assertIn("Done: Planned 🎉", self.messages(response))
        self.post("undo", task.pk)
        task.refresh_from_db()
        self.assertEqual((task.status, task.planned_for), ("next", self.today))

    def test_undo_puts_unplanned_task_back_on_today(self):
        task = self.task("Was done", status="done")
        self.post("undo", task.pk)
        task.refresh_from_db()
        self.assertEqual(task.planned_for, self.today)

    def test_step_done_and_undo(self):
        parent = self.planned()
        step = self.task("Step", parent=parent, status="next")
        self.post("done", step.pk)
        step.refresh_from_db()
        self.assertTrue(step.is_done)
        self.post("undo", step.pk)
        step.refresh_from_db()
        self.assertEqual((step.status, step.planned_for), ("next", None))

    def test_drop(self):
        task = self.planned()
        self.post("drop", task.pk)
        task.refresh_from_db()
        self.assertEqual((task.status, task.planned_for), ("dropped", None))

    def test_steps(self):
        area = Area.objects.create(user=self.user, name="Home")
        task = self.task("Clean", area=area)
        response = self.post("step-add", task.pk, {"title": "Clear the table"})
        self.assertRedirects(response, reverse("dj_tasks:edit", args=[task.pk]))
        self.post("step-add", task.pk, {"title": "Wipe it"})
        steps = list(task.ordered_steps())
        self.assertEqual([(s.title, s.position, s.status, s.area) for s in steps], [
            ("Clear the table", 1, "next", area),
            ("Wipe it", 2, "next", area),
        ])
        steps[0].mark_done()
        page = self.client.get(reverse("dj_tasks:edit", args=[task.pk]))
        self.assertContains(page, 'class="done"')
        response = self.post("step-delete", steps[0].pk)
        self.assertRedirects(response, reverse("dj_tasks:edit", args=[task.pk]))
        self.assertEqual(task.steps.count(), 1)

    def test_empty_step(self):
        task = self.task()
        response = self.post("step-add", task.pk, {"title": ""}, follow=True)
        self.assertIn("A step needs a few words.", self.messages(response))
        self.assertFalse(task.steps.exists())


class AreaTests(Base):
    def test_add_and_archive(self):
        url = reverse("dj_tasks:areas")
        self.assertContains(self.client.get(url), "No areas yet.")
        response = self.client.post(url, {"name": "Homelab", "color": "#198754", "sort_order": 1}, follow=True)
        self.assertIn("Area added: Homelab", self.messages(response))
        area = Area.objects.get()
        self.assertEqual(area.user, self.user)
        self.post("area-archive", area.pk)
        area.refresh_from_db()
        self.assertTrue(area.is_archived)
        self.assertContains(self.client.get(url), "Restore")
        self.post("area-archive", area.pk)
        area.refresh_from_db()
        self.assertFalse(area.is_archived)

    def test_duplicate_name(self):
        Area.objects.create(user=self.user, name="Home")
        Area.objects.create(user=self.other, name="Work")
        url = reverse("dj_tasks:areas")
        response = self.client.post(url, {"name": "home", "color": "#198754", "sort_order": 0})
        self.assertContains(response, "You already have an area with that name.")
        self.client.post(url, {"name": "Work", "color": "#198754", "sort_order": 0})
        self.assertTrue(Area.objects.filter(user=self.user, name="Work").exists())

    def test_bad_color(self):
        response = self.client.post(reverse("dj_tasks:areas"), {"name": "X", "color": "red", "sort_order": 0})
        self.assertContains(response, "Use a color like #0a58ca.")


class AdminTests(Base):
    def test_admin_pages_load(self):
        admin = get_user_model().objects.create_superuser("boss", password="x")
        self.client.force_login(admin)
        area = Area.objects.create(user=admin, name="Home")
        task = self.task(area=area)
        for url in [
            reverse("admin:dj_tasks_task_changelist"),
            reverse("admin:dj_tasks_task_change", args=[task.pk]),
            reverse("admin:dj_tasks_area_changelist"),
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
