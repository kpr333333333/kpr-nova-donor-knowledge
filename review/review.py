from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


UTC = timezone.utc


class ReviewError(RuntimeError):
    """Base review failure."""


class CandidateCardError(ReviewError):
    """Raised when a candidate card is invalid."""


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip()).strip("-").lower()
    return slug or "item"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def yaml_scalar(value: Any) -> str:
    if value is None:
        return '""'
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


@dataclass(frozen=True)
class ReviewConfig:
    repo_root: Path
    candidates_root: Path
    review_root: Path
    pending_root: Path
    approved_root: Path
    rejected_root: Path
    state_path: Path
    manifest_path: Path
    status_incoming: str = "pending"
    status_approved: str = "accepted"
    status_rejected: str = "declined"


@dataclass(frozen=True)
class CandidateCard:
    id: str
    source: str
    source_url: str
    commit: str
    category: str
    pattern: str
    description: str
    why_useful_for_nova: str
    risks: str
    related_areas: str
    status: str
    raw_text: str


def resolve_repo_path(repo_root: Path, value: str) -> Path:
    candidate = Path(value)
    return candidate if candidate.is_absolute() else (repo_root / candidate)


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "updated_at": None,
            "queue": {"pending": [], "approved": [], "rejected": []},
            "records": {},
            "errors": {},
        }
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ReviewError("state.json must contain a JSON object")
    data.setdefault("schema_version", 1)
    data.setdefault("updated_at", None)
    data.setdefault("queue", {"pending": [], "approved": [], "rejected": []})
    data.setdefault("records", {})
    data.setdefault("errors", {})
    if not isinstance(data["queue"], dict) or not isinstance(data["records"], dict) or not isinstance(data["errors"], dict):
        raise ReviewError("state.json sections must be JSON objects")
    for bucket in ("pending", "approved", "rejected"):
        data["queue"].setdefault(bucket, [])
        if not isinstance(data["queue"][bucket], list):
            raise ReviewError(f"state.json queue.{bucket} must be a list")
    return data


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent), suffix=".tmp") as tmp:
        json.dump(payload, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
        temp_name = tmp.name
    Path(temp_name).replace(path)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent), suffix=".tmp") as tmp:
        tmp.write(text)
        temp_name = tmp.name
    Path(temp_name).replace(path)


def load_simple_yaml_lines(text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_list: list[dict[str, Any]] | None = None
    current_item: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "knowledge:":
            data["knowledge"] = []
            current_list = data["knowledge"]
            current_item = None
            continue
        if current_list is None:
            raise ReviewError("manifest.yaml must begin with knowledge:")
        if stripped.startswith("- "):
            if current_item:
                current_list.append(current_item)
            current_item = {}
            stripped = stripped[2:].strip()
            if stripped:
                if ":" not in stripped:
                    raise ReviewError(f"Invalid manifest line: {raw_line}")
                key, value = stripped.split(":", 1)
                current_item[key.strip()] = value.strip().strip('"')
            continue
        if current_item is None:
            raise ReviewError(f"Invalid manifest structure: {raw_line}")
        if ":" not in stripped:
            raise ReviewError(f"Invalid manifest line: {raw_line}")
        key, value = stripped.split(":", 1)
        current_item[key.strip()] = value.strip().strip('"')
    if current_list is not None and current_item:
        current_list.append(current_item)
    return data


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"knowledge": []}
    return load_simple_yaml_lines(path.read_text(encoding="utf-8", errors="replace"))


def render_manifest(records: dict[str, dict[str, Any]]) -> str:
    items = sorted(
        records.values(),
        key=lambda item: (str(item.get("created_date", "")), str(item.get("id", ""))),
    )
    lines = ["knowledge:"]
    if not items:
        lines.append("  []")
        return "\n".join(lines) + "\n"
    for item in items:
        lines.append("  - id: " + yaml_scalar(item.get("id", "")))
        lines.append("    source: " + yaml_scalar(item.get("source", "")))
        lines.append("    source_url: " + yaml_scalar(item.get("source_url", "")))
        lines.append("    category: " + yaml_scalar(item.get("category", "")))
        lines.append("    created_date: " + yaml_scalar(item.get("created_date", "")))
        lines.append("    commit: " + yaml_scalar(item.get("commit", "")))
        lines.append("    status: " + yaml_scalar(item.get("status", "")))
        lines.append("    reviewer: " + yaml_scalar(item.get("reviewer", "")))
        lines.append("    decision_date: " + yaml_scalar(item.get("decision_date", "")))
        lines.append("    candidate_path: " + yaml_scalar(item.get("candidate_path", "")))
        lines.append("    review_path: " + yaml_scalar(item.get("review_path", "")))
    return "\n".join(lines) + "\n"


