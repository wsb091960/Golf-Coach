import json
import unittest
from types import SimpleNamespace

from app.services.lesson_report_readiness import assess_lesson_evidence


class LessonEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.scope = dict(analysis_id="a", student_id="s", session_id="c", video_id="v", lesson_id="l")
        self.record = dict(
            **self.scope, kind="overlay", sha256="abc", stored_filename="source.png",
            reviews=[dict(approved=True, observation="Observed", problem="Priority", drill="Practice")],
        )

    def analysis(self, records):
        return SimpleNamespace(id="a", student_id="s", session_id="c", original_video_id="v",
                               extra_metrics_json=json.dumps({"lesson_onform_evidence": records}))

    def test_approved_scoped_evidence(self):
        analysis = self.analysis([self.record])
        original = analysis.extra_metrics_json
        result = assess_lesson_evidence(analysis, "l")
        self.assertTrue(result["evidence_review_complete"])
        self.assertEqual(result["approved_sources"], ["abc"])
        self.assertEqual(analysis.extra_metrics_json, original)

    def test_foreign_records_do_not_count(self):
        for field in self.scope:
            with self.subTest(field=field):
                record = dict(self.record, **{field: "other"})
                self.assertFalse(assess_lesson_evidence(self.analysis([record]), "l")["evidence_review_complete"])

    def test_latest_review_controls(self):
        record = dict(self.record, reviews=self.record["reviews"] + [dict(approved=False)])
        result = assess_lesson_evidence(self.analysis([record]), "l")
        self.assertEqual(result["pending_sources"], ["abc"])
        self.assertFalse(result["evidence_review_complete"])

    def test_missing_evidence_or_corrupt_json(self):
        analysis = self.analysis([])
        analysis.extra_metrics_json = "{"
        self.assertFalse(assess_lesson_evidence(analysis, "l")["evidence_review_complete"])
        for field in ("sha256", "stored_filename"):
            record = dict(self.record, **{field: ""})
            self.assertFalse(assess_lesson_evidence(self.analysis([record]), "l")["evidence_review_complete"])


if __name__ == "__main__":
    unittest.main()
