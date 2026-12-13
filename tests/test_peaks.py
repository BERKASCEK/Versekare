import tempfile
import unittest
from pathlib import Path

from app.db import Database
from app.lrc import Line
from app.peaks import (
    ANALYZER_VERSION,
    DropDetector,
    repeated_section_starts,
    select_top_peaks,
)


def _quiet(detector: DropDetector, count: int) -> list:
    events = []
    for _ in range(count):
        event = detector.push(-30.0, -32.0, 0.02)
        if event is not None:
            events.append(event)
    return events


def _explode(detector: DropDetector, count: int = 10) -> list:
    events = []
    for _ in range(count):
        event = detector.push(-8.0, -10.0, 0.5)
        if event is not None:
            events.append(event)
    return events


def _starts(events: list) -> list:
    return [event for event in events if event.phase == "start"]


def _ends(events: list) -> list:
    return [event for event in events if event.phase == "end"]


class DropDetectorTest(unittest.TestCase):
    def test_detects_rise_and_close_as_one_interval(self):
        detector = DropDetector(
            min_gap=8.0,
            confirm_s=0.5,
            warmup=2.0,
            min_peak_s=1.0,
            release_s=0.3,
        )
        _quiet(detector, 30)

        events = _explode(detector, 12)
        events.extend(_quiet(detector, 10))

        starts = _starts(events)
        ends = _ends(events)
        self.assertEqual(len(starts), 1)
        self.assertEqual(len(ends), 1)
        self.assertGreater(starts[0].at, 2.5)
        self.assertGreater(ends[0].end, ends[0].at)
        self.assertGreaterEqual(ends[0].score, 0.5)
        self.assertGreater(ends[0].level_db, 0.0)

    def test_ramped_explosion_starts_near_its_beginning(self):
        detector = DropDetector(min_gap=8.0, confirm_s=0.5, warmup=2.0)
        _quiet(detector, 30)

        events = []
        # 1 saniyede 10 dB yükselen gerçek bir drop; yavaş fade değil.
        for step in range(10):
            event = detector.push(-28.0 + step, -30.0 + step, 0.05 + step * 0.01)
            if event is not None:
                events.append(event)
        events.extend(_explode(detector, 10))
        events.extend(_quiet(detector, 10))

        starts = _starts(events)
        self.assertEqual(len(starts), 1)
        self.assertGreaterEqual(starts[0].at, 2.6)
        self.assertLessEqual(starts[0].at, 4.0)

    def test_cooldown_blocks_second_explosion(self):
        detector = DropDetector(
            min_gap=8.0,
            confirm_s=0.5,
            warmup=2.0,
            min_peak_s=0.8,
            release_s=0.2,
        )
        _quiet(detector, 30)
        first = _explode(detector, 12)
        first.extend(_quiet(detector, 10))
        self.assertEqual(len(_starts(first)), 1)

        # min_gap dolmadan ikinci patlama gelirse yeni zirve başlamamalı.
        _quiet(detector, 30)
        blocked = _explode(detector, 10)

        self.assertEqual(_starts(blocked), [])

    def test_moderate_sustained_rise_is_detected(self):
        detector = DropDetector(min_gap=8.0, confirm_s=0.5, warmup=2.0)
        _quiet(detector, 50)

        events = []
        for _ in range(16):
            event = detector.push(-26.3, -30.5, 0.12)
            if event is not None:
                events.append(event)
        events.extend(_quiet(detector, 10))

        self.assertEqual(len(_starts(events)), 1)
        self.assertEqual(len(_ends(events)), 1)

    def test_max_candidates_per_track(self):
        detector = DropDetector(
            min_gap=6.0,
            confirm_s=0.4,
            warmup=2.0,
            max_candidates=3,
            min_peak_s=0.8,
            release_s=0.2,
        )
        events = []
        for _ in range(4):
            events.extend(_quiet(detector, 70))
            events.extend(_explode(detector, 8))
            events.extend(_quiet(detector, 10))

        complete = [event for event in _ends(events) if event.score > 0.0]
        self.assertEqual(len(complete), 3)

    def test_short_hit_is_not_a_peak(self):
        detector = DropDetector(min_gap=8.0, confirm_s=0.6, warmup=2.0)
        _quiet(detector, 50)

        events = []
        for _ in range(4):
            event = detector.push(-8.0, -10.0, 0.5)
            if event is not None:
                events.append(event)
        events.extend(_quiet(detector, 20))

        self.assertEqual(events, [])
        self.assertEqual(detector.last_stats.get("emitted", 0), 0)

    def test_small_energy_rise_is_not_a_peak(self):
        detector = DropDetector(min_gap=8.0, confirm_s=0.6, warmup=2.0)
        _quiet(detector, 50)

        events = []
        for _ in range(30):
            event = detector.push(-28.0, -30.0, 0.1)
            if event is not None:
                events.append(event)
        events.extend(_quiet(detector, 10))

        self.assertEqual(events, [])

    def test_volume_step_is_an_interval(self):
        detector = DropDetector(min_gap=8.0, confirm_s=0.5, warmup=2.0)
        _quiet(detector, 30)

        events = []
        for _ in range(10):
            event = detector.push(-18.0, -30.0, 0.02)
            if event is not None:
                events.append(event)
        events.extend(_quiet(detector, 10))

        self.assertEqual(len(_starts(events)), 1)
        self.assertEqual(len(_ends(events)), 1)

    def test_long_peak_closes_at_max_duration(self):
        detector = DropDetector(
            min_gap=8.0,
            confirm_s=0.5,
            warmup=2.0,
            max_peak_s=6.0,
        )
        _quiet(detector, 30)

        events = []
        for _ in range(120):  # 12 saniye kesintisiz yüksek ses
            event = detector.push(-8.0, -10.0, 0.5)
            if event is not None:
                events.append(event)

        ends = _ends(events)
        self.assertEqual(len(ends), 1)
        self.assertAlmostEqual(float(ends[0].end) - ends[0].at, 6.0, places=1)


