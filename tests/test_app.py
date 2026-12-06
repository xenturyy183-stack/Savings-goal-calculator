import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import app as savings_app


class SavingsPlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        savings_app.app.config.update(
            TESTING=True,
            DATABASE=str(Path(self.temp_dir.name) / "test.sqlite3"),
            DATABASE_URL=None,
            SECRET_KEY="test-secret-key",
        )
        savings_app.app.extensions.pop("savings_database_initialized", None)
        savings_app.init_db()
        self.client = savings_app.app.test_client()
        page = self.client.get("/register")
        csrf = self.extract_csrf(page.get_data(as_text=True))
        self.client.post(
            "/register",
            data={
                "csrf_token": csrf,
                "username": "saver",
                "password": "secure-test-password",
            },
            follow_redirects=True,
        )
        self.csrf = self.extract_csrf(
            self.client.get("/").get_data(as_text=True)
        )

    @staticmethod
    def extract_csrf(page):
        return page.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]

    def tearDown(self):
        self.temp_dir.cleanup()

    def post(self, url, data):
        return self.client.post(url, data={"csrf_token": self.csrf, **data}, follow_redirects=True)

    def create_goal(self):
        return self.post(
            "/goals",
            {
                "name": "Laptop",
                "target_amount": "1200",
                "starting_amount": "100",
                "deposit_amount": "50",
                "frequency": "weekly",
                "target_date": "",
            },
        )

    def test_calendar_monthly_schedule_and_periodic_required_amount(self):
        self.assertEqual(
            savings_app.add_period(date(2026, 1, 31), 1, "monthly"),
            date(2026, 2, 28),
        )
        self.assertEqual(
            savings_app.required_deposit(
                100_000, 0, date(2026, 3, 1), "weekly", date(2026, 1, 1)
            ),
            12_500,
        )
        self.assertIsNone(
            savings_app.required_deposit(
                100_000, 0, date(2026, 1, 5), "weekly", date(2026, 1, 1)
            )
        )

    def test_deposits_update_progress_and_plan_can_change(self):
        self.create_goal()
        response = self.client.get("/")
        self.assertIn("$100.00", response.get_data(as_text=True))
        stylesheet = self.client.get("/styles.css")
        self.assertEqual(stylesheet.status_code, 200)
        stylesheet.close()
        with savings_app.closing(savings_app.connect_db()) as connection:
            goal_id = connection.execute("SELECT id FROM goals").fetchone()["id"]

        self.post(
            f"/goals/{goal_id}/deposit",
            {"amount": "125.50", "deposited_on": date.today().isoformat()},
        )
        self.post(
            f"/goals/{goal_id}/plan",
            {
                "deposit_amount": "75",
                "frequency": "monthly",
                "target_date": "",
            },
        )
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("$225.50", page)
        self.assertIn('value="75.00"', page)
        self.assertIn("Progress outlook", page)
        self.assertIn("Milestones", page)

    def test_scenario_comparison_and_invalid_future_deposit(self):
        self.create_goal()
        with savings_app.closing(savings_app.connect_db()) as connection:
            goal_id = connection.execute("SELECT id FROM goals").fetchone()["id"]
        response = self.post(
            "/compare",
            {
                "goal_id": str(goal_id),
                "amount_a": "25",
                "frequency_a": "weekly",
                "amount_b": "100",
                "frequency_b": "monthly",
            },
        )
        self.assertIn("Scenario comparison", response.get_data(as_text=True))
        response = self.post(
            f"/goals/{goal_id}/deposit",
            {"amount": "10", "deposited_on": "2999-01-01"},
        )
        self.assertIn("Deposit date cannot be in the future", response.get_data(as_text=True))

    def test_accounts_only_see_and_change_their_own_goals(self):
        self.create_goal()
        with savings_app.closing(savings_app.connect_db()) as connection:
            goal_id = connection.execute("SELECT id FROM goals").fetchone()["id"]

        other_client = savings_app.app.test_client()
        signup = other_client.get("/register").get_data(as_text=True)
        other_csrf = self.extract_csrf(signup)
        other_client.post(
            "/register",
            data={
                "csrf_token": other_csrf,
                "username": "another",
                "password": "another-secure-password",
            },
            follow_redirects=True,
        )
        other_page = other_client.get("/").get_data(as_text=True)
        self.assertNotIn("Laptop", other_page)
        other_csrf = self.extract_csrf(other_page)
        denied = other_client.post(
            f"/goals/{goal_id}/delete",
            data={"csrf_token": other_csrf},
        )
        self.assertEqual(denied.status_code, 404)

    def test_dashboard_requires_login_and_invalid_credentials_are_rejected(self):
        anonymous = savings_app.app.test_client()
        self.assertEqual(anonymous.get("/").status_code, 302)
        login_page = anonymous.get("/login").get_data(as_text=True)
        csrf = self.extract_csrf(login_page)
        response = anonymous.post(
            "/login",
            data={
                "csrf_token": csrf,
                "username": "saver",
                "password": "incorrect-password",
            },
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn("Username or password is incorrect", response.get_data(as_text=True))

    def test_android_app_download_is_public_and_conditional(self):
        anonymous = savings_app.app.test_client()
        apk_path = Path(self.temp_dir.name) / "savings-goal-calculator.apk"
        with patch.object(savings_app, "ANDROID_APP_FILE", apk_path):
            with patch.dict("os.environ", {"VERCEL": "", "VERCEL_ENV": ""}):
                unavailable = anonymous.get("/download/mobile-app")
            unavailable_status = unavailable.status_code
            unavailable.close()
            self.assertEqual(unavailable_status, 404)

            apk_path.write_bytes(b"test apk")
            login_page = anonymous.get("/login")
            self.assertIn("Download the Android app", login_page.get_data(as_text=True))
            login_page.close()

            response = anonymous.get("/download/mobile-app")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.mimetype,
                "application/vnd.android.package-archive",
            )
            self.assertIn("savings-goal-calculator.apk", response.headers["Content-Disposition"])
            self.assertEqual(response.headers["Cache-Control"], "private, no-store")
            response.close()

    def test_vercel_android_download_uses_public_static_file(self):
        apk_path = Path(self.temp_dir.name) / "not-bundled.apk"
        with patch.object(savings_app, "ANDROID_APP_FILE", apk_path):
            with patch.dict("os.environ", {"VERCEL": "1"}, clear=False):
                self.assertTrue(
                    savings_app.inject_template_helpers()["android_app_available"]
                )
                with savings_app.app.test_request_context("/download/mobile-app"):
                    response = savings_app.download_mobile_app()
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, savings_app.ANDROID_APP_URL)

    def test_windows_desktop_app_download_is_public_and_conditional(self):
        anonymous = savings_app.app.test_client()
        desktop_path = Path(self.temp_dir.name) / "SavingsGoalPlanner.cmd"
        with patch.object(savings_app, "DESKTOP_APP_FILE", desktop_path):
            with patch.dict("os.environ", {"VERCEL": "", "VERCEL_ENV": ""}):
                unavailable = anonymous.get("/download/desktop-app")
            unavailable_status = unavailable.status_code
            unavailable.close()
            self.assertEqual(unavailable_status, 404)

            desktop_path.write_text("@echo off\r\n", encoding="ascii")
            login_page = anonymous.get("/login")
            self.assertIn("Download the Windows desktop app", login_page.get_data(as_text=True))
            login_page.close()

            dashboard = self.client.get("/")
            self.assertIn("Windows app", dashboard.get_data(as_text=True))
            dashboard.close()

            response = anonymous.get("/download/desktop-app")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "application/octet-stream")
            self.assertIn("SavingsGoalPlanner.cmd", response.headers["Content-Disposition"])
            self.assertEqual(response.headers["Cache-Control"], "private, no-store")
            response.close()

    def test_vercel_windows_app_download_uses_public_static_file(self):
        desktop_path = Path(self.temp_dir.name) / "not-bundled.cmd"
        with patch.object(savings_app, "DESKTOP_APP_FILE", desktop_path):
            with patch.dict("os.environ", {"VERCEL": "1"}, clear=False):
                self.assertTrue(
                    savings_app.inject_template_helpers()["desktop_app_available"]
                )
                with savings_app.app.test_request_context("/download/desktop-app"):
                    response = savings_app.download_desktop_app()
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, savings_app.DESKTOP_APP_URL)

    def test_vercel_requires_a_persistent_database(self):
        savings_app.app.extensions.pop("savings_database_initialized", None)
        with patch.dict(
            "os.environ",
            {"VERCEL": "1", "SECRET_KEY": "test-secret-key"},
            clear=False,
        ):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                self.client.get("/login")

    def test_postgres_connection_adapter_translates_placeholders(self):
        class FakeConnection:
            def execute(self, query, parameters):
                self.query = query
                self.parameters = parameters
                return "cursor"

            def commit(self):
                pass

            def close(self):
                pass

        raw_connection = FakeConnection()
        connection = savings_app.DatabaseConnection(raw_connection, "postgres")
        self.assertEqual(
            connection.execute("SELECT * FROM goals WHERE id = ? AND user_id = ?", (3, 8)),
            "cursor",
        )
        self.assertEqual(
            raw_connection.query,
            "SELECT * FROM goals WHERE id = %s AND user_id = %s",
        )
        self.assertEqual(raw_connection.parameters, (3, 8))


if __name__ == "__main__":
    unittest.main()
