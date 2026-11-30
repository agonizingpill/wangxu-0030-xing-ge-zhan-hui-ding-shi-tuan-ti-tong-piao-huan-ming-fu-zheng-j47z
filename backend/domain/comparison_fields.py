"""Encode matching evidence without returning raw identity inputs to readers."""
from difflib import SequenceMatcher
import re
import unicodedata

from pydantic import BaseModel, Field


class ClaimIdentity(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    origin: str = Field(min_length=2, max_length=60)
    contact_suffix: str = Field(pattern=r"^[0-9]{4}$")


FEATURES = ("name_agrees", "origin_agrees", "contact_agrees")


def normalize(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())


def encoding(evidence, attendee):
    name = normalize(evidence.name)
    reference = normalize(attendee["name"])
    return (
        bool(name and reference and SequenceMatcher(None, name, reference, autojunk=False).ratio() >= .82),
        bool(normalize(evidence.origin) and normalize(evidence.origin) == normalize(attendee["origin"])),
        evidence.contact_suffix == attendee["contact_suffix"],
    )
