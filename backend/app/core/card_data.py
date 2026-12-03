from urllib.parse import urlsplit

from app.core.models import CardImportIssue, CardImportResult, CardRecord


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def normalize_tcgdex_card(card: dict, set_data: dict) -> CardImportResult:
    """Convert an English physical-TCG detail response and its set metadata.

    The caller selects language and physical sets before conversion. Missing
    optional data stays unknown; provider legality flags are deliberately unused.
    """
    if not isinstance(card, dict) or not isinstance(set_data, dict):
        raise ValueError("Card and set identity must be supplied as objects")
    source_id = _text(card.get("id"))
    name = _text(card.get("name"))
    source_set_id = _text(set_data.get("id"))
    card_set = card.get("set")
    card_set_id = _text(card_set.get("id")) if isinstance(card_set, dict) else None
    number = card.get("localId")
    if type(number) is int and number >= 0:
        number = str(number)
    number = _text(number)
    if number == "%3F":
        number = "?"
    if not source_id or not name or not number or not source_set_id:
        raise ValueError("Card id, name, number, and set id must be nonempty")
    if card_set_id != source_set_id:
        raise ValueError("Card set id must match the supplied set metadata")

    card_id = f"tcgdex:{source_id}"
    issues: list[CardImportIssue] = []

    def unknown(field: str, reason: str) -> None:
        issues.append(CardImportIssue(card_id=card_id, field=field, reason=reason))

    category = _text(card.get("category"))
    supertype = {"Pokemon": "Pokémon", "Trainer": "Trainer", "Energy": "Energy"}.get(category)
    if supertype is None:
        unknown("supertype", "Missing or unrecognized category.")

    subtype_field = {"Pokemon": "stage", "Trainer": "trainerType", "Energy": "energyType"}.get(category)
    subtype = _text(card.get(subtype_field)) if subtype_field else None
    subtypes = None
    if subtype is None:
        unknown("subtypes", "Missing or malformed classification; do not infer it from the name.")
    else:
        subtypes = [{"Stage1": "Stage 1", "Stage2": "Stage 2"}.get(subtype, subtype)]

    set_code = _text(set_data.get("tcgOnline"))
    if set_code is None:
        unknown("set_code", "Missing or malformed set code; a set id is not a printed code.")
    regulation_mark = _text(card.get("regulationMark"))
    if regulation_mark is None:
        unknown("regulation_mark", "Missing or malformed regulation mark; legality remains unknown.")

    image_url = None
    image = _text(card.get("image"))
    if image:
        try:
            parsed = urlsplit(image)
            if parsed.scheme in {"http", "https"} and parsed.hostname:
                image_url = image.rstrip("/") + "/high.webp"
        except ValueError:
            pass
    if image_url is None:
        unknown("image_url", "Missing or malformed image base URL.")

    return CardImportResult(
        card=CardRecord(
            id=card_id, name=name, supertype=supertype, subtypes=subtypes,
            set_id=f"tcgdex:{source_set_id}", set_code=set_code, number=number,
            regulation_mark=regulation_mark, image_url=image_url,
        ),
        issues=issues,
    )
