import json

import httpx
import pytest
from opami_protect import UnauthorizedError
from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer,
    RecognizerRegistry,
    RecognizerResult,
)

from presidio_opami import ENTITY_MAP, SUPPORTED_ENTITIES, OpamiProtectRecognizer, map_entity
from tests.conftest import TEXT, BlankNlp, make_client


def test_returns_spans_and_entity_names(client, requests_seen):
    rec = OpamiProtectRecognizer(client)
    res = rec.analyze(TEXT, None, None)
    assert [(r.entity_type, TEXT[r.start : r.end]) for r in res] == [
        ("PERSON", "Jane Doe"),
        ("EMAIL_ADDRESS", "jane@example.com"),
        ("ORGANIZATION", "Acme"),
    ]
    assert all(isinstance(r, RecognizerResult) and r.score == 0.85 for r in res)
    assert requests_seen[0]["text"] == TEXT


def test_entities_filter(client):
    res = OpamiProtectRecognizer(client).analyze(TEXT, ["EMAIL_ADDRESS"], None)
    assert [r.entity_type for r in res] == ["EMAIL_ADDRESS"]


def test_unsupported_entities_make_no_api_call(requests_seen, client):
    assert OpamiProtectRecognizer(client).analyze(TEXT, ["NOT_OURS"], None) == []
    assert requests_seen == []


def test_declares_entities_and_stores_nothing(client):
    rec = OpamiProtectRecognizer(client)
    assert set(ENTITY_MAP.values()) <= set(rec.get_supported_entities())
    assert rec.get_supported_entities() == SUPPORTED_ENTITIES
    before = dict(vars(rec))
    rec.analyze(TEXT, None, None)
    assert vars(rec) == before


def test_exclude_is_sent(requests_seen, client):
    OpamiProtectRecognizer(client, exclude=["person"]).analyze(TEXT, None, None)
    assert requests_seen[0]["exclude"] == ["person"]


def test_mapping():
    assert map_entity("person.name.first") == "PERSON"
    assert map_entity("contact.phone") == "PHONE_NUMBER"
    assert map_entity("health.dosage") == "OPAMI_HEALTH"
    assert map_entity("unknown") == "OPAMI_UNKNOWN"
    assert map_entity("entity.unknown.unknown_identifier") == "OPAMI_UNKNOWN"
    assert map_entity("brand.new") == "OPAMI_UNKNOWN"


def test_works_in_analyzer_engine_with_builtin_recognizer(client, make_engine):
    engine = make_engine(OpamiProtectRecognizer(client))
    text = TEXT + " Reach us at 4111 1111 1111 1111."
    found = {(r.entity_type, text[r.start : r.end]) for r in engine.analyze(text, language="en")}
    assert ("PERSON", "Jane Doe") in found  # Opami
    assert ("EMAIL_ADDRESS", "jane@example.com") in found  # Opami and built-in
    assert ("CREDIT_CARD", "4111 1111 1111 1111") in found  # built-in only (mock ignores it)


@pytest.mark.parametrize(
    "status,code,exc",
    [(401, "unauthorized", UnauthorizedError), (503, "model_unavailable", None)],
)
def test_api_error_raises(status, code, exc, make_engine):
    def handler(request):
        return httpx.Response(status, json={"error": {"code": code, "message": "no"}})

    rec = OpamiProtectRecognizer(make_client(handler))
    with pytest.raises(Exception) as e:
        rec.analyze(TEXT, None, None)
    assert type(e.value).__module__.startswith("opami_protect")
    if exc:
        assert isinstance(e.value, exc)
    with pytest.raises(type(e.value)):
        make_engine(rec).analyze(TEXT, language="en")


def test_connection_failure_raises():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(Exception) as e:
        OpamiProtectRecognizer(make_client(handler)).analyze(TEXT, None, None)
    assert type(e.value).__module__.startswith("opami_protect")


def test_empty_text_returns_nothing(requests_seen, client):
    assert OpamiProtectRecognizer(client).analyze("", None, None) == []
    assert requests_seen == []


