from django.contrib.auth import get_user_model
from django.test import TestCase

from dj_tasks.models import Area, Task

TASKS = "/tasks/api/tasks/"
AREAS = "/tasks/api/areas/"


class ApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("tiny")
        self.other = get_user_model().objects.create_user("other")
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(TASKS).status_code, 403)

    def test_quick_capture_goes_to_inbox(self):
        response = self.client.post(TASKS, {"title": "Call the pharmacy"}, content_type="application/json")
        self.assertEqual(response.status_code, 201, response.content)
        task = Task.objects.get()
        self.assertEqual((task.user, task.status), (self.user, "inbox"))
        self.assertEqual(response.json()["next_action"], "")

    def test_only_my_tasks_and_status_filter(self):
        Task.objects.create(user=self.user, title="Mine", status="next", first_step="Go")
        Task.objects.create(user=self.user, title="Inbox")
        theirs = Task.objects.create(user=self.other, title="Theirs")
        self.assertEqual({t["title"] for t in self.client.get(TASKS).json()}, {"Mine", "Inbox"})
        self.assertEqual([t["title"] for t in self.client.get(TASKS, {"status": "next"}).json()], ["Mine"])
        self.assertEqual(self.client.get(f"{TASKS}{theirs.pk}/").status_code, 404)

    def test_area_must_be_mine(self):
        mine = Area.objects.create(user=self.user, name="Home")
        theirs = Area.objects.create(user=self.other, name="Theirs")
        bad = self.client.post(TASKS, {"title": "x", "area": theirs.pk}, content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("area", bad.json())
        good = self.client.post(TASKS, {"title": "x", "area": mine.pk}, content_type="application/json")
        self.assertEqual(good.status_code, 201)
        none = self.client.post(TASKS, {"title": "y", "area": None}, content_type="application/json")
        self.assertEqual(none.status_code, 201)

    def test_parent_must_be_my_top_level_task(self):
        mine = Task.objects.create(user=self.user, title="Parent")
        step = Task.objects.create(user=self.user, title="Step", parent=mine)
        theirs = Task.objects.create(user=self.other, title="Theirs")
        for parent in (theirs, step):
            response = self.client.post(TASKS, {"title": "x", "parent": parent.pk}, content_type="application/json")
            self.assertEqual(response.status_code, 400)
        ok = self.client.post(TASKS, {"title": "x", "parent": mine.pk}, content_type="application/json")
        self.assertEqual(ok.status_code, 201)
        self.assertEqual(Task.objects.get(pk=ok.json()["id"]).parent, mine)

    def test_areas_are_mine_and_read_only(self):
        Area.objects.create(user=self.user, name="Home")
        Area.objects.create(user=self.other, name="Theirs")
        self.assertEqual([a["name"] for a in self.client.get(AREAS).json()], ["Home"])
        self.assertEqual(self.client.post(AREAS, {"name": "New"}).status_code, 405)
