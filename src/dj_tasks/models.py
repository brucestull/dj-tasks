from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class Area(models.Model):
    """A life area or context, such as Work, Home or Homelab. Kept short on purpose."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_areas")
    name = models.CharField(max_length=60)
    color = models.CharField(
        max_length=7,
        default="#0a58ca",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a color like #0a58ca.")],
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_archived = models.BooleanField("archived", default=False)

    class Meta:
        ordering = ["sort_order", "name", "pk"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="dj_tasks_unique_area_name")]

    def __str__(self):
        return self.name


class Task(models.Model):
    """One task. A step is also a Task: one with a ``parent``.

    A top-level task is "on Today" when ``planned_for`` is today's date and it is
    still ``next``. Steps only use the ``next`` and ``done`` statuses.
    """

    class Status(models.TextChoices):
        INBOX = "inbox", "Inbox"
        NEXT = "next", "Next"
        WAITING = "waiting", "Waiting"
        DONE = "done", "Done"
        DROPPED = "dropped", "Dropped"

    class Energy(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tasks")
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="steps", help_text="Set for a step."
    )
    area = models.ForeignKey(Area, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    title = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.INBOX, db_index=True)
    first_step = models.CharField(
        max_length=200, blank=True, help_text="The very next physical action, e.g. 'Open the bank website'."
    )
    energy = models.CharField(max_length=6, choices=Energy.choices, blank=True)
    estimate_minutes = models.PositiveSmallIntegerField("estimate (minutes)", null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    due_is_hard = models.BooleanField("hard deadline", default=False, help_text="Something bad happens if missed.")
    is_frog = models.BooleanField("frog", default=False, help_text="The one hard thing to do first.")
    planned_for = models.DateField("on Today for", null=True, blank=True, db_index=True)
    position = models.PositiveIntegerField(default=0, help_text="Order on Today, or of steps.")
    rollover_count = models.PositiveSmallIntegerField(default=0, help_text="Times it moved on to the next day.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position", "created_at", "pk"]
        indexes = [models.Index(fields=["user", "status", "planned_for"], name="dj_tasks_user_status_day")]

    def __str__(self):
        return self.title

    @property
    def is_step(self):
        return self.parent_id is not None

    @property
    def is_done(self):
        return self.status == self.Status.DONE

    def ordered_steps(self):
        return self.steps.order_by("position", "pk")

    @property
    def next_step(self):
        """The first unfinished step, or None."""
        return self.ordered_steps().exclude(status=self.Status.DONE).first()

    @property
    def next_action(self):
        """What to do next, as text: the next step, else the first step. Empty when unknown or all steps are done."""
        if self.steps.exists():
            step = self.next_step
            return step.title if step else ""
        return self.first_step

    @property
    def all_steps_done(self):
        return self.steps.exists() and self.next_step is None

    def mark_done(self):
        self.status = self.Status.DONE
        self.completed_at = timezone.now()
        self.save(update_fields=["status", "completed_at", "updated_at"])

    def mark_not_done(self):
        self.status = self.Status.NEXT
        self.completed_at = None
        self.save(update_fields=["status", "completed_at", "updated_at"])
