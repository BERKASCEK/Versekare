import shutil
import tempfile
import unittest
from pathlib import Path

from app.db import Database, normalize_fit


class PhotoFitStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fit-test-"))
        self.db = Database(self.tmp / "app.db")
        self.first = self.db.put_photo("one.jpg", 1.0, 100, caption="bir")
        self.second = self.db.put_photo("two.jpg", 1.0, 100, caption="iki")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_default_is_cover(self):
        self.assertEqual(self.db.get_photo(self.first)["fit"], "cover")

    def test_set_photo_fit(self):
        self.assertTrue(self.db.set_photo_fit(self.first, "contain"))
        self.assertEqual(self.db.get_photo(self.first)["fit"], "contain")

    def test_invalid_fit_falls_back_to_cover(self):
        self.db.set_photo_fit(self.first, "contain")
        self.db.set_photo_fit(self.first, "bogus")
        self.assertEqual(self.db.get_photo(self.first)["fit"], "cover")

    def test_legacy_auto_becomes_cover(self):
        with self.db._lock:  # noqa: SLF001
            self.db._conn.execute("UPDATE photos SET fit = 'auto'")  # noqa: SLF001
            self.db._conn.commit()  # noqa: SLF001
        self.db.close()
        self.db = Database(self.tmp / "app.db")
        self.assertEqual(self.db.get_photo(self.first)["fit"], "cover")

    def test_set_photos_fit_bulk(self):
        updated = self.db.set_photos_fit([self.first, self.second], "cover")
        self.assertEqual(updated, 2)
        self.assertEqual(self.db.get_photo(self.first)["fit"], "cover")
        self.assertEqual(self.db.get_photo(self.second)["fit"], "cover")

    def test_missing_photo_returns_false(self):
        self.assertFalse(self.db.set_photo_fit(999999, "contain"))

    def test_normalize_fit(self):
        self.assertEqual(normalize_fit("CONTAIN"), "contain")
        self.assertEqual(normalize_fit(None), "cover")
        self.assertEqual(normalize_fit("bozuk"), "cover")
        self.assertEqual(normalize_fit("auto"), "cover")


if __name__ == "__main__":
    unittest.main()