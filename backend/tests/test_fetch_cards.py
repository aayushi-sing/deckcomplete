import hashlib
import json
from copy import deepcopy
from urllib.error import HTTPError, URLError

import pytest

from scripts.fetch_cards import (
    CachedClient, DownloadError, atomic_write, discover, download_dry_run,
)


def set_data(set_id, released, count=1, serie="sv", name=None):
    return {
        "id": set_id, "name": name or set_id, "releaseDate": released,
        "serie": {"id": serie}, "cardCount": {"total": count},
        "cards": [{"id": f"{set_id}-{i}", "localId": str(i), "name": "Example"}
                  for i in range(1, count + 1)],
    }


def catalog():
    sets = [set_data("old", "2000-01-01", serie="base", name="Old Promos"),
            set_data("mid", "2023-01-01"), set_data("new", "2024-01-01"),
            set_data("pocket", "2024-10-30", serie="tcgp")]
    data = {"sets": [{"id": s["id"], "name": s["name"]} for s in sets],
            "series/tcgp": {"id": "tcgp", "sets": [{"id": "pocket"}]}}
    data.update({f"sets/{s['id']}": s for s in sets})
    return data


class FakeClient:
    def __init__(self, data):
        self.data = data
        self.paths = []

    def get(self, path):
        self.paths.append(path)
        return deepcopy(self.data[path])


def test_discovery_reports_three_comparisons_without_fetching_cards():
    client = FakeClient(catalog())
    result = discover(client)
    assert [s["id"] for s in result["sets"]] == ["old", "mid", "new"]
    assert result["sets"][0] == {
        "id": "old", "name": "Old Promos", "release_date": "2000-01-01",
        "card_count": 1, "serie_id": "base",
    }
    assert [s["set_count"] for s in result["comparisons"]] == [3, 2, 1]
    assert [s["card_count"] for s in result["comparisons"]] == [3, 2, 1]
    assert [s["cold_requests"] for s in result["comparisons"]] == [8, 7, 6]
    assert [s["remaining_card_requests"] for s in result["comparisons"]] == [3, 2, 1]
    assert result["comparisons"][0]["estimated_seconds"] == [9.6, 12.0]
    assert result["older_promo_sets"] == [result["sets"][0]]
    assert result["discovery_requests"] == 5
    assert all(not path.startswith("cards/") for path in client.paths)
    assert "Standard coverage" in result["warning"]


@pytest.mark.parametrize("problem", ["duplicate_sets", "duplicate_cards", "date", "pocket"])
def test_incomplete_or_ambiguous_discovery_stops(problem):
    data = catalog()
    if problem == "duplicate_sets":
        data["sets"].append(data["sets"][0])
    elif problem == "duplicate_cards":
        data["sets/mid"]["cards"][0]["id"] = "old-1"
    elif problem == "date":
        data["sets/old"]["releaseDate"] = None
    else:
        data["series/tcgp"]["sets"].append({"id": "missing"})
    with pytest.raises(DownloadError):
        discover(FakeClient(data))


def test_unexplained_scope_is_reported_instead_of_stopping():
    data = catalog()
    data["sets/old"]["serie"]["id"] = "unknown-digital"
    result = discover(FakeClient(data))
    assert [s["id"] for s in result["needs_review"]] == ["old"]
    assert [s["id"] for s in result["sets"]] == ["mid", "new"]


@pytest.mark.parametrize("empty", [False, True])
def test_count_mismatch_is_reported_and_excluded_from_comparisons(empty):
    data = catalog()
    data["sets/old"]["cardCount"]["total"] = 2
    if empty:
        data["sets/old"]["cards"] = []
    result = discover(FakeClient(data))
    row = result["incomplete_sets"][0]
    assert row["id"] == "old"
    assert row["name"] == "Old Promos"
    assert row["serie_id"] == "base"
    assert row["release_date"] == "2000-01-01"
    assert row["declared_count"] == 2
    assert row["listed_count"] == (0 if empty else 1)
    assert [s["id"] for s in result["sets"]] == ["mid", "new"]
    assert result["comparisons"][0]["card_count"] == 2


