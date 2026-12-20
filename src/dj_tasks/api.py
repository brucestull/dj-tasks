"""JSON API for the signed-in user's own tasks and areas.

Quick capture from a phone shortcut: POST ``{"title": "..."}`` to ``tasks/`` and
the task lands in the Inbox. Authentication is whatever the project's
REST_FRAMEWORK settings allow (toolkit: session or HTTP Basic over HTTPS).
"""

from rest_framework import serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from .models import Area, Task


class AreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Area
        fields = ["id", "name", "color", "sort_order", "is_archived"]


class TaskSerializer(serializers.ModelSerializer):
    next_action = serializers.CharField(read_only=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "status",
            "first_step",
            "next_action",
            "area",
            "parent",
            "energy",
            "estimate_minutes",
            "due_date",
            "due_is_hard",
            "is_frog",
            "planned_for",
            "notes",
            "rollover_count",
            "created_at",
            "completed_at",
        ]
        read_only_fields = ["rollover_count", "created_at", "completed_at"]

    def _user(self):
        return self.context["request"].user

    def validate_area(self, area):
        if area is not None and area.user_id != self._user().pk:
            raise serializers.ValidationError("Not one of your areas.")
        return area

    def validate_parent(self, parent):
        if parent is not None and (parent.user_id != self._user().pk or parent.parent_id is not None):
            raise serializers.ValidationError("Not one of your top-level tasks.")
        return parent


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        tasks = Task.objects.filter(user=self.request.user)
        status = self.request.query_params.get("status")
        if status:
            tasks = tasks.filter(status=status)
        return tasks

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class AreaViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AreaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Area.objects.filter(user=self.request.user)
