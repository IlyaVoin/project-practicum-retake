from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.database import connect
from app.demo import DEMO_PASSWORD
from app.main import app
from tests.database_fixture import PostgresTestCase


class EventsAPITest(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", {
            "CAMPUSEVENTS_DATABASE_URL": self.dsn,
            "CAMPUSEVENTS_DEMO": "1",
        }))
        self.client = self.enterContext(TestClient(app))
        self.student = self.login("student")
        self.second_student = self.login("student2")
        self.organizer = self.login("organizer")

    def login(self, name):
        response = self.client.post("/api/auth/login", json={
            "email": f"{name}@campus.example", "password": DEMO_PASSWORD,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def tournament(self):
        response = self.client.get("/api/events", params={"q": "теннису"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()), 1)
        return response.json()[0]

    def test_catalog_registration_qr_attendance_and_review(self):
        event = self.tournament()
        event_url = f"/api/events/{event['id']}"
        response = self.client.get("/api/events", params={
            "q": "теннису", "category_id": event["category_id"], "venue_id": event["venue_id"],
            "tag_id": event["tags"][0]["id"], "date_from": event["starts_at"][:10], "available": True,
        })
        self.assertEqual([item["id"] for item in response.json()], [event["id"]])
        self.assertEqual(self.client.get("/api/events", params={
            "q": "теннису", "category_id": event["category_id"] + 100,
        }).json(), [])
        self.assertEqual(self.client.get(event_url).json()["title"], event["title"])
        self.assertEqual(self.client.post(event_url + "/registration").status_code, 401)
        self.assertEqual(self.client.post(event_url + "/registration", headers=self.organizer).status_code, 403)

        response = self.client.post(event_url + "/registration", headers=self.student)
        self.assertEqual(response.status_code, 200, response.text)
        registration = response.json()
        self.assertEqual(registration["status"], "confirmed")
        self.assertTrue(registration["ticket_code"])

        retry = self.client.post(event_url + "/registration", headers=self.student).json()
        self.assertEqual(retry, registration)
        qr_url = f"/api/me/registrations/{registration['id']}/qr"
        qr = self.client.get(qr_url, headers=self.student)
        self.assertEqual(qr.status_code, 200, qr.text)
        self.assertEqual(qr.headers["content-type"], "image/svg+xml")
        self.assertIn("<path", qr.text)
        self.assertEqual(self.client.get(qr_url, headers=self.second_student).status_code, 404)
        mine = self.client.get("/api/me/events", headers=self.student)
        self.assertEqual(mine.status_code, 200, mine.text)
        self.assertEqual(mine.json(), [registration])

        check_in_url = f"/api/manage/events/{event['id']}/check-ins"
        code = {"code": registration["ticket_code"]}
        self.assertEqual(self.client.post(check_in_url, headers=self.organizer, json=code).status_code, 409)
        with connect(self.dsn) as db:
            db.execute("UPDATE events SET starts_at = now() - interval '1 hour' WHERE id = %s", (event["id"],))
        result = self.client.post(check_in_url, headers=self.organizer, json=code)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["full_name"], "Алина Соколова")
        self.assertEqual(self.client.post(check_in_url, headers=self.organizer, json=code).status_code, 409)
        self.assertEqual(self.client.get("/api/me/events", headers=self.student).json()[0]["checked_in_at"],
                         result.json()["checked_in_at"])
        review = {"rating": 5, "comment": "Удобная площадка и понятный регламент."}
        self.assertEqual(self.client.put(event_url + "/review", headers=self.student, json=review).status_code, 409)
        with connect(self.dsn) as db:
            db.execute("UPDATE events SET ends_at = now() - interval '1 minute' WHERE id = %s", (event["id"],))
        result = self.client.put(event_url + "/review", headers=self.student, json=review)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.get(event_url).json()["rating"], 5)

    def test_concurrent_registration_waitlist_and_promotion(self):
        event = self.tournament()
        url = f"/api/events/{event['id']}/registration"
        barrier = Barrier(2)

        def register(headers):
            barrier.wait(timeout=5)
            response = self.client.post(url, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return headers, response.json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(
                (registration["status"], (headers, registration))
                for headers, registration in pool.map(register, [self.student, self.second_student])
            )
        self.assertEqual(set(results), {"confirmed", "waitlisted"})
        confirmed, confirmed_registration = results["confirmed"]
        waiting, waiting_registration = results["waitlisted"]
        self.assertEqual(waiting_registration["queue_position"], 1)
        self.assertIsNone(waiting_registration["ticket_code"])
        response = self.client.delete(url, headers=confirmed)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "cancelled")
        qr_url = f"/api/me/registrations/{confirmed_registration['id']}/qr"
        self.assertEqual(self.client.get(qr_url, headers=confirmed).status_code, 404)
        promoted = self.client.get("/api/me/events", headers=waiting).json()[0]
        self.assertEqual(promoted["id"], waiting_registration["id"])
        self.assertEqual(promoted["status"], "confirmed")
        self.assertTrue(promoted["ticket_code"])
        response = self.client.get("/api/me/notifications", headers=waiting, params={"state": "unread"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("promoted", {notice["kind"] for notice in response.json()})

    def test_publish_update_notify_and_remind(self):
        event = self.tournament()
        start = datetime.now(timezone.utc) + timedelta(hours=12)
        data = {
            "title": "Кубок кампуса", "description": "Финал студенческой серии по теннису.",
            "category_id": event["category_id"], "venue_id": event["venue_id"],
            "tag_ids": [event["tags"][0]["id"]], "capacity": 20,
            "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(),
        }
        result = self.client.post("/api/manage/events", headers=self.organizer, json=data)
        self.assertEqual(result.status_code, 201, result.text)
        new_id = result.json()["id"]
        event_url = f"/api/events/{new_id}"
        manage_url = f"/api/manage/events/{new_id}"
        self.assertEqual(self.client.get(event_url).status_code, 404)
        status_url = manage_url + "/status"
        result = self.client.patch(status_url, headers=self.organizer, json={"status": "published"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.get(event_url).status_code, 200)
        self.assertEqual(self.client.post(event_url + "/registration", headers=self.student).status_code, 200)

        data["description"] = "Финал и вручение призов."
        result = self.client.put(manage_url, headers=self.organizer, json=data)
        self.assertEqual(result.status_code, 200, result.text)
        participants = self.client.get(manage_url + "/participants", headers=self.organizer)
        self.assertEqual(participants.status_code, 200, participants.text)
        self.assertEqual(participants.json()[0]["full_name"], "Алина Соколова")
        notices_url = "/api/me/notifications"
        for _ in range(2):
            notices = self.client.get(notices_url, headers=self.student)
            self.assertEqual(notices.status_code, 200, notices.text)
            kinds = [notice["kind"] for notice in notices.json()]
            self.assertEqual(kinds.count("event_reminder"), 1)
            self.assertIn("event_updated", kinds)
        result = self.client.patch(status_url, headers=self.organizer, json={"status": "cancelled"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.client.get("/api/me/events", headers=self.student).json()[0]["status"], "cancelled")