def test_cache_reuses_exact_raw_bytes_and_sends_project_user_agent(tmp_path):
    calls, pauses = [], []

    def transport(request):
        calls.append(request)
        return b' {"id": "old"} \n'

    client = CachedClient(tmp_path, transport=transport, sleep=pauses.append)
    assert client.get("sets/old") == {"id": "old"}
    assert client.get("sets/old") == {"id": "old"}
    assert len(calls) == 1
    assert calls[0].full_url == "https://api.tcgdex.net/v2/en/sets/old"
    assert "DeckComplete" in calls[0].get_header("User-agent")
    assert pauses == [1.0]
    url = "https://api.tcgdex.net/v2/en/sets/old"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    raw_path = tmp_path / "raw" / f"{digest}.json"
    metadata_path = tmp_path / "raw" / f"{digest}.meta.json"
    assert raw_path.read_bytes() == b' {"id": "old"} \n'
    assert metadata_path.is_file()
    assert json.loads(metadata_path.read_text(encoding="utf-8"))["url"] == url
    assert client.cache_hits == 1


def test_dotted_set_ids_are_supported_without_allowing_path_traversal(tmp_path):
    data = catalog()
    data["sets"].append({"id": "ex5.5", "name": "Dotted set"})
    data["sets/ex5.5"] = set_data("ex5.5", "2004-01-01", serie="ex")
    result = discover(FakeClient(data))
    assert result["sets"][-1]["id"] == "ex5.5"
    calls = []
    client = CachedClient(tmp_path, transport=lambda request: calls.append(request) or b'{}', sleep=lambda _: None)
    client.get("sets/ex5.5")
    assert calls[0].full_url.endswith("/sets/ex5.5")
    for path in ["sets/..", "sets/.", "sets/../sets"]:
        with pytest.raises(DownloadError):
            client.get(path)


@pytest.mark.parametrize("code", [429, 500, 503])
def test_repeated_server_errors_stop_after_three_attempts(tmp_path, code):
    calls, pauses = [], []

    def transport(request):
        calls.append(request)
        raise HTTPError(request.full_url, code, "busy", {"Retry-After": "2"}, None)

    client = CachedClient(tmp_path, transport=transport, sleep=pauses.append)
    with pytest.raises(DownloadError, match="3 attempts"):
        client.get("sets")
    assert len(calls) == 3
    assert pauses == [2.0, 2.0]
    assert not list(tmp_path.rglob("*.json"))


def test_network_failure_is_bounded_and_invalid_cache_does_not_trigger_network(tmp_path):
    def offline(request):
        raise URLError("offline")

    client = CachedClient(tmp_path, transport=offline, sleep=lambda _: None)
    with pytest.raises(DownloadError, match="3 attempts"):
        client.get("sets")
    assert client.requests == 3
    good = CachedClient(tmp_path, transport=lambda _: b'[]', sleep=lambda _: None)
    good.get("sets")
    digest = hashlib.sha256(b"https://api.tcgdex.net/v2/en/sets").hexdigest()
    (tmp_path / "raw" / f"{digest}.json").write_text("broken", encoding="utf-8")
    with pytest.raises(DownloadError, match="cache"):
        client.get("sets")
    assert client.requests == 3


def test_redirects_and_external_paths_are_rejected(tmp_path):
    def redirect(request):
        raise HTTPError(request.full_url, 302, "redirect", {"Location": "https://elsewhere.invalid"}, None)

    client = CachedClient(tmp_path, transport=redirect, sleep=lambda _: None)
    with pytest.raises(DownloadError):
        client.get("sets")
    for path in ["../sets", "https://elsewhere.invalid", "cards/a?x=1"]:
        with pytest.raises(DownloadError):
            client.get(path)
    assert client.requests == 1


def add_cards(data):
    for set_id in ["old", "new"]:
        data[f"cards/{set_id}-1"] = {
            "id": f"{set_id}-1", "name": "Example", "localId": "1",
            "set": {"id": set_id}, "category": "Pokemon", "stage": "Basic",
        }
    data["cards/new-1"]["regulationMark"] = "H"


def included_test_scope():
    return {set_id: {"id": set_id, "status": "included", "reason": "Reviewed test fixture",
                     "review_date": "2026-12-03"} for set_id in ["old", "new", "mid"]}


