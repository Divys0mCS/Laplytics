"""Original fictional fixtures only: chronology, leakage, and fail-closed scope."""
import csv
from dataclasses import replace
from datetime import datetime, timedelta
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from app.live.staging import lap_level_experiment as experiment
from app.live.staging.research_features import ResearchAuthority


AUTH = ResearchAuthority(fictional_self_test=True)


def duration(t):
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"0 days {int(h):02}:{int(m):02}:{s:06.3f}"


def lap_row(n, *, origin=datetime(2024, 1, 1), driver=7, finish=None):
    start = (n-1)*90
    end = start+90 if finish is None else finish
    return {"Time": duration(end), "Driver": "AAA", "DriverNumber": str(driver),
            "LapTime": duration(90), "LapTimeSeconds": "90", "LapNumber": str(n),
            "PitOutTime": "", "PitInTime": "", "Compound": "MEDIUM", "TyreLife": str(n),
            "LapStartTime": duration(start), "LapStartDate": (origin+timedelta(seconds=start)).isoformat(),
            "Deleted": "False", "FastF1Generated": "False", "IsAccurate": "True"}


def weather_row(t, track=30):
    return {"Time": duration(t), "AirTemp": "25", "TrackTemp": str(track), "Humidity": "50",
            "Pressure": "1000", "WindSpeed": "1", "Rainfall": "False"}


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def fixture(root):
    for index, session in enumerate(experiment.SESSIONS):
        origin = datetime(2024, 1, 1)+timedelta(hours=index*3)
        stem = f"2024-Fictional Grand Prix-{session}"
        rows = [lap_row(n, origin=origin) for n in range(1, 15)]
        # Distinct CSVs and weather per session, still fictional.
        write_csv(root/f"{stem}.csv", rows, experiment.LAP_FIELDS)
        write_csv(root/f"{stem}-weather.csv", [weather_row(t, track=30+index)
                  for t in range(0, 14*90+1, 60)], experiment.WEATHER_FIELDS)


def examples(rows, weather):
    drivers, _ = experiment.parse_laps(rows, season=2024)
    return experiment.make_examples(drivers, experiment.parse_weather(weather))


class LapLevelExperimentTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        fixture(self.root)

    def prepare(self):
        return experiment.prepare_weekend(self.root, season=2024, event="Fictional Grand Prix",
                authority=AUTH, confirm_private_authorization=False)

    def test_five_session_experiment_not_cross_circuit_acceptance(self):
        dataset, summaries, digest = self.prepare()
        result = experiment.evaluate_weekend(dataset, summaries, digest, authority=AUTH)
        self.assertEqual(result["train_examples"], 26)
        self.assertEqual([x["role"] for x in summaries], list(experiment.ROLES))
        self.assertEqual(set(result["metrics"]), {"Practice 3", "Qualifying", "Race"})
        self.assertEqual(result["classification"], "fictional_lap_experiment")
        self.assertFalse(result["real_telemetry_experiment_passed"])
        self.assertFalse(result["cross_circuit_generalization_verified"])
        self.assertFalse(result["model_saved"])

    def test_target_tyre_and_future_weather_do_not_enter_anchor_vector(self):
        rows = [lap_row(1), lap_row(2)]
        weather = [weather_row(0), weather_row(90, 31), weather_row(91, 99)]
        a = examples(rows, weather)[0]
        rows[1].update(Compound="SOFT", TyreLife="44", LapTime=duration(95), LapTimeSeconds="95")
        weather[2]["TrackTemp"] = "88"
        b = examples(rows, weather)[0]
        self.assertEqual(a.vector, b.vector)
        self.assertEqual(a.anchor, a.weather_time)
        self.assertEqual(a.target_start, a.anchor)
        self.assertEqual(b.target, 95)

    def test_no_future_weather_or_stale_weather(self):
        rows = [lap_row(1), lap_row(2)]
        self.assertEqual(examples(rows, [weather_row(91)]), ())
        older = lap_row(1, finish=600)
        older["LapStartTime"] = duration(510)
        older["LapStartDate"] = datetime(2024, 1, 1, 0, 8, 30).isoformat()
        next_row = lap_row(2, finish=690)
        next_row["LapStartTime"] = duration(600)
        next_row["LapStartDate"] = datetime(2024, 1, 1, 0, 10).isoformat()
        self.assertEqual(examples([older, next_row], [weather_row(1)]), ())

    def test_do_not_bridge_missing_or_ineligible_laps(self):
        rows = [lap_row(1), lap_row(3)]
        self.assertEqual(examples(rows, [weather_row(0), weather_row(60)]), ())
        rows = [lap_row(1), lap_row(2), lap_row(3)]
        rows[1]["Deleted"] = "True"
        self.assertEqual(examples(rows, [weather_row(0), weather_row(60), weather_row(120)]), ())

    def test_reject_target_started_before_anchor(self):
        rows = [lap_row(1), lap_row(2)]
        rows[0]["Time"] = duration(91)
        self.assertEqual(examples(rows, [weather_row(60)]), ())

    def test_duplicate_and_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            examples([lap_row(1), lap_row(1)], [weather_row(0)])
        row = lap_row(2)
        row["LapTimeSeconds"] = "91"
        with self.assertRaisesRegex(ValueError, "Conflicting lap timing"):
            examples([lap_row(1), row], [weather_row(0)])
        with self.assertRaisesRegex(ValueError, "chronological"):
            experiment.parse_weather([weather_row(1), weather_row(0)])

    def test_authorization_before_io(self):
        with patch.object(experiment, "_directory") as read:
            with self.assertRaises(ValueError):
                experiment.run_weekend(self.root, season=2024, event="Fictional Grand Prix",
                     confirm_private_authorization=True, confirm_training_authorization=False, env={})
            with self.assertRaises(ValueError):
                experiment.run_weekend(self.root, season=2024, event="Fictional Grand Prix",
                    confirm_private_authorization=False, confirm_training_authorization=True,
                    env={"LAPLYTICS_ML_APPROVAL_REFERENCE": "fictional"})
            read.assert_not_called()

    def test_duplicate_file_rejected(self):
        a = self.root / "2024-Fictional Grand Prix-Practice 1.csv"
        b = self.root / "2024-Fictional Grand Prix-Practice 2.csv"
        b.write_bytes(a.read_bytes())
        with self.assertRaisesRegex(ValueError, "Reused"):
            self.prepare()

    def test_wrong_session_order_and_weather_envelope_rejected(self):
        p = self.root / "2024-Fictional Grand Prix-Practice 2.csv"
        write_csv(p, [lap_row(n, origin=datetime(2024, 1, 1)+timedelta(minutes=10))
                      for n in range(1, 15)], experiment.LAP_FIELDS)
        with self.assertRaisesRegex(ValueError, "overlap|chronological"):
            self.prepare()
        for bad_key, bad_value in [("Humidity", "101"), ("TrackTemp", "1e300"),
                                   ("Pressure", "0"), ("WindSpeed", "-1")]:
            row = weather_row(0)
            row[bad_key] = bad_value
            with self.assertRaisesRegex(ValueError, "diagnostic envelope"):
                experiment.parse_weather([row])

    def test_candidate_comparison_is_explicit_and_strict(self):
        items = examples([lap_row(1), lap_row(2)], [weather_row(90)])
        self.assertFalse(experiment._metrics(items, [90])["candidate_improved_mae"])
        self.assertFalse(experiment._metrics(items, [100])["candidate_improved_mae"])
        self.assertTrue(experiment._metrics([replace(items[0], target=91)], [91])["candidate_improved_mae"])

    def test_input_size_limit_and_path_traversal(self):
        with patch.object(experiment, "MAX_FILE_BYTES", 5):
            with self.assertRaisesRegex(ValueError, "byte budget"):
                self.prepare()
        with self.assertRaises(ValueError):
            experiment.prepare_weekend(self.root, season=2024, event="../escape", authority=AUTH,
                                      confirm_private_authorization=False)

    def test_fit_uses_only_first_two_sessions(self):
        dataset, summaries, digest = self.prepare()
        before = experiment.evaluate_weekend(dataset, summaries, digest, authority=AUTH)
        dataset["Race"] = tuple(replace(x, target=x.target+20) for x in dataset["Race"])
        after = experiment.evaluate_weekend(dataset, summaries, digest, authority=AUTH)
        self.assertEqual(before["metrics"]["Practice 3"], after["metrics"]["Practice 3"])
        self.assertEqual(before["metrics"]["Qualifying"], after["metrics"]["Qualifying"])
        self.assertNotEqual(before["metrics"]["Race"], after["metrics"]["Race"])


if __name__ == "__main__":
    unittest.main()
