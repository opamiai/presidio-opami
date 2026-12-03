# Draft: pull request to Presidio's integrations list

**Not opened.** For Greg to review. Open only on his go, after `presidio-opami` is published.

**Title:** Add presidio-opami to the integrations list

**Body:**

This adds `presidio-opami` to the list of community integrations.

`presidio-opami` is a remote recognizer (`OpamiProtectRecognizer`, built on `RemoteRecognizer`) that sends text to the Opami Protect API and returns the findings as `RecognizerResult` objects. It is added to an `AnalyzerEngine` registry next to the built-in recognizers, so it is used alongside Presidio, not instead of it.

- Package: `pip install presidio-opami` (MIT, Python 3.11+)
- Source: https://github.com/opamiai/presidio-opami
- Needs an Opami Protect API key (`OPAMI_API_KEY`); the recognizer is a hosted-service client.
- Uses only the detect call; the API keeps neither the text nor the findings, and the recognizer stores nothing.
- Maps Opami types to Presidio entity names (`PERSON`, `EMAIL_ADDRESS`, `LOCATION`, ...) in one documented table; types with no Presidio equivalent are returned as `OPAMI_*` entities. Government IDs come back as `OPAMI_GOVERNMENT_ID`, not Presidio's US-specific `US_SSN`, `US_PASSPORT` or `US_DRIVER_LICENSE`, because Opami does not say which country an ID comes from.
- Tests run against a mocked API.

**Suggested list entry** (adjust to the list's format):

> **Opami Protect** ([presidio-opami](https://github.com/opamiai/presidio-opami)): a remote recognizer that finds private details through the Opami Protect API, for use together with Presidio's own recognizers. Requires an API key.

**Checklist for Greg before opening:** repo is public, package is on PyPI, the exact file and format of Presidio's integrations list is checked at open time, and the wording is still fair to Presidio.
