from django.db import models


class CalendarEvent(models.Model):
    """The fields of dj_google_calendar.CalendarEvent that dj-tasks reads."""

    summary = models.TextField(blank=True)
    all_day = models.BooleanField(default=False)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
