"""Presidio remote recognizer that calls Opami Protect (``POST /v1/detect``)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from opami_protect import OpamiProtect
from presidio_analyzer import RecognizerResult, RemoteRecognizer

from .mapping import SUPPORTED_ENTITIES, map_entity

if TYPE_CHECKING:
    from presidio_analyzer.nlp_engine import NlpArtifacts

__all__ = ["OpamiProtectRecognizer"]

# The API returns spans without a confidence value, so every span gets this score.
DEFAULT_SCORE = 0.85


class OpamiProtectRecognizer(RemoteRecognizer):
    """Send text to Opami Protect and return the findings as Presidio results.

    Uses only the detect call. Nothing is stored between calls. API errors
    (including 429 with ``Retry-After``, handled by the SDK's retries) are
    raised as ``opami_protect`` exceptions; this class never turns a failure
    into an empty result.

    Args:
        client: An ``OpamiProtect`` client. Defaults to ``OpamiProtect()``,
            which reads ``OPAMI_API_KEY``.
        score: Score given to every result (the API returns none).
        supported_language: Language this recognizer is registered for.
        exclude: Opami types to leave alone (sent to the API as ``exclude``).
    """

    def __init__(
        self,
        client: OpamiProtect | None = None,
        *,
        score: float = DEFAULT_SCORE,
        supported_language: str = "en",
        exclude: list[str] | None = None,
        name: str = "OpamiProtectRecognizer",
    ) -> None:
        self._client = client
        self.score = score
        self.exclude = list(exclude) if exclude else None
        super().__init__(
            supported_entities=list(SUPPORTED_ENTITIES),
            name=name,
            supported_language=supported_language,
            version="0.1.0",
        )

    def load(self) -> None:  # nothing to load: the model runs behind the API
        pass

    def get_supported_entities(self) -> list[str]:
        return list(self.supported_entities)

    @property
    def client(self) -> OpamiProtect:
        if self._client is None:
            self._client = OpamiProtect()
        return self._client

    def analyze(
        self,
        text: str,
        entities: list[str] | None = None,
        nlp_artifacts: NlpArtifacts | None = None,
    ) -> list[RecognizerResult]:
        if not text:
            return []  # nothing to scan; the API refuses empty text
        wanted = set(entities) if entities else None
        if wanted is not None and not wanted & set(self.supported_entities):
            return []  # nothing we can return was asked for: no API call needed
        result = self.client.detect(text, output="detections", exclude=self.exclude)
        out: list[RecognizerResult] = []
        for d in result.detections:
            entity = map_entity(d.type)
            if wanted is not None and entity not in wanted:
                continue
            out.append(RecognizerResult(entity, d.start, d.end, self.score))
        return out
