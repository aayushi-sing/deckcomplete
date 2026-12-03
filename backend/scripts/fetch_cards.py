"""Discover English metadata, then download two approved small physical sets.

No full-download command at this checkpoint. API references:
https://tcgdex.dev/rest/set and https://tcgdex.dev/tcg-pocket
"""
import argparse
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.card_data import normalize_tcgdex_card
from app.core.models import CardSnapshot

BASE_URL = "https://api.tcgdex.net/v2/en/"
CACHE = BACKEND / ".cache" / "tcgdex"
USER_AGENT = "DeckComplete/0.1 (English physical-TCG import; sequential cached requests)"
# Conservative printed expansion eras for download comparisons. Unfamiliar
# series need manifest inclusion. Manifest exclusions override series defaults.
# IDs/names checked against tcgdex/cards-database data/<series name>.ts;
# base is also documented at https://tcgdex.dev/rest/series.
PHYSICAL_SERIES = {
    "base", "gym", "neo", "ecard", "ex", "dp", "pl", "hgss", "col",
    "bw", "xy", "sm", "swsh", "sv", "me", "pop",
}
WARNING = "Download comparison only; no claim about Standard coverage or card legality."


class DownloadError(ValueError):
    pass


def validate_id(value, label: str) -> str:
    if (not isinstance(value, str) or not value or value in {".", ".."}
            or any(char in "/\\?#" or char.isspace()
                   or unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value)):
        raise DownloadError(f"Malformed {label} identity: {value!r}")
    return value


def api_url(path: str) -> str:
    if not isinstance(path, str):
        raise DownloadError(f"Unsupported API path: {path!r}")
    parts = path.split("/")
    if len(parts) not in {1, 2} or parts[0] not in {"sets", "series", "cards"}:
        raise DownloadError(f"Unsupported API path: {path!r}")
    if len(parts) == 1:
        return BASE_URL + parts[0]
    # IDs are opaque source strings, not already-encoded URL paths. In
    # particular, source id exu-%3F becomes exu-%253F with this one encoding.
    return BASE_URL + parts[0] + "/" + quote(validate_id(parts[1], "API path"), safe="")


