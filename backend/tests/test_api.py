import os
import tempfile
import unittest
from pathlib import Path

import fitz
from fastapi.testclient import TestClient

# Use an isolated temporary DB and upload dir for tests
_TMP = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(_TMP.name) / "test_applypilot.db")
os.environ["UPLOAD_DIR"] = str(Path(_TMP.name) / "resumes")
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_SECRET_KEY"] = ""

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402

settings.database_path = str(Path(_TMP.name) / "test_applypilot.db")
settings.upload_dir = str(Path(_TMP.name) / "resumes")
settings.supabase_url = ""
settings.supabase_secret_key = ""


def _make_sample_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Bhargava Teja\nbhargava@example.com | +91 9876543210\n"
        "Skills: Python, FastAPI, React, TypeScript, PostgreSQL\n"
        "Experience: Software Engineer building AI copilots.",
    )
    return doc.tobytes()


class TestApplyPilotAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)
        _TMP.cleanup()

    def test_01_health_and_ai_status(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

        s = self.client.get("/api/ai/status")
        self.assertEqual(s.status_code, 200)
        self.assertIn("openrouter", s.json())

    def test_02_resume_upload_and_default_file(self):
        pdf_bytes = _make_sample_pdf_bytes()
        r = self.client.post(
            "/api/resume/upload",
            files={"file": ("Bhargava_Resume.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["resume"]["filename"], "Bhargava_Resume.pdf")
        self.assertGreater(data["resume"]["char_count"], 40)

        r_def = self.client.get("/api/resume/default")
        self.assertEqual(r_def.status_code, 200)
        self.assertEqual(r_def.json()["resume"]["filename"], "Bhargava_Resume.pdf")

        r_file = self.client.get("/api/resume/default/file")
        self.assertEqual(r_file.status_code, 200)
        self.assertEqual(r_file.headers["content-type"], "application/pdf")

    def test_03_profile_qa_and_autofill_map(self):
        profile = {
            "full_name": "Bhargava Teja",
            "email": "bhargava@example.com",
            "phone": "+91 9876543210",
            "location": "Hyderabad, India",
            "linkedin": "https://linkedin.com/in/bhargavateja",
            "github": "https://github.com/bhargavateja",
            "preferences": {"notice_period": "Immediate", "expected_ctc": "12 LPA"},
        }
        r_put = self.client.put("/api/profile", json={"profile": profile})
        self.assertEqual(r_put.status_code, 200)

        r_get = self.client.get("/api/profile")
        self.assertEqual(r_get.json()["profile"]["full_name"], "Bhargava Teja")

        self.client.post(
            "/api/qa/save",
            json={"question": "Are you legally authorized to work?", "answer": "Yes", "source": "user"},
        )
        r_qa = self.client.post("/api/qa/answer", json={"question": "Are you legally authorized to work?"})
        self.assertEqual(r_qa.status_code, 200)
        self.assertEqual(r_qa.json()["answer"], "Yes")

        r_map = self.client.post(
            "/api/autofill/map",
            json={
                "fields": [
                    {"fieldId": "ap-1", "label": "Full Name", "type": "text"},
                    {"fieldId": "ap-2", "label": "Email Address", "type": "email"},
                    {"fieldId": "ap-3", "label": "LinkedIn Profile", "type": "url"},
                    {"fieldId": "ap-4", "label": "Notice Period", "type": "text"},
                    {"fieldId": "ap-5", "label": "Are you legally authorized to work?", "type": "text"},
                ]
            },
        )
        self.assertEqual(r_map.status_code, 200)
        vals = r_map.json()["values"]
        self.assertEqual(vals["ap-1"], "Bhargava Teja")
        self.assertEqual(vals["ap-2"], "bhargava@example.com")
        self.assertEqual(vals["ap-3"], "https://linkedin.com/in/bhargavateja")
        self.assertEqual(vals["ap-4"], "Immediate")
        self.assertEqual(vals["ap-5"], "Yes")

    def test_04_applications_tracker(self):
        r = self.client.post(
            "/api/applications",
            json={
                "job_title": "AI Engineer",
                "company": "TestCorp",
                "job_url": "https://example.com/jobs/1",
                "ats_platform": "greenhouse",
                "match_score": 91,
                "status": "applied",
            },
        )
        self.assertEqual(r.status_code, 200)
        lst = self.client.get("/api/applications").json()["items"]
        self.assertEqual(len(lst), 1)
        self.assertEqual(lst[0]["company"], "TestCorp")


if __name__ == "__main__":
    unittest.main()
