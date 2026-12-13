from __future__ import annotations

import logging
from typing import Iterable

import numpy as np

log = logging.getLogger(__name__)


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class Embedder:
    """fastembed metin gömme modeli; model yalnızca ilk kullanımda yüklenir."""

    def __init__(
        self,
        model_name: str,
        *,
        providers: list[str] | None = None,
        dim: int = 384,
    ):
        self.model_name = model_name
        self.providers = providers
        self.dim = dim
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            log.info("gömme modeli yükleniyor: %s", self.model_name)
            self._model = TextEmbedding(
                model_name=self.model_name,
                providers=self.providers,
            )
        return self._model

    def embed(self, texts: Iterable[str], batch_size: int = 32) -> np.ndarray:
        items = [text if text.strip() else "empty" for text in texts]
        if not items:
            return np.zeros((0, self.dim), dtype=np.float32)
        model = self._load()
        vectors = np.array(list(model.embed(items, batch_size=batch_size)), dtype=np.float32)
        return l2_normalize(vectors)
