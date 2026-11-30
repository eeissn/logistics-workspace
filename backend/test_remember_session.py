"""Opt-in session lifetime, revocation and strict payload validation on synthetic SQLite."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import (COOKIE, REMEMBER_SESSION_AGE, SESSION_AGE, add_user,
                         create_app, database, token_hash)

ORIGIN = "https://workspace.test"
EMAIL = "synthetic@example.test"
PASSWORD = "synthetic-remember-password"
NOW = 2_000_000_000


class RememberSessionTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "synthetic.sqlite3"
        self.app = create_app(self.path, ORIGIN)
        add_user(self.path, EMAIL, PASSWORD)
        self.client = self.enterContext(TestClient(self.app, base_url=ORIGIN))

    def login(self, **extra):
        return self.client.post("/api/login", headers={"Origin": ORIGIN},
                                json={"email": EMAIL, "password": PASSWORD, **extra})

    def test_default_and_explicit_false_keep_twelve_hours(self):
        self.assertEqual(SESSION_AGE, 12 * 3600)
        for extra in ({}, {"remember": False}):
            with self.subTest(extra=extra), patch("backend.app.time.time", return_value=NOW):
                response = self.login(**extra)
                self.assertEqual(response.status_code, 200)
                self.assert_lifetime(response, SESSION_AGE)

    def test_remember_sets_matching_thirty_day_cookie_and_server_expiry(self):
        self.assertEqual(REMEMBER_SESSION_AGE, 30 * 24 * 3600)
        with patch("backend.app.time.time", return_value=NOW):
            response = self.login(remember=True)
            self.assertEqual(response.status_code, 200)
            self.assert_lifetime(response, REMEMBER_SESSION_AGE)

    def assert_lifetime(self, response, lifetime):
        cookie = response.headers["set-cookie"]
        for expected in (f"Max-Age={lifetime}", "HttpOnly", "Secure", "SameSite=strict", "Path=/"):
            self.assertIn(expected, cookie)
        token = response.cookies.get(COOKIE)
        self.assertNotEqual(token, PASSWORD)
        with database(self.path) as db:
            row = db.execute("SELECT token, email, expires FROM sessions WHERE token=?",
                             (token_hash(token),)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["expires"], NOW + lifetime)
            self.assertEqual(row["email"], EMAIL)
            self.assertNotEqual(row["token"], token)
        self.assertEqual(set(response.json()), {"email", "csrf"})

    def test_non_boolean_remember_is_rejected_without_creating_sessions(self):
        for invalid in (None, "true", "false", 0, 1, [], {}):
            with self.subTest(remember=invalid):
                response = self.login(remember=invalid)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("set-cookie", response.headers)
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    def test_both_lifetimes_expire_on_server_even_with_a_replayed_cookie(self):
        for remember, lifetime in ((False, SESSION_AGE), (True, REMEMBER_SESSION_AGE)):
            with self.subTest(remember=remember):
                with patch("backend.app.time.time", return_value=NOW):
                    response = self.login(remember=remember)
                token = response.cookies.get(COOKIE)
                headers = {"Cookie": f"{COOKIE}={token}"}
                with patch("backend.app.time.time", return_value=NOW + lifetime - 1):
                    self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 200)
                with patch("backend.app.time.time", return_value=NOW + lifetime):
                    self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 401)

    def test_logout_revokes_remembered_session_and_cookie_replay(self):
        response = self.login(remember=True)
        self.assertEqual(response.status_code, 200)
        token = response.cookies.get(COOKIE)
        headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf"]}
        logout = self.client.post("/api/logout", headers=headers)
        self.assertEqual(logout.status_code, 200)
        self.assertIn("Max-Age=0", logout.headers["set-cookie"])
        self.assertEqual(self.client.get("/api/me", headers={"Cookie": f"{COOKIE}={token}"}).status_code, 401)
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    def test_password_change_revokes_remembered_sessions_on_all_devices(self):
        response = self.login(remember=True)
        self.assertEqual(response.status_code, 200)
        token = response.cookies.get(COOKIE)
        headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf"]}
        with TestClient(self.app, base_url=ORIGIN) as peer:
            peer_login = peer.post("/api/login", headers={"Origin": ORIGIN}, json={
                "email": EMAIL, "password": PASSWORD, "remember": True,
            })
            self.assertEqual(peer_login.status_code, 200)
            changed = self.client.post("/api/password", headers=headers, json={
                "currentPassword": PASSWORD, "newPassword": "new-synthetic-remember-password",
            })
            self.assertEqual(changed.status_code, 200)
            self.assertEqual(peer.get("/api/me").status_code, 401)
            self.assertEqual(self.client.get("/api/me", headers={"Cookie": f"{COOKIE}={token}"}).status_code, 401)
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
