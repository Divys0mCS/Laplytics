"""Fictional TracingInsights-shaped inputs only; no real source records."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.live.staging import tracinginsights_review as review
from scripts.review_tracinginsights import main

ENV = {"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "fictional local test only"}


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def fixture(root):
    dump(root / "session_info.json", {
        "t0_date": "2024-01-01T12:00:00",
        "session_status": {"Time": [0, 90], "Status": ["Started", "Ends"]},
        "session_info": {"Key": 100, "Name": "Race",
                         "Meeting": {"Key": 200, "Name": "Fictional Grand Prix",
                                     "Circuit": {"Key": 300}}}})
    dump(root / "drivers.json", {"drivers": [{"driver": "AAA", "dn": "7"}]})
    dump(root / "AAA" / "laptimes.json", {"lap": [1, 2], "drv": ["AAA", "AAA"],
         "dNum": ["7", "7"], "lST": [0, 30], "sesT": [30, 60]})
    lap = {"tel": {"dataKey": "2024-Fictional Grand Prix-Race-AAA-1",
           "time": [0, .25, .5], "speed": [10, 11, 12], "throttle": [10, "None", 101],
           "gear": [1, 1, 1], "rpm": [1000, 1100, 1200], "brake": [0, 0, 1],
           "x": [1, 2, 3], "y": [2, 3, 4], "z": [0, 0, None]}}
    dump(root / "AAA" / "1_tel.json", lap)
    return lap


class TracingInsightsReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lap = fixture(self.root)

    def run_review(self, **kwargs):
        return review.review_tracinginsights(self.root, ("AAA",),
                     confirm_private_authorization=True, env=ENV, **kwargs)

    def test_reports_aggregate_missing_and_processed_provenance(self):
        result = self.run_review()
        row = result["drivers"][0]
        self.assertEqual(result["processed_samples"], 3)
        self.assertEqual(row["telemetry_laps_present"], 1)
        self.assertEqual(row["telemetry_laps_missing"], 1)
        self.assertEqual(row["missing_fields"]["throttle"], 1)
        self.assertEqual(row["outside_diagnostic_envelope"]["throttle"], 1)
        self.assertEqual(row["max_within_lap_gap_s"], .25)
        self.assertFalse(row["source_column_present_in_all_laps"])
        self.assertFalse(result["independent_observation_timestamps_verified"])
        self.assertFalse(result["full_session_coverage_verified"])
        self.assertFalse(result["real_ml_enabled"])
        self.assertNotIn("fictional local test only", json.dumps(result))
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertEqual(result, self.run_review())

    def test_complete_processed_files_never_admitted_even_with_added_columns(self):
        self.lap["tel"]["throttle"] = [1, 2, 3]
        self.lap["tel"]["z"] = [0, 0, 0]
        self.lap["tel"]["Source"] = ["car"] * 3
        self.lap["tel"]["Date"] = ["fake"] * 3
        dump(self.root / "AAA" / "1_tel.json", self.lap)
        self.lap["tel"]["dataKey"] = "2024-Fictional Grand Prix-Race-AAA-2"
        dump(self.root / "AAA" / "2_tel.json", self.lap)
        report = self.run_review()
        self.assertEqual(report["drivers"][0]["telemetry_laps_missing"], 0)
        self.assertEqual(report["assessment"], "processed_archive_not_eligible_for_raw_session_replay")
        self.assertFalse(report["independent_observation_timestamps_verified"])
        self.assertFalse(report["causal_observed_channels_verified"])

    def test_authorization_precedes_file_access(self):
        for confirm, env in [(False, ENV), (True, {})]:
            with patch.object(review, "_private_root") as read:
                with self.assertRaisesRegex(ValueError, "authorized"):
                    review.review_tracinginsights(self.root, ("AAA",),
                          confirm_private_authorization=confirm, env=env)
                read.assert_not_called()

    def test_path_traversal_and_duplicate_selection(self):
        for codes in [("../",), ("AAA", "AAA"), ("BBB",)]:
            with self.assertRaises(ValueError):
                review.review_tracinginsights(self.root, codes,
                        confirm_private_authorization=True, env=ENV)

    def test_identity_and_column_lengths_fail_closed(self):
        for key, value in [("dataKey", "wrong"), ("speed", [10])]:
            with self.subTest(key=key):
                lap = fixture(self.root)
                lap["tel"][key] = value
                dump(self.root / "AAA" / "1_tel.json", lap)
                with self.assertRaises(ValueError):
                    self.run_review()

    def test_non_increasing_time_and_non_numeric_fields_rejected(self):
        for key, value in [("time", [0, .5, .5]), ("speed", [10, "NaN", 20]),
                           ("brake", [0, 2, 1])]:
            with self.subTest(key=key):
                lap = fixture(self.root)
                lap["tel"][key] = value
                dump(self.root / "AAA" / "1_tel.json", lap)
                with self.assertRaises(ValueError):
                    self.run_review()

    def test_file_and_sample_budgets(self):
        with patch.object(review, "MAX_FILE_BYTES", 10):
            with self.assertRaisesRegex(ValueError, "budget"):
                self.run_review()
        with patch.object(review, "MAX_SAMPLES", 2):
            with self.assertRaisesRegex(ValueError, "budget"):
                self.run_review()

    def test_reject_symlink_and_duplicate_json_key(self):
        path = self.root / "AAA" / "1_tel.json"
        path.unlink()
        path.symlink_to(self.root / "drivers.json")
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.run_review()
        path.unlink()
        path.write_text('{"tel":{},"tel":{}}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            self.run_review()

    def test_fingerprint_changes_with_file_bytes(self):
        first = self.run_review()["fingerprint"]
        self.lap["tel"]["speed"][0] += 1
        dump(self.root / "AAA" / "1_tel.json", self.lap)
        self.assertNotEqual(first, self.run_review()["fingerprint"])

    def test_cli_valid_review_is_ineligible_exit_3(self):
        from contextlib import redirect_stdout
        from io import StringIO
        out = StringIO()
        with patch.dict("os.environ", ENV), redirect_stdout(out):
            exit_code = main(["--session", str(self.root), "--driver", "AAA",
                              "--confirm-private-authorization"])
        self.assertEqual(exit_code, 3)
        self.assertFalse(json.loads(out.getvalue())["independent_observation_timestamps_verified"])


if __name__ == "__main__":
    unittest.main()