def load_config(repo_root: Path, review_root: Path | None = None, candidates_root: Path | None = None) -> ReviewConfig:
    repo_root = repo_root.resolve()
    review_root = review_root.resolve() if review_root is not None else (repo_root / "review")
    candidates_root = candidates_root.resolve() if candidates_root is not None else (repo_root / "candidates")
    pending_root = review_root / "pending"
    approved_root = review_root / "approved"
    rejected_root = review_root / "rejected"
    return ReviewConfig(
        repo_root=repo_root,
        candidates_root=candidates_root,
        review_root=review_root,
        pending_root=pending_root,
        approved_root=approved_root,
        rejected_root=rejected_root,
        state_path=review_root / "state.json",
        manifest_path=review_root / "manifest.yaml",
    )


def ensure_directories(config: ReviewConfig) -> None:
    for path in (config.review_root, config.pending_root, config.approved_root, config.rejected_root):
        path.mkdir(parents=True, exist_ok=True)


def parse_candidate_card(path: Path) -> CandidateCard:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    values: dict[str, str] = {}
    i = 0
    while i < len(lines):
        raw = lines[i].strip()
        if not raw:
            i += 1
            continue
        if raw.upper() == "STATUS:":
            if i + 1 < len(lines):
                values["STATUS"] = lines[i + 1].strip()
                i += 2
                continue
            values["STATUS"] = ""
            i += 1
            continue
        if ":" not in raw:
            i += 1
            continue
        key, value = raw.split(":", 1)
        values[key.strip().upper()] = value.strip()
        i += 1
    required = {"ID", "SOURCE", "SOURCE_URL", "COMMIT", "CATEGORY", "PATTERN", "DESCRIPTION", "WHY_USEFUL_FOR_NOVA", "RISKS", "RELATED_AREAS", "STATUS"}
    missing = required - values.keys()
    if missing:
        raise CandidateCardError(f"Candidate card missing required fields: {sorted(missing)}")
    return CandidateCard(
        id=values["ID"],
        source=values["SOURCE"],
        source_url=values["SOURCE_URL"],
        commit=values["COMMIT"],
        category=values["CATEGORY"],
        pattern=values["PATTERN"],
        description=values["DESCRIPTION"],
        why_useful_for_nova=values["WHY_USEFUL_FOR_NOVA"],
        risks=values["RISKS"],
        related_areas=values["RELATED_AREAS"],
        status=values["STATUS"],
        raw_text=path.read_text(encoding="utf-8", errors="replace"),
    )


