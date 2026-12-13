import asyncio
import tempfile
import unittest
from pathlib import Path

from app.config import Config
from app.db import Database
from app.engine import Engine
from app.peaks import ANALYZER_VERSION, Peak


class EnginePeakTest(unittest.IsolatedAsyncioTestCase):
    async def test_intro_peak_is_ignored_when_started_from_beginning(self):
        folder = tempfile.mkdtemp()
        cfg = Config()
        db = Database(Path(folder) / "test.db")
        engine = Engine(cfg, db)
        try:
            engine._track_key = "test|song"
            engine._track_start = 0.0
            engine._peak_origin = 0.0
            engine._loop = asyncio.get_running_loop()

            await engine._handle_live_peak(
                Peak(at=9.4, score=0.9, level_db=24.0, phase="start")
            )
            await engine._handle_live_peak(
                Peak(at=9.4, score=0.9, level_db=24.0, end=13.0, phase="end")
            )

            self.assertEqual(engine._peak_cache, [])
            self.assertEqual(engine._peak_flashes, 0)
        finally:
            db._conn.close()

    async def test_select_replay_filters_intro_peaks_only_at_track_start(self):
        folder = tempfile.mkdtemp()
        cfg = Config()
        db = Database(Path(folder) / "test.db")
        engine = Engine(cfg, db)
        try:
            engine._peak_cache = [
                {"at": 9.4, "end": 14.0, "score": 0.9},
                {"at": 31.3, "end": 38.0, "score": 1.0},
            ]
            engine._track_start = 0.0
            self.assertEqual(
                [item["at"] for item in engine._select_replay()], [31.3]
            )

            engine._track_start = 35.0
            self.assertEqual(
                [item["at"] for item in engine._select_replay()], [9.4, 31.3]
            )
        finally:
            db._conn.close()

    async def test_live_flashes_capped_but_all_intervals_cached(self):
        folder = tempfile.mkdtemp()
        cfg = Config()
        db = Database(Path(folder) / "test.db")
        engine = Engine(cfg, db)
        try:
            engine._track_key = "test|song"
            engine._peak_origin = 0.0
            engine._loop = asyncio.get_running_loop()

            for index in range(11):
                at = 20.0 + index * 30.0
                await engine._handle_live_peak(
                    Peak(
                        at=at,
                        score=0.5,
                        level_db=5.0 + index,
                        phase="start",
                    )
                )
                await engine._handle_live_peak(
                    Peak(
                        at=at,
                        score=0.7 + index * 0.05,
                        level_db=5.0 + index,
                        end=at + 5.0,
                        phase="end",
                    )
                )

            self.assertEqual(len(engine._peak_cache), 10)
            self.assertEqual(engine._peak_flashes, 9)
            self.assertEqual(len(engine._peak_fired), 9)
            self.assertEqual(engine._live_open, {})

            engine._save_analysis()
            stored = db.get_analysis("test|song", ANALYZER_VERSION)

            self.assertIsNotNone(stored)
            self.assertEqual(len(stored["peaks"]), 10)
            self.assertEqual(stored["peaks"][0]["end"], 25.0)
        finally:
            db._conn.close()

    async def test_short_interval_is_not_cached(self):
        folder = tempfile.mkdtemp()
        cfg = Config()
        db = Database(Path(folder) / "test.db")
        engine = Engine(cfg, db)
        try:
            engine._track_key = "test|song"
            engine._peak_origin = 0.0
            engine._loop = asyncio.get_running_loop()

            await engine._handle_live_peak(
                Peak(at=30.0, score=0.5, level_db=5.0, phase="start")
            )
            await engine._handle_live_peak(
                Peak(at=30.0, score=0.0, level_db=5.0, end=30.5, phase="end")
            )

            self.assertEqual(engine._peak_cache, [])
            self.assertEqual(engine._peak_flashes, 1)
        finally:
            db._conn.close()

    async def test_replay_interval_is_capped_to_current_max_seconds(self):
        folder = tempfile.mkdtemp()
        cfg = Config()
        db = Database(Path(folder) / "test.db")
        engine = Engine(cfg, db)
        try:
            engine._track_key = "test|song"
            engine._track_start = 0.0
            engine._peak_origin = 0.0
            item = {"at": 20.0, "end": 32.0, "score": 0.9}
            engine._peak_cache = [item]
            engine._peak_replay = [item]

            calls = []

            async def fake(at, score, duration=None):
                calls.append((at, score, duration))

            engine._broadcast_peak = fake
            await engine._fire_due_peaks(20.5)

            self.assertEqual(len(calls), 1)
            self.assertAlmostEqual(float(calls[0][2]), 5.5, places=1)

            # Yeni sınırın (20 + 6) ötesine geçilince eski aralık ateşlenmez.
            engine._peak_fired.clear()
            engine._peak_flashes = 0
            calls.clear()
            await engine._fire_due_peaks(26.2)

            self.assertEqual(calls, [])
        finally:
            db._conn.close()


if __name__ == "__main__":
    unittest.main()
