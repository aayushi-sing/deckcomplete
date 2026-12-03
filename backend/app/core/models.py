from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ParsedCardLine(BaseModel):
    quantity: int = Field(gt=0)
    name: str = Field(min_length=1)
    set_code: str | None = None
    number: str | None = None


class UnrecognizedLine(BaseModel):
    line_number: int = Field(ge=1)
    text: str
    reason: str = Field(min_length=1)


class ParseResult(BaseModel):
    cards: list[ParsedCardLine]
    unrecognized_lines: list[UnrecognizedLine]


class DeckCard(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(gt=0)


class Decklist(BaseModel):
    name: str
    cards: list[DeckCard]


class MissingCard(BaseModel):
    name: str
    needed: int
    owned: int


class DeckMatch(BaseModel):
    deck_name: str
    owned_cards: int
    total_cards: int
    percent_owned: float
    missing: list[MissingCard]


class AnalysisResult(BaseModel):
    unrecognized_lines: list[UnrecognizedLine]
    matches: list[DeckMatch]


class CardRecord(BaseModel):
    """One printing, independent of the upstream JSON field names."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    supertype: Literal["Pokémon", "Trainer", "Energy"] | None = None
    subtypes: list[str] | None = None
    set_id: str = Field(min_length=1)
    set_code: str | None = None
    number: str = Field(min_length=1)
    regulation_mark: str | None = None
    image_url: str | None = None


class CardImportIssue(BaseModel):
    card_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CardImportResult(BaseModel):
    card: CardRecord
    issues: list[CardImportIssue]


class CardSnapshot(BaseModel):
    schema_version: Literal[1] = 1
    source: str = Field(min_length=1)
    source_revision: str | None = None
    downloaded_at: datetime
    language: Literal["en"] = "en"
    scope: Literal["physical-tcg"] = "physical-tcg"
    cards: list[CardRecord]
