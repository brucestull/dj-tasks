# dj-tasks

A small reusable Django app for tasks, designed for brains that struggle with time, starting and choosing
(ADHD-friendly). It puts time and the next step outside your head, keeps the list for today short, and makes
finishing visible.

## What it does (v0.1.0)

- **Capture in seconds.** One box (`/tasks/capture/`, good as a phone bookmark, works with voice typing) or the
  JSON API. Everything lands in the **Inbox**.
- **Sort the Inbox.** Give a task a first step, an area, an energy level and an estimate. A task can't become
  **Next** until it has a first step or steps.
- **Today is small.** At most 5 tasks (`DJ_TASKS_TODAY_LIMIT`). The frog (the hard one) goes first. Each card
  shows only the **next step**, with one-tap *Step done*, *Task done* and *Not today*.
- **Steps.** Split a big task into small ones; Today shows the first unfinished step.
- **Done today.** Everything finished today, plus a count of steps, with Undo.
- **Quiet rollover.** Unfinished Today tasks move on to the next day when the Today page opens (or with
  `manage.py rollover_tasks`). Nothing turns red. A task that moved 3+ times gets a gentle hint to break it down
  or drop it.
- **What can I do now?** The Next page filters by area, energy and minutes available.
- **Free time.** If [dj-google-calendar](https://github.com/brucestull/dj-google-calendar) is installed, Today lists
  today's events, the free gaps between `DJ_TASKS_DAY_START` and `DJ_TASKS_DAY_END`, and warns when the
  estimates on Today add up to more than the free time. Without it, that panel is simply hidden.

Every page needs a login, is never cached, and works without JavaScript. Each user only ever sees their own
tasks and areas.

## Changes

- **0.1.1**: Mobile Chrome: the on-screen keyboard no longer hides the bottom of the page. The page now shrinks
  to fit above the keyboard (`interactive-widget=resizes-content`) and has extra space at the bottom.
  Times on the pages (calendar events, free gaps) are shown in `DJ_TASKS_TIME_ZONE` instead of the site's
  `TIME_ZONE` (they showed as UTC in toolkit).
- **0.1.0**: First release.

## Models

- `Area`: `user`, `name`, `color`, `sort_order`, `is_archived`.
- `Task`: `user`, `parent` (set for a step), `area`, `title`, `notes`, `status` (inbox / next / waiting / done /
  dropped), `first_step`, `energy`, `estimate_minutes`, `due_date`, `due_is_hard`, `is_frog`, `planned_for`
  (the date it is on Today), `position`, `rollover_count`, `created_at`, `updated_at`, `completed_at`.

## Install (uv, from GitHub, pinned by tag)

```
uv add "git+https://github.com/brucestull/dj-tasks.git@v0.1.1"
```

Settings:

```python
INSTALLED_APPS += ["rest_framework", "dj_tasks"]

DJ_TASKS_TIME_ZONE = "America/New_York"   # when a new day starts (default: TIME_ZONE)
# Optional:
# DJ_TASKS_TODAY_LIMIT = 5
# DJ_TASKS_DAY_START = "08:00"
# DJ_TASKS_DAY_END = "22:00"
```

URLs:

```python
path("tasks/", include("dj_tasks.urls")),
```

Then `manage.py migrate`.

## API

Under the app's `api/` path (with the line above: `/tasks/api/`). The project's `REST_FRAMEWORK` settings decide
authentication.

- `GET/POST /tasks/api/tasks/` (filter with `?status=inbox`), `GET/PUT/PATCH/DELETE /tasks/api/tasks/<id>/`
- `GET /tasks/api/areas/`

Quick capture from a phone shortcut:

```
curl -u USER -H "Content-Type: application/json" -d '{"title": "Call the pharmacy"}' https://example.com/tasks/api/tasks/
```

## Tests

```
uv run coverage run -m django test --settings=tests.settings && uv run coverage report
```

The tests use a stand-in for dj-google-calendar (`tests/fake_calendar`, same app label and fields).

## Roadmap

Time blocks written to a separate Google "Tasks" calendar · focus timer and estimate vs actual · Task Jar ·
AI task breakdown · stuck helper · rewards · routines · weekly review.

## License

MIT