class SectionTest(unittest.TestCase):
    def test_repeated_block_starts_are_found(self):
        lines = [
            Line(0.0, None, "bir"),
            Line(2.0, None, "iki"),
            Line(4.0, None, "üç"),
            Line(6.0, None, "dört"),
            Line(10.0, None, "bir"),
            Line(12.0, None, "iki"),
            Line(14.0, None, "üç"),
            Line(16.0, None, "dört"),
        ]

        starts = repeated_section_starts(lines)

        self.assertIn(0.0, starts)
        self.assertIn(10.0, starts)

    def test_short_lyrics_have_no_sections(self):
        self.assertEqual(repeated_section_starts([Line(0.0, None, "a")]), [])


class SelectionTest(unittest.TestCase):
    def test_selects_top_scored_intervals_and_keeps_time_order(self):
        peaks = [
            {"at": 10.0, "end": 14.0, "score": 0.5},
            {"at": 20.0, "end": 25.0, "score": 0.7},
            {"at": 30.0, "end": 36.0, "score": 0.9},
            {"at": 40.0, "end": 46.0, "score": 0.8},
            {"at": 50.0, "end": 55.0, "score": 0.6},
            {"at": 1.0, "end": 3.0, "score": 1.0},
            {"at": 60.0, "end": 60.1, "score": 1.0},
        ]

        selected = select_top_peaks(peaks, max_peaks=3)

        self.assertEqual([item["at"] for item in selected], [20.0, 30.0, 40.0])


class AnalysisCacheTest(unittest.TestCase):
    def test_roundtrip_and_version_check(self):
        folder = tempfile.mkdtemp()
        db = Database(Path(folder) / "test.db")
        try:
            peaks = [{"at": 32.4, "end": 39.8, "score": 0.91, "kind": "drop"}]

            db.put_analysis("coldplay|yellow", ANALYZER_VERSION, 266.0, peaks)
            stored = db.get_analysis("coldplay|yellow", ANALYZER_VERSION)

            self.assertIsNotNone(stored)
            self.assertEqual(stored["peaks"][0]["at"], 32.4)
            self.assertEqual(stored["peaks"][0]["end"], 39.8)
            self.assertIsNone(db.get_analysis("coldplay|yellow", ANALYZER_VERSION + 1))
        finally:
            db._conn.close()


if __name__ == "__main__":
    unittest.main()
