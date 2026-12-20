"""Mount these in the project, for example:

path("tasks/", include("dj_tasks.urls")),

The JSON API is under ``api/`` (so ``/tasks/api/tasks/`` with the line above).
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import api, views

app_name = "dj_tasks"

router = DefaultRouter()
router.register("tasks", api.TaskViewSet, basename="task")
router.register("areas", api.AreaViewSet, basename="area")

urlpatterns = [
    path("", views.today, name="today"),
    path("capture/", views.capture, name="capture"),
    path("inbox/", views.inbox, name="inbox"),
    path("next/", views.next_list, name="next"),
    path("areas/", views.areas, name="areas"),
    path("areas/<int:pk>/archive/", views.area_archive, name="area-archive"),
    path("<int:pk>/", views.task_edit, name="edit"),
    path("<int:pk>/today/", views.task_today, name="today-add"),
    path("<int:pk>/unplan/", views.task_unplan, name="unplan"),
    path("<int:pk>/done/", views.task_done, name="done"),
    path("<int:pk>/undo/", views.task_undo, name="undo"),
    path("<int:pk>/drop/", views.task_drop, name="drop"),
    path("<int:pk>/steps/add/", views.step_add, name="step-add"),
    path("steps/<int:pk>/delete/", views.step_delete, name="step-delete"),
    path("api/", include(router.urls)),
]
