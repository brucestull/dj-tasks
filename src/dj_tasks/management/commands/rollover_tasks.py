from django.core.management.base import BaseCommand

from dj_tasks import days
from dj_tasks.models import Task


class Command(BaseCommand):
    help = "Move unfinished Today tasks from earlier days onto today. (The Today page also does this when opened.)"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only count; change nothing.")

    def handle(self, *args, dry_run=False, **options):
        today = days.local_today()
        if dry_run:
            count = Task.objects.filter(
                parent__isnull=True, status=Task.Status.NEXT, planned_for__lt=today
            ).count()
            self.stdout.write(f"Would move {count} task(s) onto {today}.")
            return
        count = days.rollover(today)
        self.stdout.write(self.style.SUCCESS(f"Moved {count} task(s) onto {today}."))
