import json

import httpx
import pytest
import spacy
from opami_protect import OpamiProtect
from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import SpacyNlpEngine

TEXT = "Contact Jane Doe at jane@example.com about Acme."


def _det(text, needle, typ, i):
    s = text.index(needle)
    return {"text": needle, "type": typ, "start": s, "end": s + len(needle), "entity_id": f"e{i}"}


def body(text=TEXT):
    return {
        "request_id": "req_1",
        "model": "protect-v1",
        "detections": [
            _det(text, "Jane Doe", "person.name.full", 1),
            _det(text, "jane@example.com", "contact.email", 2),
            _det(text, "Acme", "organization.company", 3),
        ],
        "usage": {"characters": len(text), "cost_eur": "0.0001", "cost_usd": "0.0001"},
    }


def make_client(handler):
    return OpamiProtect(api_key="opk_test", max_retries=0, _transport=httpx.MockTransport(handler))


@pytest.fixture
def requests_seen():
    return []


@pytest.fixture
def client(requests_seen):
    def handler(request):
        requests_seen.append(json.loads(request.content))
        return httpx.Response(200, json=body(requests_seen[-1]["text"]))

    return make_client(handler)


class BlankNlp(SpacyNlpEngine):
    """A spaCy engine with no model download, so tests need no network."""

    def __init__(self, languages=None):
        self.languages = list(languages or ["en"])
        super().__init__(
            models=[{"lang_code": lang, "model_name": "blank"} for lang in self.languages]
        )

    def load(self):
        self.nlp = {}
        for lang in self.languages:
            nlp = spacy.blank(lang)
            nlp.add_pipe("sentencizer")
            self.nlp[lang] = nlp


@pytest.fixture
def make_engine():
    def build(recognizer):
        nlp = BlankNlp()
        nlp.load()
        registry = RecognizerRegistry(supported_languages=["en"])
        registry.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
        registry.add_recognizer(recognizer)
        return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])

    return build
