"""The one table that maps Opami detection types to Presidio entity names.

Opami types are dotted (``person.name.full``). Lookup order for a type:

1. the longest dotted prefix found in ``ENTITY_MAP`` (so ``person.name.full``
   matches ``person.name``, and ``contact.email`` matches itself);
2. otherwise ``OPAMI_<FIRST SEGMENT>`` (for example ``health.dosage`` becomes
   ``OPAMI_HEALTH``), when that category is in ``CATEGORY_ENTITIES``;
3. otherwise ``OPAMI_UNKNOWN`` (this includes the API's ``unknown`` type).
"""

from __future__ import annotations

# Opami type (or dotted prefix) -> Presidio entity name.
ENTITY_MAP: dict[str, str] = {
    "person.name": "PERSON",
    "person.age": "AGE",
    "person.birth_date": "DATE_TIME",
    "contact.email": "EMAIL_ADDRESS",
    "contact.phone": "PHONE_NUMBER",
    "location.address": "LOCATION",
    "location.city": "LOCATION",
    "location.region": "LOCATION",
    "location.country": "LOCATION",
    "location.postal_code": "LOCATION",
    "location.coordinates": "LOCATION",
    "location.venue": "LOCATION",
    "time.date": "DATE_TIME",
    "time.datetime": "DATE_TIME",
    "time.clock": "DATE_TIME",
    "banking.card": "CREDIT_CARD",
    "banking.IBAN": "IBAN_CODE",
    "banking.crypto_wallet": "CRYPTO",
    "network.IP": "IP_ADDRESS",
    "network.URL": "URL",
    "government_id.social_security": "US_SSN",
    "government_id.passport": "US_PASSPORT",
    "government_id.driving_license": "US_DRIVER_LICENSE",
    "identity.nationality": "NRP",
    "identity.religion": "NRP",
    "identity.political": "NRP",
    "organization.healthcare": "ORGANIZATION",
    "organization.company": "ORGANIZATION",
}

# Opami top-level categories that have no closer Presidio name.
CATEGORIES = (
    "artifact", "authentication", "banking", "business", "contact", "education",
    "employment", "event", "financial", "government_id", "health", "identity",
    "legal", "location", "network", "organization", "person", "project",
    "relationship", "time", "travel", "vehicle",
)
CATEGORY_ENTITIES: dict[str, str] = {c: f"OPAMI_{c.upper()}" for c in CATEGORIES}
UNKNOWN_ENTITY = "OPAMI_UNKNOWN"

SUPPORTED_ENTITIES: list[str] = sorted(
    set(ENTITY_MAP.values()) | set(CATEGORY_ENTITIES.values()) | {UNKNOWN_ENTITY}
)


def map_entity(opami_type: str) -> str:
    """Return the Presidio entity name for an Opami detection type."""
    parts = opami_type.split(".")
    for n in range(len(parts), 0, -1):
        hit = ENTITY_MAP.get(".".join(parts[:n]))
        if hit:
            return hit
    return CATEGORY_ENTITIES.get(parts[0], UNKNOWN_ENTITY)