def load_scope_manifest(path: Path = BACKEND / "scripts" / "set_scope.json") -> dict:
    try:
        entries = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise DownloadError(f"Cannot read scope manifest: {path}: {error}") from error
    unique_ids(entries, "scope manifest")
    result = {}
    for entry in entries:
        if entry.get("status") not in {"included", "excluded"}:
            raise DownloadError(f"Invalid manifest status for {entry['id']}")
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            raise DownloadError(f"Missing manifest reason for {entry['id']}")
        reviewed = entry.get("review_date")
        try:
            if not isinstance(reviewed, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", reviewed):
                raise ValueError()
            date.fromisoformat(reviewed)
        except ValueError as error:
            raise DownloadError(f"Invalid manifest review_date for {entry['id']}") from error
        result[entry["id"]] = entry
    return result


def is_included(row: dict, scope: dict) -> bool:
    review = scope.get(row["id"])
    if review is not None:
        return review["status"] == "included"
    return "declared_count" not in row and row.get("serie_id") in PHYSICAL_SERIES


def atomic_write(destination: Path, content: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def write_json(destination: Path, value: object) -> None:
    atomic_write(destination, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_bytes(request: Request) -> bytes:
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        return response.read()


def retry_delay(headers, attempt: int) -> float:
    value = headers.get("Retry-After") if headers else None
    if value:
        try:
            return max(1.0, float(value))
        except ValueError:
            try:
                return max(1.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return float(2 ** (attempt + 1))


class CachedClient:
    def __init__(self, directory: Path, *, transport=request_bytes, sleep=time.sleep):
        self.directory, self.transport, self.sleep = directory, transport, sleep
        self.requests = 0
        self.cache_hits = 0

    def pause(self, seconds):
        while seconds > 0:
            interval = min(seconds, 30.0)
            self.sleep(interval)
            seconds -= interval

    def get(self, path: str, *, refresh: bool = False):
        url = api_url(path)
        digest = hashlib.sha256(url.encode()).hexdigest()
        raw_path = self.directory / "raw" / f"{digest}.json"
        if raw_path.exists() and not refresh:
            try:
                result = json.loads(raw_path.read_bytes())
            except (ValueError, UnicodeError) as error:
                raise DownloadError(f"Invalid cache: {raw_path}; inspect before resuming") from error
            self.cache_hits += 1
            return result
        attempts = 1 if refresh else 3
        for attempt in range(attempts):
            delay = None
            try:
                self.requests += 1
                raw = self.transport(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}))
                try:
                    result = json.loads(raw)
                except (ValueError, UnicodeError) as error:
                    raise DownloadError(f"Invalid JSON from {url}") from error
                atomic_write(raw_path, raw)
                write_json(self.directory / "raw" / f"{digest}.meta.json", {
                    "url": url, "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                })
                delay = 1.0
                return result
            except HTTPError as error:
                if error.code != 429 and not 500 <= error.code <= 599:
                    raise DownloadError(f"HTTP {error.code} from {url}; stopped") from error
                if attempt == attempts - 1:
                    raise DownloadError(f"HTTP {error.code} after {attempts} attempts: {url}; stopped") from error
                delay = retry_delay(error.headers, attempt)
            except (URLError, TimeoutError, ConnectionError) as error:
                if attempt == attempts - 1:
                    raise DownloadError(f"Network failure after {attempts} attempts: {url}: {error}") from error
                delay = float(2 ** (attempt + 1))
            finally:
                if delay is not None:
                    self.pause(delay)
        raise DownloadError("Retry budget exhausted")


def unique_ids(items, label: str) -> set[str]:
    if not isinstance(items, list):
        raise DownloadError(f"Missing {label} list")
    result = set()
    for item in items:
        value = validate_id(item.get("id") if isinstance(item, dict) else None, label)
        if value in result:
            raise DownloadError(f"Duplicate {label} identity: {value}")
        result.add(value)
    return result


def validate_set(value, expected_id: str, seen_cards: set[str]) -> dict:
    if not isinstance(value, dict) or value.get("id") != expected_id:
        raise DownloadError(f"Set identity mismatch: {expected_id}")
    if not isinstance(value.get("name"), str) or not value["name"].strip():
        raise DownloadError(f"Missing set name: {expected_id}")
    released = value.get("releaseDate")
    try:
        if not isinstance(released, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", released):
            raise ValueError()
        date.fromisoformat(released)
    except ValueError as error:
        raise DownloadError(f"Missing or invalid release date: {expected_id}") from error
    serie = value.get("serie")
    serie_id = serie.get("id") if isinstance(serie, dict) else None
    if not isinstance(serie_id, str) or not serie_id.strip():
        raise DownloadError(f"Missing series identity: {expected_id}")
    ids = unique_ids(value.get("cards"), f"cards in {expected_id}")
    counts = value.get("cardCount")
    count = counts.get("total") if isinstance(counts, dict) else None
    if type(count) is not int or count < 0:
        raise DownloadError(f"Missing or malformed declared card count: {expected_id}: {count!r}")
    if seen_cards & ids:
        raise DownloadError(f"Duplicate card identities across sets: {sorted(seen_cards & ids)}")
    seen_cards.update(ids)
    row = {"id": expected_id, "name": value["name"], "release_date": released,
           "card_count": len(ids), "serie_id": serie_id}
    if len(ids) != count:
        row.update(declared_count=count, listed_count=len(ids))
    return row


def unusual_local_ids(set_id: str, cards: list[dict]) -> list[dict]:
    result = []
    for card in cards:
        value = card.get("localId")
        if isinstance(value, str) and ("%" in value or any(
                not (char.isalpha() or char.isdigit() or char == "-") for char in value)):
            result.append({"set_id": set_id, "card_id": card["id"], "value": value})
    return result


def discover(client, *, scope=None) -> dict:
    scope = load_scope_manifest() if scope is None else scope
    briefs = client.get("sets")
    ids = unique_ids(briefs, "sets")
    pocket = client.get("series/tcgp")
    if not isinstance(pocket, dict) or pocket.get("id") != "tcgp":
        raise DownloadError("Missing Pocket series identity")
    pocket_ids = unique_ids(pocket.get("sets"), "Pocket sets")
    if not pocket_ids or not pocket_ids <= ids:
        raise DownloadError("Incomplete Pocket discovery; set list and series disagree")
    sets, seen, needs_review, excluded, incomplete = [], set(), [], [], []
    metadata_count = 0
    unusual = []
    for brief in briefs:
        set_id = brief["id"]
        if set_id not in pocket_ids:
            detail = client.get(f"sets/{set_id}")
            row = validate_set(detail, set_id, seen)
            unusual.extend(unusual_local_ids(set_id, detail["cards"]))
            metadata_count += 1
            if "declared_count" in row:
                incomplete.append(row)
            review = scope.get(set_id)
            if review and review["status"] == "excluded":
                excluded.append({**row, "review": review})
            elif is_included(row, scope):
                sets.append(row)
            elif "declared_count" in row and row["serie_id"] in PHYSICAL_SERIES:
                pass  # Reported as incomplete; excluded until a manifest decision.
            else:
                needs_review.append({
                    **row, "metadata_url": api_url(f"sets/{set_id}"),
                    "documentation_url": None,
                    "documentation_note": "Physical scope documentation not verified; API metadata alone is insufficient.",
                })
    discovery_requests = 2 + metadata_count
    comparisons = []
    for cutoff in [None, "2023-01-01", "2024-01-01"]:
        selected = [s for s in sets if cutoff is None or s["release_date"] >= cutoff]
        count = sum(s["card_count"] for s in selected)
        requests = discovery_requests + count
        comparisons.append({
            "released_from": cutoff, "set_count": len(selected), "card_count": count,
            "cold_requests": requests, "remaining_card_requests": count,
            "estimated_seconds": [round(requests * 1.2, 1), round(requests * 1.5, 1)],
            "remaining_estimated_seconds": [round(count * 1.2, 1), round(count * 1.5, 1)],
        })
    return {
        "warning": WARNING, "generated_at": datetime.now(timezone.utc).isoformat(),
        "language": "en", "sets": sets, "excluded_pocket_sets": sorted(pocket_ids),
        "needs_review": needs_review, "excluded_sets": excluded, "incomplete_sets": incomplete,
        "unusual_local_ids": unusual,
        "scope_status": "download comparison excludes unreviewed and undecided incomplete sets",
        "explicitly_included_sets": [s["id"] for s in sets if scope.get(s["id"], {}).get("status") == "included"],
        "discovery_requests": discovery_requests, "comparisons": comparisons,
        "estimate_basis": "1 second pacing plus assumed 0.2–0.5 second latency; no retries; cache reduces requests.",
        "older_promo_sets": [s for s in {s["id"]: s for s in sets + needs_review + excluded + incomplete}.values() if s["release_date"] < "2024-01-01"
                             and ("promo" in s["name"].casefold() or s["serie_id"] == "pop")],
    }


def field_summary(cards: list[dict]) -> dict:
    result = {}
    for field in ["stage", "category", "energyType", "trainerType", "regulationMark"]:
        summary = {"missing": 0, "null": 0, "malformed": 0, "values": {}}
        for card in cards:
            if field not in card:
                summary["missing"] += 1
            elif card[field] is None:
                summary["null"] += 1
            elif not isinstance(card[field], str) or not card[field].strip():
                summary["malformed"] += 1
            else:
                entry = summary["values"].setdefault(card[field], {"count": 0, "example_ids": []})
                entry["count"] += 1
                if len(entry["example_ids"]) < 3:
                    entry["example_ids"].append(card["id"])
        result[field] = summary
    return result


def download_dry_run(client, discovery: dict, set_ids: list[str], directory: Path, *, scope=None) -> dict:
    scope = load_scope_manifest() if scope is None else scope
    if len(set_ids) != 2 or len(set(set_ids)) != 2:
        raise DownloadError("Select exactly two different complete sets")
    by_id = {s["id"]: s for s in discovery["sets"] + discovery.get("needs_review", []) + discovery.get("incomplete_sets", [])}
    refused = [set_id for set_id in set_ids
               if not is_included(by_id.get(set_id, {"id": set_id}), scope)]
    if refused:
        raise DownloadError("Sets outside verified physical series need explicit inclusion; unexplained or excluded: " + ", ".join(refused))
    by_id = {s["id"]: s for s in discovery["sets"]}
    if any(set_id not in by_id for set_id in set_ids):
        raise DownloadError("Selected set is not in completed physical-set discovery")
    selected = [by_id[set_id] for set_id in set_ids]
    if sum(s["card_count"] for s in selected) > 100:
        raise DownloadError("Dry run exceeds 100 cards")
    if not (any(s["release_date"] < "2023-01-01" for s in selected)
            and any(s["release_date"] >= "2024-01-01" for s in selected)):
        raise DownloadError("Choose one older set (before 2023) and one recent set (2024 onward)")
    seen, normalized_ids = set(), set()
    raw_cards, records, issues, marks = [], [], [], {}
    unusual = []
    for selected_set in selected:
        set_id = selected_set["id"]
        detail = client.get(f"sets/{set_id}")
        if validate_set(detail, set_id, seen) != selected_set:
            raise DownloadError(f"Discovery changed for {set_id}; discover again")
        set_marks = set()
        for brief in detail["cards"]:
            raw = client.get(f"cards/{brief['id']}")
            if not isinstance(raw, dict) or raw.get("id") != brief["id"]:
                raise DownloadError(f"Card identity mismatch: {brief['id']}")
            try:
                converted = normalize_tcgdex_card(raw, detail)
            except ValueError as error:
                raise DownloadError(f"Malformed identity in {brief['id']}: {error}") from error
            if converted.card.id in normalized_ids:
                raise DownloadError(f"Duplicate normalized card: {converted.card.id}")
            normalized_ids.add(converted.card.id)
            unusual.extend(unusual_local_ids(set_id, [raw]))
            raw_cards.append(raw)
            records.append(converted.card)
            issues.extend(issue.model_dump() for issue in converted.issues)
            if converted.card.regulation_mark is not None:
                set_marks.add(converted.card.regulation_mark)
        marks[set_id] = sorted(set_marks)
    snapshot = CardSnapshot(source="tcgdex", downloaded_at=datetime.now(timezone.utc), cards=records)
    content = (snapshot.model_dump_json(indent=2) + "\n").encode("utf-8")
    report = {"warning": WARNING, "sets": selected, "card_count": len(records),
              "regulation_marks_by_set": marks, "fields": field_summary(raw_cards),
              "unusual_local_ids": unusual,
              "issues": issues, "snapshot_bytes": len(content),
              "network_requests_this_run": getattr(client, "requests", None),
              "cache_hits_this_run": getattr(client, "cache_hits", None)}
    atomic_write(directory / "dry-run" / "cards.json", content)
    write_json(directory / "dry-run" / "report.json", report)
    return report


def check_cache_ignored() -> None:
    result = subprocess.run(
        ["git", "-c", f"safe.directory={BACKEND.parent.as_posix()}", "check-ignore", "-v", "backend/.cache"],
        cwd=BACKEND.parent, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise DownloadError("backend/.cache must be git-ignored before any cache writes")
    print(result.stdout.strip(), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--refresh-path", metavar="PATH", help="Refetch one metadata path once, replacing its cache only on success")
    parser.add_argument("--sets", nargs=2, metavar=("OLDER", "RECENT"))
    args = parser.parse_args()
    if (args.discover and args.sets) or (args.dry_run and not args.sets):
        parser.error("--sets OLDER RECENT is required only with --dry-run")
    if args.refresh_path:
        try:
            api_url(args.refresh_path)
            if args.sets or args.refresh_path.split("/")[0] not in {"sets", "series"}:
                raise DownloadError("--refresh-path accepts one set/series metadata path and no --sets")
        except DownloadError as error:
            parser.error(str(error))
    try:
        check_cache_ignored()
        print(f"Host: api.tcgdex.net; User-Agent: {USER_AGENT}", flush=True)
        client = CachedClient(CACHE)
        if args.refresh_path:
            report = {"refreshed_url": api_url(args.refresh_path),
                      "response": client.get(args.refresh_path, refresh=True),
                      "network_requests_this_run": client.requests}
        elif args.discover:
            report = discover(client)
            report["network_requests_this_run"] = client.requests
            report["cache_hits_this_run"] = client.cache_hits
            write_json(CACHE / "discovery.json", report)
        else:
            discovery = json.loads((CACHE / "discovery.json").read_bytes())
            report = download_dry_run(client, discovery, args.sets, CACHE)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0
    except (DownloadError, OSError, ValueError) as error:
        print(f"STOPPED: {error}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
