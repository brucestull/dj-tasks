from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from dj_tasks import days
from dj_tasks.models import Area, Task
from tests.fake_calendar.models import CalendarEvent

NY = ZoneInfo("America/New_York")


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), tzinfo=NY)


class ModelTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("tiny")

    def test_str(self):
        area = Area.objects.create(user=self.user, name="Home")
        task = Task.objects.create(user=self.user, title="Laundry", area=area)
        self.assertEqual(str(area), "Home")
        self.assertEqual(str(task), "Laundry")
        self.assertEqual(task.status, Task.Status.INBOX)
        self.assertFalse(task.is_step)

    def test_next_action_without_steps_is_first_step(self):
        task = Task.objects.create(user=self.user, title="Taxes", first_step="Find the W-2")
        self.assertEqual(task.next_action, "Find the W-2")
        self.assertIsNone(task.next_step)
        self.assertFalse(task.all_steps_done)

    def test_next_action_follows_steps(self):
        task = Task.objects.create(user=self.user, title="Taxes", first_step="ignored once steps exist")
        second = Task.objects.create(user=self.user, parent=task, title="Second", position=2, status="next")
        first = Task.objects.create(user=self.user, parent=task, title="First", position=1, status="next")
        self.assertTrue(first.is_step)
        self.assertEqual(task.next_action, "First")
        first.mark_done()
        self.assertEqual(task.next_action, "Second")
        second.mark_done()
        self.assertEqual(task.next_action, "")
        self.assertTrue(task.all_steps_done)

    def test_mark_done_and_not_done(self):
        task = Task.objects.create(user=self.user, title="Call", status="next")
        task.mark_done()
        task.refresh_from_db()
        self.assertTrue(task.is_done)
        self.assertIsNotNone(task.completed_at)
        task.mark_not_done()
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.NEXT)
        self.assertIsNone(task.completed_at)


class DayTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("tiny")
        self.other = get_user_model().objects.create_user("other")

    def test_zone_from_setting(self):
        self.assertEqual(days.get_zone(), NY)

    @override_settings(DJ_TASKS_TIME_ZONE=None, TIME_ZONE="Europe/Paris")
    def test_zone_falls_back_to_time_zone(self):
        self.assertEqual(days.get_zone(), ZoneInfo("Europe/Paris"))

    @override_settings(DJ_TASKS_TIME_ZONE="Not/AZone")
    def test_unknown_zone_is_utc(self):
        self.assertEqual(days.get_zone(), dt_timezone.utc)

    def test_local_today_uses_zone(self):
        # 03:00 UTC on Jan 2 is still Jan 1 in New York.
        with mock.patch("django.utils.timezone.now", return_value=datetime(2027, 1, 2, 3, tzinfo=dt_timezone.utc)):
            self.assertEqual(days.local_today(), date(2027, 1, 1))

    def test_today_limit(self):
        self.assertEqual(days.today_limit(), 5)
        with override_settings(DJ_TASKS_TODAY_LIMIT=3):
            self.assertEqual(days.today_limit(), 3)

    def test_day_bounds(self):
        start, end = days.day_bounds(date(2027, 3, 14))
        self.assertEqual(start, at(date(2027, 3, 14), 0))
        utc = dt_timezone.utc
        self.assertEqual(end.astimezone(utc) - start.astimezone(utc), timedelta(hours=23))  # DST starts that day

    def test_rollover(self):
        today = date(2027, 1, 10)
        old = Task.objects.create(user=self.user, title="Old", status="next", planned_for=today - timedelta(days=2))
        theirs = Task.objects.create(user=self.other, title="Theirs", status="next", planned_for=today - timedelta(1))
        done = Task.objects.create(user=self.user, title="Done", status="done", planned_for=today - timedelta(1))
        fine = Task.objects.create(user=self.user, title="Today", status="next", planned_for=today)
        self.assertEqual(days.rollover(today, user=self.user), 1)
        old.refresh_from_db()
        self.assertEqual((old.planned_for, old.rollover_count), (today, 1))
        self.assertEqual(days.rollover(today), 1)  # everyone: picks up the other user's task
        theirs.refresh_from_db()
        done.refresh_from_db()
        fine.refresh_from_db()
        self.assertEqual(theirs.planned_for, today)
        self.assertEqual(done.planned_for, today - timedelta(1))
        self.assertEqual(fine.rollover_count, 0)

    def test_rollover_defaults_to_local_today(self):
        Task.objects.create(user=self.user, title="Old", status="next", planned_for=date(2000, 1, 1))
        self.assertEqual(days.rollover(), 1)

    def test_done_today(self):
        today = days.local_today()
        task = Task.objects.create(user=self.user, title="Done", status="next")
        task.mark_done()
        Task.objects.create(user=self.user, title="Not done", status="next")
        self.assertEqual(list(days.done_today(self.user, today)), [task])
        self.assertEqual(list(days.done_today(self.user, today - timedelta(1))), [])

    def test_day_events(self):
        day = date(2027, 1, 10)
        inside = CalendarEvent.objects.create(summary="Dentist", start_at=at(day, 9), end_at=at(day, 10))
        CalendarEvent.objects.create(summary="Yesterday", start_at=at(day, 0) - timedelta(hours=3), end_at=at(day, 0))
        self.assertEqual(days.day_events(day), [inside])

    def test_no_calendar_app(self):
        with mock.patch("dj_tasks.days.apps.get_model", side_effect=LookupError):
            self.assertIsNone(days.calendar_model())
            self.assertIsNone(days.day_events(date(2027, 1, 10)))


