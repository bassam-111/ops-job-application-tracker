"""Tests for tracker.py and the web view. Run: python3 test_tracker.py"""
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from pathlib import Path

from tracker import (
    add_application, due_soon, follow_ups_due, load_applications,
    overdue_deadlines, save_applications, summary,
)
from web import Handler, render_page
from http.server import ThreadingHTTPServer

ROWS = [
    {"company": "A", "role": "Ops", "location": "Remote", "work_mode": "Remote",
     "status": "Applied", "applied_date": "2026-10-20", "deadline": "2026-10-29",
     "follow_up_date": "2026-10-27", "contact_email": "", "notes": ""},
    {"company": "B", "role": "PM", "location": "Remote", "work_mode": "Remote",
     "status": "Applied", "applied_date": "2026-10-20", "deadline": "2026-10-25",
     "follow_up_date": "", "contact_email": "", "notes": ""},
    {"company": "C", "role": "Data", "location": "Remote", "work_mode": "Remote",
     "status": "Rejected", "applied_date": "2026-10-10", "deadline": "2026-10-12",
     "follow_up_date": "", "contact_email": "", "notes": ""},
]

TODAY = date(2026, 10, 28)


class TestTracker(unittest.TestCase):
    def test_summary(self):
        result = summary(ROWS)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["by_status"]["Applied"], 2)
        self.assertEqual(result["by_status"]["Rejected"], 1)

    def test_overdue_excludes_closed(self):
        # B is overdue, C is past deadline but Rejected so excluded.
        self.assertEqual([r["company"] for r in overdue_deadlines(ROWS, TODAY)], ["B"])

    def test_due_soon(self):
        self.assertEqual([r["company"] for r in due_soon(ROWS, 7, TODAY)], ["A"])

    def test_follow_ups_due(self):
        self.assertEqual([r["company"] for r in follow_ups_due(ROWS, TODAY)], ["A"])

    def test_csv_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.csv"
            save_applications(path, ROWS)
            loaded = load_applications(path)
            self.assertEqual(len(loaded), 3)
            self.assertEqual(loaded[0]["company"], "A")

    def test_add(self):
        rows = list(ROWS)
        add_application(rows, company="D", role="Ops", status="Applied")
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["company"], "D")

    def test_render_page_contains_rows(self):
        page = render_page(ROWS)
        self.assertIn("Ops Job Application Tracker", page)
        self.assertIn("OVERDUE", page)
        self.assertIn("FOLLOW-UP DUE", page)

    def test_web_server_responds_200(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{server.server_port}/") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn(b"Ops Job Application Tracker", resp.read())
        finally:
            server.shutdown()
            server.server_close()


class TestTupleKeyNoCollision(unittest.TestCase):
    def test_concat_collision_does_not_share_badge(self):
        # "AB"+"C" == "A"+"BC" as strings, but they are different applications.
        rows = [
            {"company": "AB", "role": "C", "location": "Remote", "work_mode": "Remote",
             "status": "Applied", "applied_date": "2026-10-20", "deadline": "2026-10-25",
             "follow_up_date": "", "contact_email": "", "notes": ""},
            {"company": "A", "role": "BC", "location": "Remote", "work_mode": "Remote",
             "status": "Applied", "applied_date": "2026-10-20", "deadline": "2030-11-20",
             "follow_up_date": "", "contact_email": "", "notes": ""},
        ]
        page = render_page(rows)
        # Only the AB/C row is overdue: exactly one OVERDUE badge.
        self.assertEqual(page.count("OVERDUE"), 1)


class TestCliAndParsing(unittest.TestCase):
    def test_parse_date_blank_and_invalid(self):
        from tracker import parse_date
        self.assertIsNone(parse_date(""))
        self.assertIsNone(parse_date("not-a-date"))
        self.assertEqual(parse_date(" 2026-10-28 "), date(2026, 10, 28))

    def test_load_missing_file_is_empty(self):
        self.assertEqual(load_applications("/nonexistent/apps.csv"), [])

    def test_cli_add_summary_and_list_filter(self):
        import contextlib
        import io
        from cli import main as cli_main
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = str(Path(tmp) / "apps.csv")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli_main([
                    "--csv", csv_path, "add", "--company", "Example Corp",
                    "--role", "Operations Coordinator", "--status", "Applied",
                    "--applied-date", "2026-10-28"]), 0)
                self.assertEqual(cli_main(["--csv", csv_path, "summary"]), 0)
                self.assertEqual(cli_main(
                    ["--csv", csv_path, "list", "--status", "Rejected"]), 0)
            text = out.getvalue()
            self.assertIn("Added:", text)
            self.assertIn("Total: 1", text)
            self.assertIn("  Applied: 1", text)
            self.assertIn("0 application(s)", text)
            rows = load_applications(csv_path)
            self.assertEqual(rows[0]["company"], "Example Corp")




class TestMalformedInput(unittest.TestCase):
    def test_missing_columns_do_not_crash(self):
        import tempfile, os
        from tracker import load_applications as load, summary as summ
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
            fh.write("company,role\nAcme,Coordinator\n")
            name = fh.name
        try:
            rows = load(name)
            self.assertEqual(summ(rows)["total"], 1)
            self.assertEqual(rows[0]["status"], "")
        finally:
            os.unlink(name)

    def test_add_rejects_blank_and_bad_dates(self):
        from tracker import add_application
        with self.assertRaises(ValueError):
            add_application([], company="  ", role="Coordinator")
        with self.assertRaises(ValueError):
            add_application([], company="Acme", role="Coordinator",
                            deadline="next Friday")


if __name__ == "__main__":
    unittest.main(verbosity=2)
