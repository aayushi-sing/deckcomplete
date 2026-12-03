import json
from pathlib import Path

import pytest

from scripts.fetch_cards import DownloadError, discover, download_dry_run, load_scope_manifest
from tests.test_fetch_cards import FakeClient, add_cards, catalog, set_data


def included(*ids):
    return [{"id": value, "status": "included", "reason": "Reviewed test fixture",
             "review_date": "2026-12-03"} for value in ids]


def test_manifest_excludes_miscp_with_owner_review_reason():
    path = Path(__file__).resolve().parents[1] / "scripts/set_scope.json"
    manifest = load_scope_manifest(path)
    assert manifest["miscp"] == {
        "id": "miscp", "status": "excluded",
        "reason": "one card, misc series, not needed for Standard decklists",
        "review_date": "2026-12-03",
    }


@pytest.mark.parametrize("field,value", [
    ("reason", None), ("reason", ""), ("reason", "  "),
    ("review_date", None), ("review_date", ""), ("review_date", "2026-02-30"),
    ("status", "maybe"),
])
def test_manifest_rejects_missing_or_invalid_review_fields(tmp_path, field, value):
    entry = included("old")[0]
    if value is None:
        del entry[field]
    else:
        entry[field] = value
    path = tmp_path / "scope.json"
    path.write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(DownloadError, match=field):
        load_scope_manifest(path)


def test_manifest_rejects_duplicate_set_ids(tmp_path):
    path = tmp_path / "scope.json"
    path.write_text(json.dumps(included("old", "old")), encoding="utf-8")
    with pytest.raises(DownloadError, match="Duplicate"):
        load_scope_manifest(path)


def test_unexplained_set_is_reported_without_preventing_metadata_completion():
    data = catalog()
    data["sets/old"]["serie"] = {"id": "misc", "name": "Miscellaneous"}
    client = FakeClient(data)
    result = discover(client)
    review = result["needs_review"][0]
    assert review["id"] == "old"
    assert review["name"] == "Old Promos"
    assert review["serie_id"] == "misc"
    assert review["release_date"] == "2000-01-01"
    assert review["card_count"] == 1
    assert review["documentation_url"] is None
    assert "not verified" in review["documentation_note"]
    assert "sets/new" in client.paths
    assert all(not path.startswith("cards/") for path in client.paths)


@pytest.mark.parametrize("status", [None, "excluded"])
def test_download_refuses_sets_without_explicit_inclusion_before_any_card_request(tmp_path, status):
    data = catalog()
    add_cards(data)
    data["sets/old"]["serie"]["id"] = "misc"
    client = FakeClient(data)
    manifest = {entry["id"]: entry for entry in included("new")}
    if status is not None:
        manifest["old"] = {**included("old")[0], "status": status}
    discovery = discover(client)
    client.paths.clear()
    with pytest.raises(DownloadError, match="old"):
        download_dry_run(client, discovery, ["old", "new"], tmp_path, scope=manifest)
    assert client.paths == []
    assert not (tmp_path / "dry-run/cards.json").exists()


@pytest.mark.parametrize("entry", [None, "not an object", {}, {"status": "included"}])
def test_manifest_rejects_non_object_or_missing_id(tmp_path, entry):
    path = tmp_path / "scope.json"
    path.write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(DownloadError):
        load_scope_manifest(path)


def test_verified_physical_series_downloads_without_manifest_entry(tmp_path):
    data = catalog()
    add_cards(data)
    client = FakeClient(data)
    discovery = discover(client, scope={})
    report = download_dry_run(client, discovery, ["old", "new"], tmp_path, scope={})
    assert report["card_count"] == 2
    assert client.paths.count("cards/old-1") == 1
    assert client.paths.count("cards/new-1") == 1


def test_exclusion_blocks_verified_series_before_any_request(tmp_path):
    data = catalog()
    client = FakeClient(data)
    discovery = discover(client, scope={})
    manifest = {"old": {**included("old")[0], "status": "excluded"}}
    client.paths.clear()
    with pytest.raises(DownloadError, match="old"):
        download_dry_run(client, discovery, ["old", "new"], tmp_path, scope=manifest)
    assert client.paths == []


def test_explicit_inclusion_allows_outside_series_download(tmp_path):
    data = catalog()
    add_cards(data)
    data["sets/old"]["serie"]["id"] = "misc"
    manifest = {"old": included("old")[0]}
    client = FakeClient(data)
    discovery = discover(client, scope=manifest)
    report = download_dry_run(client, discovery, ["old", "new"], tmp_path, scope=manifest)
    assert report["card_count"] == 2
    assert "cards/old-1" in client.paths


def test_manifest_exclusion_overrides_series_and_inclusion_resolves_unknown_series():
    data = catalog()
    data["sets/old"]["serie"]["id"] = "misc"
    manifest = {entry["id"]: entry for entry in included("old", "mid")}
    manifest["mid"]["status"] = "excluded"
    result = discover(FakeClient(data), scope=manifest)
    assert [s["id"] for s in result["sets"]] == ["old", "new"]
    assert result["needs_review"] == []
    assert result["excluded_sets"][0]["id"] == "mid"
    assert result["comparisons"][0]["card_count"] == 2


def test_unexplained_selected_sets_are_named_together_before_any_requests(tmp_path):
    data = catalog()
    data["sets/old"]["serie"]["id"] = "misc"
    data["sets/new"]["serie"]["id"] = "misc"
    client = FakeClient(data)
    discovery = discover(client)
    client.paths.clear()
    with pytest.raises(DownloadError, match="old.*new"):
        download_dry_run(client, discovery, ["old", "new"], tmp_path, scope={})
    assert client.paths == []
