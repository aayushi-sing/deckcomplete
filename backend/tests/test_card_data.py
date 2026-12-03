from copy import deepcopy

import pytest

from app.core.card_data import normalize_tcgdex_card
from app.core.models import CardSnapshot


def sample():
    return {
        "id": "test-007",
        "name": "Pokémon Example",
        "category": "Pokemon",
        "stage": "Basic",
        "localId": "007",
        "set": {"id": "test"},
        "regulationMark": "J",
        "image": "https://assets.tcgdex.net/en/example/test/007",
    }, {"id": "test", "tcgOnline": "TST"}


def test_basic_pokemon_maps_without_mutating_inputs():
    card, set_data = sample()
    before = deepcopy((card, set_data))
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.model_dump() == {
        "id": "tcgdex:test-007", "name": "Pokémon Example",
        "supertype": "Pokémon", "subtypes": ["Basic"],
        "set_id": "tcgdex:test", "set_code": "TST", "number": "007",
        "regulation_mark": "J",
        "image_url": "https://assets.tcgdex.net/en/example/test/007/high.webp",
    }
    assert result.issues == []
    assert (card, set_data) == before


@pytest.mark.parametrize("stage, expected", [("Stage1", "Stage 1"), ("Stage2", "Stage 2")])
def test_evolution_stage_is_normalized(stage, expected):
    card, set_data = sample()
    card["stage"] = stage
    assert normalize_tcgdex_card(card, set_data).card.subtypes == [expected]


@pytest.mark.parametrize("energy_type", ["Basic", "Special"])
def test_energy_classification_uses_fields_not_name(energy_type):
    card, set_data = sample()
    card.update(category="Energy", energyType=energy_type, name="Unfamiliar energy")
    del card["stage"]
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.supertype == "Energy"
    assert result.card.subtypes == [energy_type]
    assert result.issues == []


def test_trainer_classification():
    card, set_data = sample()
    card.update(category="Trainer", trainerType="Supporter")
    del card["stage"]
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.supertype == "Trainer"
    assert result.card.subtypes == ["Supporter"]


def test_missing_optional_data_is_unknown_and_reported_without_legality_guess():
    card, set_data = sample()
    for field in ["stage", "regulationMark", "image"]:
        del card[field]
    del set_data["tcgOnline"]
    card["legal"] = {"standard": True}
    set_data["releaseDate"] = "2026-11-06"
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.subtypes is None
    assert result.card.regulation_mark is None
    assert result.card.set_code is None
    assert result.card.image_url is None
    assert {issue.field for issue in result.issues} == {
        "subtypes", "regulation_mark", "set_code", "image_url",
    }
    assert all(issue.card_id == "tcgdex:test-007" and issue.reason.strip() for issue in result.issues)


def test_unknown_category_is_not_guessed_from_name():
    card, set_data = sample()
    card.update(category="Unexpected", name="Basic Energy")
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.supertype is None
    assert result.card.subtypes is None
    assert {issue.field for issue in result.issues} == {"supertype", "subtypes"}


@pytest.mark.parametrize("field,value", [
    ("id", ""), ("id", None), ("name", "  "), ("name", 123),
    ("localId", ""), ("localId", True), ("localId", 1.5),
])
def test_malformed_card_identity_fails(field, value):
    card, set_data = sample()
    card[field] = value
    with pytest.raises(ValueError):
        normalize_tcgdex_card(card, set_data)


def test_numeric_card_number_becomes_text():
    card, set_data = sample()
    card["localId"] = 7
    assert normalize_tcgdex_card(card, set_data).card.number == "7"


@pytest.mark.parametrize("set_data", [{}, {"id": ""}, {"id": "other"}])
def test_missing_or_conflicting_set_identity_fails(set_data):
    card, _ = sample()
    with pytest.raises(ValueError):
        normalize_tcgdex_card(card, set_data)


def test_malformed_optional_fields_are_unknown_with_issues():
    card, set_data = sample()
    card.update(stage=3, regulationMark=[], image="javascript:alert(1)")
    set_data["tcgOnline"] = 42
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.subtypes is None
    assert result.card.regulation_mark is None
    assert result.card.image_url is None
    assert result.card.set_code is None
    assert len(result.issues) == 4


def test_same_name_printings_remain_separate():
    card, set_data = sample()
    first = normalize_tcgdex_card(card, set_data).card
    card.update(id="test-008", localId="008")
    second = normalize_tcgdex_card(card, set_data).card
    assert first.name == second.name
    assert first.id != second.id


def test_snapshot_records_explicit_scope_and_provenance():
    card, set_data = sample()
    record = normalize_tcgdex_card(card, set_data).card
    snapshot = CardSnapshot(
        source="tcgdex", source_revision=None,
        downloaded_at="2026-12-03T00:00:00Z", cards=[record],
    )
    assert snapshot.schema_version == 1
    assert snapshot.language == "en"
    assert snapshot.scope == "physical-tcg"
    assert snapshot.source_revision is None
    assert snapshot.cards == [record]


def test_question_mark_number_preserves_exact_source_identity():
    card, set_data = sample()
    card.update(id="exu-%3F", localId="%3F", set={"id": "exu"})
    set_data["id"] = "exu"
    before = deepcopy(card)
    result = normalize_tcgdex_card(card, set_data)
    assert result.card.number == "?"
    assert result.card.id == "tcgdex:exu-%3F"
    assert card == before


@pytest.mark.parametrize("number", ["007", "7", "!", "A-1", "%3f", "%253F", "%2F", "?"])
def test_other_card_number_strings_remain_unchanged(number):
    card, set_data = sample()
    card["localId"] = number
    assert normalize_tcgdex_card(card, set_data).card.number == number