def set_card_status(text: str, status: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip().upper() == "STATUS:":
            if index + 1 < len(lines):
                lines[index + 1] = status
            else:
                lines.append(status)
            return "\n".join(lines) + "\n"
    lines.extend(["STATUS:", status])
    return "\n".join(lines) + "\n"


def candidate_bucket(created_date: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", created_date):
        return created_date
    return utc_now()[:10]


def candidate_queue_path(config: ReviewConfig, card: CandidateCard, created_date: str) -> Path:
    return config.pending_root / created_date / card.id / "knowledge_card.md"


def decision_output_path(config: ReviewConfig, card: CandidateCard, created_date: str, status: str) -> Path:
    root = config.approved_root if status == "accepted" else config.rejected_root
    return root / created_date / card.id / "knowledge_card.md"


def find_record_by_id(state: dict[str, Any], candidate_id: str) -> tuple[str, dict[str, Any]] | tuple[None, None]:
    for fingerprint, record in state["records"].items():
        if str(record.get("id", "")) == candidate_id:
            return fingerprint, record
    return None, None


def write_manifest(config: ReviewConfig, state: dict[str, Any]) -> None:
    atomic_write_text(config.manifest_path, render_manifest(state["records"]))


def sync_candidate_file(
    *,
    card: CandidateCard,
    source_path: Path,
    target_path: Path,
    status: str,
) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    content = set_card_status(source_path.read_text(encoding="utf-8", errors="replace"), status)
    atomic_write_text(target_path, content)


def scan_candidates(config: ReviewConfig) -> list[Path]:
    if not config.candidates_root.exists():
        return []
    return sorted([path for path in config.candidates_root.rglob("knowledge_card.md") if path.is_file()])


def load_or_init_state(path: Path) -> dict[str, Any]:
    state = load_state(path)
    state.setdefault("queue", {"pending": [], "approved": [], "rejected": []})
    state.setdefault("records", {})
    state.setdefault("errors", {})
    return state


def queue_candidate(
    *,
    config: ReviewConfig,
    card_path: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    fingerprint = sha256_file(card_path)
    if fingerprint in state["records"] and state["records"][fingerprint].get("status") in {"pending", "accepted", "declined"}:
        record = state["records"][fingerprint]
        expected_path = Path(str(record.get("current_path", "")))
        if expected_path and expected_path.exists():
            return {
                "status": "skipped",
                "reason": "already_recorded",
                "fingerprint": fingerprint,
                "candidate_id": record.get("id", ""),
            }
    card = parse_candidate_card(card_path)
    created_date = candidate_bucket(card_path.parent.name if re.fullmatch(r"\d{4}-\d{2}-\d{2}", card_path.parent.name) else utc_now()[:10])
    queue_path = candidate_queue_path(config, card, created_date)
    sync_candidate_file(card=card, source_path=card_path, target_path=queue_path, status=config.status_incoming)
    record = {
        "id": card.id,
        "source": card.source,
        "source_url": card.source_url,
        "category": card.category,
        "created_date": created_date,
        "commit": card.commit,
        "status": config.status_incoming,
        "reviewer": "",
        "decision_date": "",
        "candidate_path": str(card_path),
        "current_path": str(queue_path),
        "pending_path": str(queue_path),
        "approved_path": str(decision_output_path(config, card, created_date, config.status_approved)),
        "rejected_path": str(decision_output_path(config, card, created_date, config.status_rejected)),
        "fingerprint": fingerprint,
        "updated_at": utc_now(),
    }
    state["records"][fingerprint] = record
    state["queue"]["pending"] = sorted(set(state["queue"].get("pending", [])) | {fingerprint})
    state["queue"]["approved"] = [item for item in state["queue"].get("approved", []) if item != fingerprint]
    state["queue"]["rejected"] = [item for item in state["queue"].get("rejected", []) if item != fingerprint]
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return {"status": "queued", "fingerprint": fingerprint, "candidate_id": card.id, "path": str(queue_path)}


def restore_from_state(
    *,
    config: ReviewConfig,
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for fingerprint, record in list(state["records"].items()):
        status = str(record.get("status", ""))
        candidate_path = Path(str(record.get("candidate_path", "")))
        current_path = Path(str(record.get("current_path", "")))
        if not candidate_path.exists() and not current_path.exists():
            state["errors"][fingerprint] = {
                "candidate_id": record.get("id", ""),
                "error": "missing_candidate_and_current_path",
                "recorded_at": utc_now(),
            }
            continue
        if status == config.status_incoming and current_path.exists():
            results.append({"status": "restored", "candidate_id": record.get("id", ""), "path": str(current_path)})
            continue
        if status in {config.status_approved, config.status_rejected} and current_path.exists():
            results.append({"status": "restored", "candidate_id": record.get("id", ""), "path": str(current_path)})
            continue
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return results


def sync_review_gate(config: ReviewConfig, state: dict[str, Any] | None = None) -> dict[str, Any]:
    ensure_directories(config)
    state = state or load_or_init_state(config.state_path)
    state.setdefault("records", {})
    state.setdefault("errors", {})
    state.setdefault("queue", {"pending": [], "approved": [], "rejected": []})
    results = restore_from_state(config=config, state=state)
    for candidate_path in scan_candidates(config):
        try:
            results.append(queue_candidate(config=config, card_path=candidate_path, state=state))
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            fingerprint = sha256_file(candidate_path)
            state["errors"][fingerprint] = {
                "artifact": str(candidate_path),
                "error": str(exc),
                "recorded_at": utc_now(),
            }
            atomic_write_json(config.state_path, state)
            write_manifest(config, state)
            results.append({"status": "error", "artifact": str(candidate_path), "error": str(exc)})
    state["updated_at"] = utc_now()
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return {
        "repo_root": str(config.repo_root),
        "candidates_root": str(config.candidates_root),
        "review_root": str(config.review_root),
        "state_path": str(config.state_path),
        "manifest_path": str(config.manifest_path),
        "results": results,
        "updated_at": state["updated_at"],
    }


def transition_candidate(
    *,
    config: ReviewConfig,
    candidate_id: str,
    decision: str,
    reviewer: str,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_directories(config)
    state = state or load_or_init_state(config.state_path)
    fingerprint, record = find_record_by_id(state, candidate_id)
    if fingerprint is None or record is None:
        raise ReviewError(f"Candidate not found: {candidate_id}")
    if decision not in {config.status_approved, config.status_rejected}:
        raise ReviewError(f"Invalid decision: {decision}")
    source_path = Path(str(record.get("current_path", ""))) if record.get("current_path") else Path(str(record.get("candidate_path", "")))
    if not source_path.exists():
        raise ReviewError(f"Candidate content missing for: {candidate_id}")
    created_date = str(record.get("created_date", "")) or utc_now()[:10]
    target_path = Path(str(record.get("approved_path" if decision == config.status_approved else "rejected_path", "")))
    sync_candidate_file(card=parse_candidate_card(source_path), source_path=source_path, target_path=target_path, status=decision)
    record["status"] = decision
    record["reviewer"] = reviewer
    record["decision_date"] = utc_now()
    record["current_path"] = str(target_path)
    record["updated_at"] = utc_now()
    state["records"][fingerprint] = record
    state["queue"]["pending"] = [item for item in state["queue"].get("pending", []) if item != fingerprint]
    bucket = "approved" if decision == config.status_approved else "rejected"
    other_bucket = "rejected" if bucket == "approved" else "approved"
    state["queue"][bucket] = sorted(set(state["queue"].get(bucket, [])) | {fingerprint})
    state["queue"][other_bucket] = [item for item in state["queue"].get(other_bucket, []) if item != fingerprint]
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return {
        "candidate_id": candidate_id,
        "fingerprint": fingerprint,
        "status": decision,
        "path": str(target_path),
        "reviewer": reviewer,
        "decision_date": record["decision_date"],
    }


def approve_candidate(
    *,
    config: ReviewConfig,
    candidate_id: str,
    reviewer: str = "human_review",
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return transition_candidate(config=config, candidate_id=candidate_id, decision=config.status_approved, reviewer=reviewer, state=state)


def reject_candidate(
    *,
    config: ReviewConfig,
    candidate_id: str,
    reviewer: str = "human_review",
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return transition_candidate(config=config, candidate_id=candidate_id, decision=config.status_rejected, reviewer=reviewer, state=state)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nova donor knowledge review gate v1")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--candidates", type=Path, default=None)
    parser.add_argument("--review-root", type=Path, default=None)
    parser.add_argument("--action", choices=("sync", "approve", "reject"), default="sync")
    parser.add_argument("--candidate-id", type=str, default="")
    parser.add_argument("--reviewer", type=str, default="human_review")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    config = load_config(args.root, review_root=args.review_root, candidates_root=args.candidates)
    if args.action == "sync":
        summary = sync_review_gate(config)
    elif args.action == "approve":
        summary = approve_candidate(config=config, candidate_id=args.candidate_id, reviewer=args.reviewer)
    else:
        summary = reject_candidate(config=config, candidate_id=args.candidate_id, reviewer=args.reviewer)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
