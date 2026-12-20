from django.apps import AppConfig


class FakeCalendarConfig(AppConfig):
    """Stands in for dj-google-calendar in the tests (same app label and model fields)."""

    name = "tests.fake_calendar"
    label = "dj_google_calendar"
    default_auto_field = "django.db.models.BigAutoField"