def test_dry_run_downloads_complete_sets_and_reports_fields_marks_and_issues(tmp_path):
    data = catalog()
    add_cards(data)
    client = FakeClient(data)
    discovery = discover(client)
    result = download_dry_run(client, discovery, ["old", "new"], tmp_path, scope=included_test_scope())
    snapshot = json.loads((tmp_path / "dry-run/cards.json").read_text(encoding="utf-8"))
    assert len(snapshot["cards"]) == 2
    assert result["regulation_marks_by_set"] == {"old": [], "new": ["H"]}
    assert result["fields"]["stage"]["values"]["Basic"]["count"] == 2
    assert result["fields"]["category"]["values"]["Pokemon"]["count"] == 2
    assert result["fields"]["energyType"]["missing"] == 2
    assert result["fields"]["trainerType"]["missing"] == 2
    assert result["fields"]["regulationMark"]["missing"] == 1
    assert result["issues"]
    assert result["snapshot_bytes"] == (tmp_path / "dry-run/cards.json").stat().st_size
    assert (tmp_path / "dry-run/report.json").exists()
    assert not (tmp_path / "app/data/cards.json").exists()


@pytest.mark.parametrize("problem", ["over_cap", "same_era", "duplicate", "missing_card", "wrong_card"])
def test_dry_run_rejects_invalid_selection_or_identity_before_output(tmp_path, problem):
    data = catalog()
    add_cards(data)
    discovery = discover(FakeClient(data))
    selected = ["old", "new"]
    if problem == "over_cap":
        discovery["sets"][0]["card_count"] = 101
    elif problem == "same_era":
        selected = ["mid", "new"]
    elif problem == "duplicate":
        selected = ["old", "old"]
    elif problem == "missing_card":
        data["sets/old"]["cards"] = []
    else:
        data["cards/old-1"]["id"] = "wrong"
    with pytest.raises(DownloadError):
        download_dry_run(FakeClient(data), discovery, selected, tmp_path, scope=included_test_scope())
    assert not (tmp_path / "dry-run/cards.json").exists()


def test_atomic_failure_preserves_existing_output(tmp_path, monkeypatch):
    destination = tmp_path / "cards.json"
    destination.write_bytes(b"previous complete snapshot")

    def fail(*args):
        raise OSError("replace failed")

    monkeypatch.setattr("scripts.fetch_cards.os.replace", fail)
    with pytest.raises(OSError):
        atomic_write(destination, b"new")
    assert destination.read_bytes() == b"previous complete snapshot"


def test_refresh_bypasses_only_selected_cached_path_once(tmp_path):
    calls = []
    replies = iter([b'{"id":"wp","cards":[]}', b'[]', b'{"id":"wp","cards":[{"id":"wp-1"}]}'])
    client = CachedClient(tmp_path, transport=lambda req: calls.append(req.full_url) or next(replies), sleep=lambda _: None)
    client.get("sets/wp")
    client.get("sets")
    assert client.get("sets/wp", refresh=True)["cards"] == [{"id": "wp-1"}]
    assert client.get("sets/wp")["cards"] == [{"id": "wp-1"}]
    assert client.get("sets") == []
    assert calls == ["https://api.tcgdex.net/v2/en/sets/wp", "https://api.tcgdex.net/v2/en/sets",
                     "https://api.tcgdex.net/v2/en/sets/wp"]


def test_failed_refresh_makes_one_attempt_preserves_cache_and_does_not_sleep(tmp_path):
    pauses, calls = [], []
    client = CachedClient(tmp_path, transport=lambda _: b'{"id":"wp"}', sleep=pauses.append)
    client.get("sets/wp")
    pauses.clear()

    def fail(request):
        calls.append(request)
        raise HTTPError(request.full_url, 503, "busy", {}, None)

    client.transport = fail
    with pytest.raises(DownloadError):
        client.get("sets/wp", refresh=True)
    assert len(calls) == 1
    assert pauses == []
    assert client.get("sets/wp") == {"id": "wp"}


def test_incomplete_set_download_requires_explicit_manifest_decision(tmp_path):
    data = catalog()
    add_cards(data)
    data["sets/old"]["cardCount"]["total"] = 2
    client = FakeClient(data)
    result = discover(client, scope={})
    client.paths.clear()
    with pytest.raises(DownloadError, match="old"):
        download_dry_run(client, result, ["old", "new"], tmp_path, scope={})
    assert client.paths == []
    manifest = included_test_scope()
    result = discover(client, scope=manifest)
    assert result["incomplete_sets"][0]["listed_count"] == 1
    assert result["sets"][0]["card_count"] == 1
    assert download_dry_run(client, result, ["old", "new"], tmp_path, scope=manifest)["card_count"] == 2


