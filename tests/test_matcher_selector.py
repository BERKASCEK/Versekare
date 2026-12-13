import unittest

import numpy as np

from app.matcher import MATCHER_VERSION, MAX_USES_PER_PHOTO, PhotoMatcher


class _Line:
    def __init__(self, text: str):
        self.text = text


def _matcher(matrix: np.ndarray) -> PhotoMatcher:
    matcher = PhotoMatcher.__new__(PhotoMatcher)
    matcher._ids = list(range(matrix.shape[1]))
    matcher._scene = np.zeros((matrix.shape[1], 1), dtype=np.float32)
    matcher._hooks = np.zeros((matrix.shape[1], 1), dtype=np.float32)
    matcher._keywords = {}
    matcher.scores = lambda texts: matrix[: len(texts)].copy()
    return matcher


class SelectorDiversityTest(unittest.TestCase):
    def test_matcher_version_bumped(self):
        self.assertEqual(MATCHER_VERSION, 4)

    def test_quota_limits_a_dominant_photo(self):
        lines = [_Line("satir") for _ in range(20)]
        matrix = np.zeros((20, 10), dtype=np.float32)
        matrix[:, 0] = 10.0
        story = _matcher(matrix).storyboard(lines)
        counts = {}
        for entry in story:
            if not entry["hold"]:
                counts[entry["photo_id"]] = counts.get(entry["photo_id"], 0) + 1
        self.assertLessEqual(max(counts.values()), MAX_USES_PER_PHOTO)
        self.assertEqual(len(counts), 10)

    def test_quota_can_be_disabled(self):
        lines = [_Line("satir") for _ in range(20)]
        matrix = np.zeros((20, 10), dtype=np.float32)
        matrix[:, 0] = 10.0
        story = _matcher(matrix).storyboard(lines, max_uses=0)
        counts = {}
        for entry in story:
            if not entry["hold"]:
                counts[entry["photo_id"]] = counts.get(entry["photo_id"], 0) + 1
        self.assertEqual(counts[0], 20)

    def test_initial_usage_downranks_recent_photo(self):
        lines = [_Line("satir") for _ in range(20)]
        matrix = np.zeros((20, 2), dtype=np.float32)
        matrix[:, 0] = 1.0
        matrix[:, 1] = 0.9
        story = _matcher(matrix).storyboard(
            lines, max_uses=0, initial_usage={0: 10.0}
        )
        counts = {}
        for entry in story:
            if not entry["hold"]:
                counts[entry["photo_id"]] = counts.get(entry["photo_id"], 0) + 1
        self.assertGreater(counts.get(1, 0), counts.get(0, 0))
        self.assertLess(counts.get(0, 0), 10)


if __name__ == "__main__":
    unittest.main()