# --- texts over the API's 20,000-character limit -------------------------------

from collections import Counter  # noqa: E402

from presidio_opami import recognizer as rec_mod  # noqa: E402
from presidio_opami.recognizer import MAX_CHARS, OVERLAP, _chunks  # noqa: E402


def _filler(n):
    return ("word " * (n // 5 + 1))[:n]


def _put(text, pos, needle):
    return text[:pos] + needle + text[pos + len(needle) :]


def test_constants():
    assert (MAX_CHARS, OVERLAP) == (20_000, 200)


def test_chunks_short_text_is_one_chunk():
    assert _chunks("abc") == [(0, "abc")]
    t = _filler(MAX_CHARS)
    assert _chunks(t) == [(0, t)]


def test_chunks_cover_overlap_and_bound():
    text = _filler(65_000)
    chunks = _chunks(text)
    assert len(chunks) > 3
    starts = [o for o, _ in chunks]
    assert starts == sorted(set(starts))
    for (o, c), (o2, _) in zip(chunks, chunks[1:], strict=False):
        assert len(c) <= MAX_CHARS
        assert text[o : o + len(c)] == c
        assert o + len(c) - o2 >= OVERLAP // 2  # overlap
        assert o2 > o
        assert text[o + len(c)].isspace()  # cut falls on whitespace
        assert text[o2 - 1].isspace()  # next chunk starts after whitespace
    o, c = chunks[-1]
    assert o + len(c) == len(text)  # last chunk reaches the end
    assert chunks[0][0] == 0


def test_chunks_no_whitespace():
    text = "a" * 50_000
    chunks = _chunks(text)
    assert [o for o, _ in chunks] == [0, 19_800, 39_600]
    assert all(len(c) <= MAX_CHARS for _, c in chunks)
    assert chunks[-1][0] + len(chunks[-1][1]) == 50_000


def test_chunks_lone_whitespace_near_end_keeps_overlap():
    text = "a" * 19_999 + " " + "b" * 30_000  # only whitespace at index 19,999
    (o1, c1), (o2, _), *_ = _chunks(text)
    end1 = o1 + len(c1)
    assert end1 == 19_999
    assert o2 == end1 - OVERLAP
    assert end1 - o2 >= OVERLAP // 2


def _empty_handler(seen):
    def handler(request):
        payload = json.loads(request.content)
        seen.append(payload)
        return httpx.Response(
            200,
            json={
                "request_id": "r",
                "model": "protect-v1",
                "detections": [],
                "usage": {"characters": len(payload["text"]), "cost_eur": "0", "cost_usd": "0"},
            },
        )

    return handler


def test_exactly_max_chars_makes_one_request():
    seen = []
    text = _filler(MAX_CHARS)
    OpamiProtectRecognizer(make_client(_empty_handler(seen))).analyze(text, None, None)
    assert len(seen) == 1 and seen[0]["text"] == text


def test_no_whitespace_text_finishes_within_limit():
    seen = []
    OpamiProtectRecognizer(make_client(_empty_handler(seen))).analyze("a" * 50_000, None, None)
    assert len(seen) == 3
    assert all(len(r["text"]) <= MAX_CHARS for r in seen)


def test_error_on_second_chunk_propagates():
    seen = []
    ok = _empty_handler(seen)

    def handler(request):
        if len(seen) == 1:
            seen.append(None)
            return httpx.Response(401, json={"error": {"code": "unauthorized", "message": "no"}})
        return ok(request)

    rec = OpamiProtectRecognizer(make_client(handler))
    with pytest.raises(UnauthorizedError):
        rec.analyze(_filler(45_000), None, None)
    assert len(seen) == 2


def test_exclude_sent_on_every_chunk():
    seen = []
    OpamiProtectRecognizer(make_client(_empty_handler(seen)), exclude=["person"]).analyze(
        _filler(45_000), None, None
    )
    assert len(seen) == 3
    assert all(r["exclude"] == ["person"] for r in seen)


NEEDLES = {
    "mid1@example.com": ("contact.email", "EMAIL_ADDRESS"),
    "mid2@example.com": ("contact.email", "EMAIL_ADDRESS"),
    "mid3@example.com": ("contact.email", "EMAIL_ADDRESS"),
    "dup@example.com": ("contact.email", "EMAIL_ADDRESS"),
    "Maria Fernanda Lopez": ("person.name.full", "PERSON"),
    "Maria": ("person.name.first", "PERSON"),  # fragment of the border name
}


def _needle_handler(seen):
    def handler(request):
        payload = json.loads(request.content)
        seen.append(payload)
        chunk = payload["text"]
        dets = []
        for needle, (typ, _) in NEEDLES.items():
            i = chunk.find(needle)
            while i != -1:
                dets.append(
                    {
                        "text": needle,
                        "type": typ,
                        "start": i,
                        "end": i + len(needle),
                        "entity_id": f"e{len(dets)}",
                    }
                )
                i = chunk.find(needle, i + 1)
        return httpx.Response(
            200,
            json={
                "request_id": "r",
                "model": "protect-v1",
                "detections": dets,
                "usage": {"characters": len(chunk), "cost_eur": "0", "cost_usd": "0"},
            },
        )

    return handler


def test_long_text_offsets_and_dedupe():
    base = _filler(45_000)
    (_, c1), (s2, _), _ = _chunks(base)
    end1 = len(c1)
    name = "Maria Fernanda Lopez"
    text = _put(base, end1 - len("Maria Fernanda"), name)  # its second space sits at end1
    dup_pos = s2 + 20
    text = _put(text, dup_pos, "dup@example.com")
    text = _put(text, 10_000, "mid1@example.com")
    text = _put(text, 30_000, "mid2@example.com")
    text = _put(text, 43_000, "mid3@example.com")

    chunks = _chunks(text)
    assert len(chunks) == 3
    start2, end1 = chunks[1][0], len(chunks[0][1])
    name_start = text.index(name)
    name_end = name_start + len(name)
    dup_start = text.index("dup@example.com")
    dup_end = dup_start + len("dup@example.com")
    assert start2 <= dup_start and dup_end <= end1
    assert start2 <= name_start < end1 < name_end

    seen = []
    res = OpamiProtectRecognizer(make_client(_needle_handler(seen))).analyze(text, None, None)
    assert len(seen) == 3
    assert all(text[r.start : r.end] in NEEDLES for r in res)  # full-text offsets
    found = Counter((r.entity_type, text[r.start : r.end]) for r in res)
    assert found == {
        ("EMAIL_ADDRESS", "mid1@example.com"): 1,
        ("EMAIL_ADDRESS", "mid2@example.com"): 1,
        ("EMAIL_ADDRESS", "mid3@example.com"): 1,
        ("EMAIL_ADDRESS", "dup@example.com"): 1,
        ("PERSON", name): 1,  # whole name once, no separate "Maria"
    }
    assert [(r.start, r.end) for r in res] == sorted((r.start, r.end) for r in res)


def test_long_text_entities_filter_and_different_entities_kept():
    text = _put(_filler(45_000), 100, "mid1@example.com")
    seen = []
    res = OpamiProtectRecognizer(make_client(_needle_handler(seen))).analyze(
        text, ["EMAIL_ADDRESS"], None
    )
    assert [(r.entity_type, text[r.start : r.end]) for r in res] == [
        ("EMAIL_ADDRESS", "mid1@example.com")
    ]
    assert rec_mod.MAX_CHARS == 20_000


def test_government_id_maps_to_opami_government_id():
    for t in (
        "government_id.passport",
        "government_id.social_security",
        "government_id.driving_license",
        "government_id.national_id",
    ):
        assert map_entity(t) == "OPAMI_GOVERNMENT_ID"
    for name in ("US_SSN", "US_PASSPORT", "US_DRIVER_LICENSE"):
        assert name not in SUPPORTED_ENTITIES
    assert "OPAMI_GOVERNMENT_ID" in SUPPORTED_ENTITIES


def _fixed_handler(per_call):
    """Return the given ``(type, start, end)`` detections for the n-th detect call."""
    calls = iter(per_call)

    def handler(request):
        payload = json.loads(request.content)
        dets = [
            {"text": "x", "type": t, "start": s, "end": e, "entity_id": f"e{i}"}
            for i, (t, s, e) in enumerate(next(calls))
        ]
        return httpx.Response(
            200,
            json={
                "request_id": "r",
                "model": "protect-v1",
                "detections": dets,
                "usage": {"characters": len(payload["text"]), "cost_eur": "0", "cost_usd": "0"},
            },
        )

    return handler


def _two_chunk_spans(first, second):
    """Analyze a two-chunk text; spans are (type, start, end) in the second chunk."""
    text = _filler(25_000)
    chunks = _chunks(text)
    assert len(chunks) == 2
    off = chunks[1][0]
    first_call = [(t, s + off, e + off) for t, s, e in first]  # first chunk starts at 0
    handler = _fixed_handler([first_call, second])  # second call reports chunk-relative spans
    res = OpamiProtectRecognizer(make_client(handler)).analyze(text, None, None)
    return off, [(r.entity_type, r.start, r.end) for r in res]


def test_chunked_overlapping_same_entity_spans_merge():
    off, res = _two_chunk_spans([("contact.email", 100, 105)], [("contact.email", 103, 110)])
    assert res == [("EMAIL_ADDRESS", off + 100, off + 110)]


def test_chunked_touching_same_entity_spans_merge():
    off, res = _two_chunk_spans([("contact.email", 100, 105)], [("contact.email", 105, 110)])
    assert res == [("EMAIL_ADDRESS", off + 100, off + 110)]


def test_chunked_non_overlapping_same_entity_spans_stay_two():
    off, res = _two_chunk_spans([("contact.email", 100, 105)], [("contact.email", 106, 110)])
    assert res == [("EMAIL_ADDRESS", off + 100, off + 105), ("EMAIL_ADDRESS", off + 106, off + 110)]


def test_chunked_overlapping_different_entities_stay_two():
    off, res = _two_chunk_spans([("contact.email", 100, 105)], [("contact.phone", 103, 110)])
    assert [r[0] for r in res] == ["EMAIL_ADDRESS", "PHONE_NUMBER"]
    assert [(r[1], r[2]) for r in res] == [(off + 100, off + 105), (off + 103, off + 110)]


def _multi_engine(*recognizers):
    nlp = BlankNlp(["en", "pt"])
    nlp.load()
    registry = RecognizerRegistry(supported_languages=["en", "pt"])
    for rec in recognizers:
        registry.add_recognizer(rec)
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en", "pt"])


def test_portuguese_uses_portuguese_recognizer(client, requests_seen):
    engine = _multi_engine(
        OpamiProtectRecognizer(client=client, supported_language="en"),
        OpamiProtectRecognizer(client=client, supported_language="pt"),
    )
    found = {(r.entity_type, TEXT[r.start : r.end]) for r in engine.analyze(TEXT, language="pt")}
    assert {
        ("PERSON", "Jane Doe"),
        ("EMAIL_ADDRESS", "jane@example.com"),
        ("ORGANIZATION", "Acme"),
    } <= found
    assert len(requests_seen) == 1
    assert "language" not in requests_seen[0]


def test_english_only_recognizer_makes_no_call_for_portuguese(client, requests_seen):
    other_pt = PatternRecognizer(
        "ZIP", patterns=[Pattern("zip", r"\b\d{5}\b", 0.5)], supported_language="pt"
    )
    engine = _multi_engine(OpamiProtectRecognizer(client=client, supported_language="en"), other_pt)
    assert engine.analyze(TEXT, language="pt") == []
    assert requests_seen == []
