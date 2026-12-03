"""Presidio plus Opami: a Presidio remote recognizer backed by Opami Protect."""

from .mapping import ENTITY_MAP, SUPPORTED_ENTITIES, map_entity
from .recognizer import OpamiProtectRecognizer

__all__ = ["ENTITY_MAP", "SUPPORTED_ENTITIES", "OpamiProtectRecognizer", "map_entity"]