@pytest.mark.parametrize("problem", ["empty_set_list", "set_list_failure", "bad_card_id", "missing_cards", "missing_count", "bad_name"])
def test_non_count_discovery_problems_still_stop(problem):
    data = catalog()
    if problem == "empty_set_list":
        data["sets"] = []
    elif problem == "set_list_failure":
        data["sets"] = {"error": "unavailable"}
    elif problem == "bad_card_id":
        data["sets/old"]["cards"][0]["id"] = None
    elif problem == "missing_cards":
        del data["sets/old"]["cards"]
    elif problem == "missing_count":
        del data["sets/old"]["cardCount"]
    else:
        data["sets/old"]["name"] = ""
    with pytest.raises(DownloadError):
        discover(FakeClient(data))


@pytest.mark.parametrize("source_id,encoded", [
    ("exu-!", "exu-%21"), ("exu-%3F", "exu-%253F"),
    ("exu-%253F", "exu-%25253F"),
])
def test_provider_ids_are_preserved_and_encoded_once(tmp_path, source_id, encoded):
    calls = []
    raw = json.dumps({"id": source_id}).encode()
    client = CachedClient(tmp_path, transport=lambda request: calls.append(request.full_url) or raw, sleep=lambda _: None)
    assert client.get("cards/" + source_id)["id"] == source_id
    assert client.get("cards/" + source_id)["id"] == source_id
    assert calls == ["https://api.tcgdex.net/v2/en/cards/" + encoded]
    data = catalog()
    data["sets/old"]["cards"][0]["id"] = source_id
    assert discover(FakeClient(data))["comparisons"][0]["card_count"] == 3


def test_percent_literal_ids_have_distinct_cache_keys(tmp_path):
    calls = []
    client = CachedClient(tmp_path, transport=lambda request: calls.append(request.full_url) or b'{}', sleep=lambda _: None)
    client.get("cards/exu-%3F")
    client.get("cards/exu-%253F")
    client.get("cards/exu-%3F")
    client.get("cards/exu-%253F")
    assert calls == ["https://api.tcgdex.net/v2/en/cards/exu-%253F",
                     "https://api.tcgdex.net/v2/en/cards/exu-%25253F"]
    assert client.cache_hits == 2


@pytest.mark.parametrize("bad_id", [
    "", ".", "..", "../sets", "a/b", "a\\b", "a?x=1", "a#fragment",
    "a b", " a", "a\t", "a\nHeader:value", "a\r", "a\x00", "a\x7f",
    "a\u0085", "a\u200b",
])
def test_unsafe_ids_rejected_in_discovery_and_client_without_network(tmp_path, bad_id):
    calls = []
    client = CachedClient(tmp_path, transport=lambda request: calls.append(request) or b'{}', sleep=lambda _: None)
    with pytest.raises(DownloadError):
        client.get("cards/" + bad_id)
    data = catalog()
    data["sets/old"]["cards"][0]["id"] = bad_id
    with pytest.raises(DownloadError):
        discover(FakeClient(data))
    assert calls == []


def test_discovery_reports_all_unusual_local_ids_including_excluded_sets():
    data = catalog()
    values = ["%3F", "!", "A.1", "A_2", "a b", "007", "A-1"]
    data["sets/old"]["cards"] = [
        {"id": f"old-{i}", "name": "Example", "localId": value}
        for i, value in enumerate(values)
    ]
    data["sets/old"]["cardCount"]["total"] = len(values)
    scope = {"old": {"id": "old", "status": "excluded", "reason": "Test review",
                     "review_date": "2026-12-03"}}
    result = discover(FakeClient(data), scope=scope)
    assert result["unusual_local_ids"] == [
        {"set_id": "old", "card_id": f"old-{i}", "value": value}
        for i, value in enumerate(values[:5])
    ]


def test_dry_run_reports_original_unusual_local_ids_without_decoding(tmp_path):
    data = catalog()
    add_cards(data)
    data["cards/old-1"]["localId"] = "%3F"
    data["cards/new-1"]["localId"] = "!"
    client = FakeClient(data)
    result = download_dry_run(client, discover(client), ["old", "new"], tmp_path)
    assert result["unusual_local_ids"] == [
        {"set_id": "old", "card_id": "old-1", "value": "%3F"},
        {"set_id": "new", "card_id": "new-1", "value": "!"},
    ]
    assert json.loads((tmp_path / "dry-run/cards.json").read_text(encoding="utf-8"))["cards"][0]["number"] == "?"
