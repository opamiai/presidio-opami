"""Presidio remote recognizer that calls Opami Protect (``POST /v1/detect``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opami_protect import OpamiProtect
from presidio_analyzer import RecognizerResult, RemoteRecognizer

from .mapping import SUPPORTED_ENTITIES, map_entity

if TYPE_CHECKING:
    from presidio_analyzer.nlp_engine import NlpArtifacts

__all__ = ["OpamiProtectRecognizer"]

# The API's confidence score is not passed on: every span gets this score.
DEFAULT_SCORE = 0.85

# Opami Protect refuses texts over 20,000 characters per detect call (HTTP 413 text_too_long).
MAX_CHARS = 20_000
# Characters shared by consecutive chunks, so an entity on a border is seen whole.
OVERLAP = 200


def _chunks(text: str) -> list[tuple[int, str]]:
    """Split ``text`` into ``(offset, chunk)`` pairs of at most ``MAX_CHARS`` characters.

    A chunk is cut before the last whitespace in ``(start + OVERLAP, start + MAX_CHARS]``,
    or hard-cut at the limit when there is none. The next chunk starts ``OVERLAP``
    characters before the previous end, moved just after the first whitespace in
    ``text[end - OVERLAP : end - OVERLAP // 2]`` if there is one, so the overlap is
    always at least ``OVERLAP // 2`` characters and starts strictly increase.
    """
    n = len(text)
    out: list[tuple[int, str]] = []
    start = 0
    while True:
        if n - start <= MAX_CHARS:
            out.append((start, text[start:]))
            return out
        limit = start + MAX_CHARS
        end = limit
        for i in range(limit, start + OVERLAP, -1):
            if text[i].isspace():
                end = i
                break
        out.append((start, text[start:end]))
        nxt = end - OVERLAP
        for j in range(nxt, end - OVERLAP // 2):
            if text[j].isspace():
                nxt = j + 1
                break
        start = nxt


class OpamiProtectRecognizer(RemoteRecognizer):
    """Send text to Opami Protect and return the findings as Presidio results.

    Uses only the detect call. Nothing is stored between calls. API errors
    (including 429 with ``Retry-After``, handled by the SDK's retries) are
    raised as ``opami_protect`` exceptions; this class never turns a failure
    into an empty result.

    Args:
        client: An ``OpamiProtect`` client. Defaults to ``OpamiProtect()``,
            which reads ``OPAMI_API_KEY``.
        score: Score given to every result (the API's own score is not used).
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
        if len(text) <= MAX_CHARS:
            result = self.client.detect(text, output="detections", exclude=self.exclude)
            out: list[RecognizerResult] = []
            for d in result.detections:
                entity = map_entity(d.type)
                if wanted is not None and entity not in wanted:
                    continue
                out.append(RecognizerResult(entity, d.start, d.end, self.score))
            return out

        # Long text: one call per chunk. No try/except, so an API error on any
        # chunk propagates and no partial list is returned.
        spans: list[tuple[str, int, int]] = []
        for offset, chunk in _chunks(text):
            result = self.client.detect(chunk, output="detections", exclude=self.exclude)
            for d in result.detections:
                entity = map_entity(d.type)
                if wanted is not None and entity not in wanted:
                    continue
                spans.append((entity, d.start + offset, d.end + offset))
        # Pass 1: drop a span when a kept span of the same entity contains it (equal
        # spans included). Wider spans come first at the same start, so every kept span
        # starts at or before the current one: containment is just end <= max kept end.
        spans.sort(key=lambda s: (s[1], -s[2]))
        max_end: dict[str, int] = {}
        kept: list[tuple[str, int, int]] = []
        for entity, start, end in spans:
            if entity in max_end and end <= max_end[entity]:
                continue
            max_end[entity] = end
            kept.append((entity, start, end))
        # Pass 2: union spans of the same entity that overlap or touch (an entity cut
        # differently by the calls on either side of a chunk border). Different entities
        # are never merged. Kept spans are in start order, so each span can only extend
        # the last merged span of its own entity.
        merged: list[list[Any]] = []
        last: dict[str, list[Any]] = {}
        for entity, start, end in kept:
            prev = last.get(entity)
            if prev is not None and start <= prev[2]:
                prev[2] = max(prev[2], end)
                continue
            span = [entity, start, end]
            merged.append(span)
            last[entity] = span
        merged.sort(key=lambda s: (s[1], s[2]))
        return [RecognizerResult(e, s, t, self.score) for e, s, t in merged]
