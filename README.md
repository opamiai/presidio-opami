# presidio-opami

**This package sends the text you analyze to the Opami Protect API** (`https://api-protect.opami.ai`), which processes it in the EU and does not store it. Detection does not run on your machine. You need an Opami API key.

Presidio plus Opami. `OpamiProtectRecognizer` is a [Presidio](https://microsoft.github.io/presidio/) remote recognizer that sends text to [Opami Protect](https://console.opami.ai/docs) (`POST /v1/detect`) and returns what it finds as Presidio `RecognizerResult` objects. You add it to an `AnalyzerEngine` next to Presidio's built-in recognizers, so each covers what it is good at.

Presidio keeps doing what it does: its pattern, checksum, context and NER recognizers run as before. Opami adds a second source of findings, including free-text details such as names, organisations, projects and health or legal context. Use either, or both together.

## Install

Needs Python 3.11+ (the minimum of current `presidio-analyzer`).

```bash
pip install presidio-opami
python -m spacy download en_core_web_lg
export OPAMI_API_KEY=opk_...
```

## Use

```python
from presidio_analyzer import AnalyzerEngine
from presidio_opami import OpamiProtectRecognizer

analyzer = AnalyzerEngine()
analyzer.registry.add_recognizer(OpamiProtectRecognizer())  # OpamiProtect() reads OPAMI_API_KEY

text = "Contact Jane Doe at jane@example.com about the Acme deal."
for r in analyzer.analyze(text, language="en"):
    print(r.entity_type, text[r.start : r.end], r.score)
```

Constructor options: `client` (your own `OpamiProtect` client), `score` (default 0.85), `supported_language` (default `"en"`; see [Other languages](#other-languages)), `exclude` (Opami types to skip, sent to the API as `exclude`).

## Other languages

Presidio runs a recognizer only for the language it was registered for, and `OpamiProtectRecognizer` defaults to `"en"`. If your analyzer already supports `"pt"` but the Opami recognizer is registered only for `"en"`, `analyze(..., language="pt")` silently returns no Opami results (and a plain `AnalyzerEngine()` cannot run `"pt"` at all, since it loads only the English spaCy model). Register one recognizer per language, sharing one client:

```python
from opami_protect import OpamiProtect
from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_opami import OpamiProtectRecognizer

languages = ["en", "pt", "fr", "es"]
nlp_engine = NlpEngineProvider(
    nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [
            {"lang_code": "en", "model_name": "en_core_web_lg"},
            {"lang_code": "pt", "model_name": "pt_core_news_sm"},
            {"lang_code": "fr", "model_name": "fr_core_news_sm"},
            {"lang_code": "es", "model_name": "es_core_news_sm"},
        ],
    }
).create_engine()

registry = RecognizerRegistry(supported_languages=languages)
registry.load_predefined_recognizers(languages=languages, nlp_engine=nlp_engine)
client = OpamiProtect()  # one client, shared by every language
for lang in languages:
    registry.add_recognizer(OpamiProtectRecognizer(client=client, supported_language=lang))

analyzer = AnalyzerEngine(registry=registry, nlp_engine=nlp_engine, supported_languages=languages)
text = "Contacte a Maria Silva em maria@example.pt."
for r in analyzer.analyze(text, language="pt"):
    print(r.entity_type, text[r.start : r.end])
```

spaCy needs one model for each language (`python -m spacy download pt_core_news_sm`, and the same for the others). Those models are for Presidio's own recognizers. Opami does not use them.

- The API detects the same way in every language. The language you register only tells Presidio when to run the recognizer, and it is not sent to the API.
- Every language gets the same English entity labels (`PERSON`, `EMAIL_ADDRESS`, `OPAMI_HEALTH` ..., from the table under "Entity names").

Each `analyze` call runs only the recognizer for its language, so it makes one detect call (one per chunk for texts over 20,000 characters). Registering more languages costs nothing until you use them.

## Behaviour

- Only the detect call is used. The API keeps neither your text nor its findings, and the recognizer stores nothing between calls.
- The API returns a confidence `score` with each detection, but this recognizer does not pass it on: every result gets the same `score`, set by the `score` option (default 0.85).
- Errors and `Retry-After` follow the SDK: retries on 429/408/some 503 as documented in `opami_protect`, then an `opami_protect` exception is raised. A failure never comes back as "no findings".
- Calls where none of the requested `entities` can come from Opami make no API call.
- The API takes up to 20,000 characters per detect call (`MAX_CHARS` in `recognizer.py`). A longer text is split at whitespace into chunks of at most 20,000 characters with a 200-character overlap (`OVERLAP`). Results are mapped back to offsets in the full text and duplicates from the overlap are removed, and spans of the same entity that overlap or touch are merged into one (spans of different entities are never merged). A long text costs one call per chunk, and the overlap adds about 1% to the characters billed. An error on any chunk is raised, and no partial result is returned.

## Entity names

One table, in [`src/presidio_opami/mapping.py`](https://github.com/opamiai/presidio-opami/blob/main/src/presidio_opami/mapping.py). A type matches its longest dotted prefix in the table.

| Opami type | Presidio entity |
|---|---|
| `person.name.*` | `PERSON` |
| `person.age` | `AGE` |
| `person.birth_date`, `time.date.*`, `time.datetime`, `time.clock` | `DATE_TIME` |
| `contact.email` | `EMAIL_ADDRESS` |
| `contact.phone` | `PHONE_NUMBER` |
| `location.*` (address, city, region, country, postal_code, coordinates, venue) | `LOCATION` |
| `banking.card` | `CREDIT_CARD` |
| `banking.IBAN` | `IBAN_CODE` |
| `banking.crypto_wallet` | `CRYPTO` |
| `network.IP` | `IP_ADDRESS` |
| `network.URL` | `URL` |
| `government_id.*` (social_security, passport, driving_license, ...) | `OPAMI_GOVERNMENT_ID`. Opami does not say which country an ID comes from, so a US-only label (`US_SSN`, `US_PASSPORT`, `US_DRIVER_LICENSE`) would be wrong for most EU text |
| `identity.nationality`, `identity.religion`, `identity.political` | `NRP` |
| `organization.company`, `organization.healthcare` | `ORGANIZATION` |
| any other type | `OPAMI_<CATEGORY>`, e.g. `health.dosage` → `OPAMI_HEALTH` |
| `unknown` or an unrecognised category | `OPAMI_UNKNOWN` |

`OpamiProtectRecognizer().get_supported_entities()` lists every name it can return.

## Placeholders are not anonymity

This package only finds details. If you replace them with placeholders (Opami's `output="placeholders"`), that is pseudonymisation, not anonymity: the text can still point to a person through context, and whoever holds the placeholder map can reverse it. Treat the result accordingly.

## Develop

```bash
uv sync
uv run pytest
```

Tests use a mocked Opami API and need no keys.

Licence: MIT.