class FreeTimeTests(TestCase):
    day = date(2027, 1, 10)

    def event(self, start, end, all_day=False):
        return CalendarEvent(start_at=start, end_at=end, all_day=all_day)

    def test_empty_day_is_whole_window(self):
        gaps, minutes = days.free_time(self.day, [], now=at(self.day, 6))
        self.assertEqual(gaps, [(at(self.day, 8), at(self.day, 22))])
        self.assertEqual(minutes, 14 * 60)

    def test_events_split_the_window(self):
        d = self.day
        events = [
            self.event(at(d, 6), at(d, 7)),  # before the window: skipped
            self.event(at(d, 9), at(d, 10, 30)),
            self.event(at(d, 9, 30), at(d, 10)),  # inside the one before: skipped
            self.event(at(d, 10, 30), at(d, 11)),  # starts exactly where the last ended: no empty gap
            self.event(at(d, 0), at(d + timedelta(1), 0), all_day=True),  # all-day: not busy
            self.event(at(d, 21), at(d, 23)),  # runs past the window: no gap at the end
            self.event(at(d, 22, 30), at(d, 23, 30)),  # after the window: stops the loop
        ]
        gaps, minutes = days.free_time(d, events, now=at(d, 6))
        self.assertEqual(gaps, [(at(d, 8), at(d, 9)), (at(d, 11), at(d, 21))])
        self.assertEqual(minutes, 60 + 600)

    def test_past_time_is_not_free(self):
        gaps, minutes = days.free_time(self.day, [], now=at(self.day, 21, 15))
        self.assertEqual(gaps, [(at(self.day, 21, 15), at(self.day, 22))])
        self.assertEqual(minutes, 45)

    def test_after_the_window_nothing_is_free(self):
        self.assertEqual(days.free_time(self.day, [], now=at(self.day, 23)), ([], 0))

    @override_settings(DJ_TASKS_DAY_START="09:30", DJ_TASKS_DAY_END="10:00")
    def test_custom_window(self):
        _, minutes = days.free_time(self.day, [], now=at(self.day, 0))
        self.assertEqual(minutes, 30)

    def test_default_now(self):
        gaps, minutes = days.free_time(date(2000, 1, 1), [])
        self.assertEqual((gaps, minutes), ([], 0))


class CommandTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("tiny")
        Task.objects.create(user=user, title="Old", status="next", planned_for=date(2000, 1, 1))

    def run_command(self, *args):
        out = StringIO()
        call_command("rollover_tasks", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        self.assertIn("Would move 1 task(s)", self.run_command("--dry-run"))
        self.assertEqual(Task.objects.get().rollover_count, 0)

    def test_moves(self):
        self.assertIn("Moved 1 task(s)", self.run_command())
        self.assertEqual(Task.objects.get().rollover_count, 1)
