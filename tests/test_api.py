import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from database import backup_database, create_db_engine, get_db, init_db
from main import app

ADMIN_AUTH = ("admin", "demo@2026")


class FastApiFormStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="demo-fastapi-test-"))
        self.db_path = self.temp_dir / "test.db"
        self.exports_dir = self.temp_dir / "exports"
        os.environ["EXPORTS_DIR"] = str(self.exports_dir)
        self.engine = create_db_engine(f"sqlite:///{self.db_path.as_posix()}")
        init_db(self.engine)
        TestingSessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        os.environ.pop("EXPORTS_DIR", None)
        app.dependency_overrides.clear()
        self.engine.dispose()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_admissions_validation_storage_status_filter_and_delete(self):
        bad_res = self.client.post(
            "/api/admissions",
            json={"full_name": "A", "email": "bad", "phone": "12", "program": ""},
        )
        self.assertEqual(bad_res.status_code, 400)
        bad_body = bad_res.json()
        self.assertFalse(bad_body["success"])
        self.assertIn("full_name", bad_body["errors"])
        self.assertIn("email", bad_body["errors"])
        self.assertIn("phone", bad_body["errors"])
        self.assertIn("program", bad_body["errors"])

        post_res = self.client.post(
            "/api/admissions",
            json={
                "full_name": "Ananya Rao",
                "email": "ananya@example.com",
                "phone": "+91 98765 43210",
                "program": "btech-cse",
                "qualifications": "12th 94%",
                "message": "Hostel details needed",
            },
        )
        self.assertEqual(post_res.status_code, 201)
        post_body = post_res.json()
        self.assertTrue(post_body["success"])
        self.assertEqual(post_body["record"]["id"], 1)
        self.assertEqual(post_body["record"]["status"], "new")

        # Protected GET without auth must return 401
        unauth_res = self.client.get("/api/admissions")
        self.assertEqual(unauth_res.status_code, 401)

        get_res = self.client.get("/api/admissions", auth=ADMIN_AUTH)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["count"], 1)

        # Update status via PATCH
        patch_res = self.client.patch(
            "/api/admissions/1",
            json={"status": "contacted"},
            auth=ADMIN_AUTH,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["record"]["status"], "contacted")

        # Filter by status & search query
        filtered_res = self.client.get("/api/admissions?status=contacted&q=Ananya", auth=ADMIN_AUTH)
        self.assertEqual(filtered_res.status_code, 200)
        self.assertEqual(filtered_res.json()["count"], 1)

        empty_res = self.client.get("/api/admissions?status=resolved", auth=ADMIN_AUTH)
        self.assertEqual(empty_res.json()["count"], 0)

        # Delete record
        del_res = self.client.delete("/api/admissions/1", auth=ADMIN_AUTH)
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.get("/api/admissions", auth=ADMIN_AUTH).json()["count"], 0)

    def test_contact_storage_and_csv_export(self):
        bad_res = self.client.post(
            "/api/contact",
            json={"name": "", "email": "invalid", "topic": "unknown", "message": "hi"},
        )
        self.assertEqual(bad_res.status_code, 400)

        post_res = self.client.post(
            "/api/contact",
            json={
                "name": "=Vikram Patel",
                "email": "vikram@example.com",
                "topic": "campus-tour",
                "message": "Would like to schedule a campus tour this Saturday.",
            },
        )
        self.assertEqual(post_res.status_code, 201)

        self.assertEqual(self.client.get("/api/export/contact.csv").status_code, 401)

        csv_res = self.client.get("/api/export/contact.csv", auth=ADMIN_AUTH)
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.headers["content-type"])
        self.assertIn("'=Vikram Patel", csv_res.text)
        self.assertIn("campus-tour", csv_res.text)

    def test_auth_pages_and_legacy_db_migration_and_backup(self):
        for route in ["/", "/admissions.html", "/contact.html", "/js/forms.js", "/js/submissions.js", "/css/style.css"]:
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f"Expected 200 for {route}")

        self.assertEqual(self.client.get("/submissions.html").status_code, 401)
        self.assertEqual(self.client.get("/submissions.html", auth=ADMIN_AUTH).status_code, 200)

        for blocked in ["/main.py", "/database.py", "/schemas.py", "/requirements.txt", "/data/demo.db"]:
            res = self.client.get(blocked)
            self.assertEqual(res.status_code, 404, f"Expected 404 for {blocked}")

        # Verify legacy schema migration adds `status` column without losing rows
        legacy_db = self.temp_dir / "legacy.db"
        with sqlite3.connect(legacy_db) as conn:
            conn.execute(
                """
                CREATE TABLE admission_inquiries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    program TEXT NOT NULL,
                    qualifications TEXT NOT NULL DEFAULT '',
                    message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE contact_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                "INSERT INTO contact_messages (name, email, topic, message) VALUES ('Old User', 'old@example.com', 'other', 'Legacy message')"
            )

        legacy_engine = create_db_engine(f"sqlite:///{legacy_db.as_posix()}")
        init_db(legacy_engine)
        legacy_engine.dispose()

        with sqlite3.connect(legacy_db) as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(contact_messages)").fetchall()]
            self.assertIn("status", cols)
            row = conn.execute("SELECT name, status FROM contact_messages").fetchone()
            self.assertEqual(row, ("Old User", "new"))

        backup_path = backup_database(legacy_db, self.temp_dir / "backups")
        self.assertTrue(backup_path.exists())
        with sqlite3.connect(backup_path) as bconn:
            self.assertEqual(bconn.execute("SELECT COUNT(*) FROM contact_messages").fetchone()[0], 1)

    def test_auto_csv_export_syncs_and_survives_excel_lock(self):
        post_res = self.client.post(
            "/api/admissions",
            json={
                "full_name": "Meera Nair",
                "email": "meera@example.com",
                "phone": "+91 99887 76655",
                "program": "btech-aids",
                "qualifications": "96%",
                "message": "Scholarship query",
            },
        )
        self.assertEqual(post_res.status_code, 201)

        adm_csv = self.exports_dir / "admissions.csv"
        self.assertTrue(adm_csv.exists())
        raw = adm_csv.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text = adm_csv.read_text(encoding="utf-8-sig")
        self.assertIn("Meera Nair", text)
        self.assertIn(",new,", text)

        # Updating status updates the CSV
        patch_res = self.client.patch(
            "/api/admissions/1",
            json={"status": "resolved"},
            auth=ADMIN_AUTH,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertIn(",resolved,", adm_csv.read_text(encoding="utf-8-sig"))

        # Even if Excel locks the CSV file, SQLite form submission still succeeds
        with patch("exports.os.replace", side_effect=PermissionError("Locked by Excel")):
            locked_res = self.client.post(
                "/api/contact",
                json={
                    "name": "Kiran Das",
                    "email": "kiran@example.com",
                    "topic": "admissions",
                    "message": "Testing lock resilience.",
                },
            )
        self.assertEqual(locked_res.status_code, 201)
        self.assertEqual(self.client.get("/api/contact", auth=ADMIN_AUTH).json()["count"], 1)


if __name__ == "__main__":
    unittest.main()
