import httpx
import pytest
from opami_protect import UnauthorizedError
from presidio_analyzer import RecognizerResult

from presidio_opami import ENTITY_MAP, SUPPORTED_ENTITIES, OpamiProtectRecognizer, map_entity
from tests.conftest import TEXT, make_client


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
