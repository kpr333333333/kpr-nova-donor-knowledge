from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, date, timezone
from pathlib import Path
from string import Template
from typing import Any, Iterable


UTC = timezone.utc


class ExtractorError(RuntimeError):
    """Base extractor failure."""


class ConfigError(ExtractorError):
    """Raised when extractor config is invalid."""


class IncomingArtifactError(ExtractorError):
    """Raised when an incoming Collector artifact is invalid."""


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


def load_simple_yaml(path: Path) -> dict[str, str]:
    config: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise ConfigError(f"Invalid config line: {raw_line}")
        key, value = line.split(":", 1)
        config[key.strip()] = value.strip()
    return config


@dataclass(frozen=True)
class ExtractorConfig:
    repo_root: Path
    incoming_root: Path
    candidates_root: Path
    state_path: Path
    template_path: Path
    candidate_filename: str = "knowledge_card.md"
    default_status: str = "candidate"


def resolve_repo_path(repo_root: Path, value: str) -> Path:
    candidate = Path(value)
    return candidate if candidate.is_absolute() else (repo_root / candidate)


def load_config(config_path: Path, repo_root: Path | None = None) -> ExtractorConfig:
    config_path = config_path.resolve()
    repo_root = repo_root or config_path.parent.parent
    raw = load_simple_yaml(config_path)
    incoming_root = resolve_repo_path(repo_root, raw.get("incoming_root", "incoming"))
    candidates_root = resolve_repo_path(repo_root, raw.get("candidates_root", "candidates"))
    state_path = resolve_repo_path(repo_root, raw.get("state_file", "extractor/state.json"))
    template_path = resolve_repo_path(repo_root, raw.get("template_path", "extractor/templates/knowledge_card.md"))
    return ExtractorConfig(
        repo_root=repo_root.resolve(),
        incoming_root=incoming_root.resolve(),
        candidates_root=candidates_root.resolve(),
        state_path=state_path.resolve(),
        template_path=template_path.resolve(),
        candidate_filename=raw.get("candidate_filename", "knowledge_card.md"),
        default_status=raw.get("default_status", "candidate"),
    )


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "updated_at": None,
            "processed": {},
            "in_progress": {},
            "errors": {},
        }
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ExtractorError("state.json must contain a JSON object")
    data.setdefault("schema_version", 1)
    data.setdefault("updated_at", None)
    data.setdefault("processed", {})
    data.setdefault("in_progress", {})
    data.setdefault("errors", {})
    if not isinstance(data["processed"], dict) or not isinstance(data["in_progress"], dict) or not isinstance(data["errors"], dict):
        raise ExtractorError("state.json sections must be JSON objects")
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


def slugify_source(source_name: str) -> str:
    return safe_slug(source_name)


def input_fingerprint(path: Path) -> str:
    return sha256_file(path)


def load_incoming_artifact(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise IncomingArtifactError(f"Invalid JSON in incoming artifact {path.name}") from exc
    if not isinstance(payload, dict):
        raise IncomingArtifactError(f"Incoming artifact must be a JSON object: {path.name}")
    required = {"source", "commit", "changes"}
    missing = required - payload.keys()
    if missing:
        raise IncomingArtifactError(f"Missing required fields in incoming artifact {path.name}: {sorted(missing)}")
    if not isinstance(payload["source"], dict):
        raise IncomingArtifactError(f"incoming artifact source must be an object: {path.name}")
    if not isinstance(payload["changes"], list):
        raise IncomingArtifactError(f"incoming artifact changes must be a list: {path.name}")
    return payload


def summarize_changes(changes: Iterable[dict[str, Any]], limit: int = 5) -> str:
    filenames: list[str] = []
    for entry in changes:
        if not isinstance(entry, dict):
            continue
        filename = str(entry.get("filename", "")).strip()
        status = str(entry.get("status", "")).strip()
        if not filename:
            continue
        token = f"{filename} ({status})" if status else filename
        filenames.append(token)
        if len(filenames) >= limit:
            break
    return ", ".join(filenames) if filenames else "No changed files reported."


def determine_pattern(category: str, source_name: str) -> str:
    category_text = f"{category} {source_name}".casefold()
    if "security" in category_text:
        return "security guidance and defensive control pattern"
    if "architecture" in category_text:
        return "architecture and system design pattern"
    return "agent workflow and coding practice pattern"


def determine_why_useful(category: str) -> str:
    lowered = category.casefold()
    if "security" in lowered:
        return "Useful for hardening APIs, prompts, and operational surfaces before they reach Nova."
    if "architecture" in lowered:
        return "Useful for shaping service boundaries, contracts, and maintainable code structure."
    return "Useful for designing coding agents, tool orchestration, and LLM-assisted workflows."


def determine_risks(category: str) -> str:
    lowered = category.casefold()
    if "security" in lowered:
        return "Validate against the current station architecture before promotion."
    return "Treat as external research until explicitly approved for Nova usage."


def build_candidate_id(source_name: str, commit: str, collected_date: str) -> str:
    return f"donor-{collected_date}-{slugify_source(source_name)}-{commit[:12]}"


def render_knowledge_card(template: str, payload: dict[str, str]) -> str:
    return Template(template).substitute(payload)


def candidate_output_path(config: ExtractorConfig, source_name: str, commit: str, collected_date: str) -> Path:
    return config.candidates_root / collected_date / f"{slugify_source(source_name)}-{commit[:12]}" / config.candidate_filename


def load_template(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def list_incoming_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted([path for path in root.rglob("*.json") if path.is_file()])


def load_or_init_state(path: Path) -> dict[str, Any]:
    state = load_state(path)
    state.setdefault("processed", {})
    state.setdefault("in_progress", {})
    state.setdefault("errors", {})
    return state


def process_artifact(
    artifact_path: Path,
    *,
    config: ExtractorConfig,
    template: str,
    state: dict[str, Any],
) -> dict[str, Any]:
    fingerprint = input_fingerprint(artifact_path)
    processed = state["processed"].get(fingerprint)
    if isinstance(processed, dict) and processed.get("status") == "done":
        return {
            "artifact": str(artifact_path),
            "status": "skipped",
            "reason": "already_processed",
            "fingerprint": fingerprint,
        }

    artifact = load_incoming_artifact(artifact_path)
    source = artifact["source"]
    commit = str(artifact["commit"]).strip()
    collected_at = str(artifact.get("collected_at") or artifact.get("commit_date") or utc_now()).strip()
    if "T" in collected_at:
        day_bucket = collected_at.split("T", 1)[0]
    else:
        day_bucket = collected_at[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_bucket):
        day_bucket = utc_now()[:10]

    source_name = str(source.get("name", "")).strip()
    source_url = str(source.get("url", "")).strip()
    category = str(source.get("category", "")).strip()
    if not source_name or not source_url or not category:
        raise IncomingArtifactError(f"Incoming artifact missing source metadata: {artifact_path.name}")

    changes = [entry for entry in artifact["changes"] if isinstance(entry, dict)]
    card_id = build_candidate_id(source_name, commit, day_bucket)
    output_path = candidate_output_path(config, source_name, commit, day_bucket)
    output_payload = {
        "id": card_id,
        "source_name": source_name,
        "source_url": source_url,
        "commit": commit,
        "category": category,
        "pattern": determine_pattern(category, source_name),
        "description": (
            f"{str(source.get('description', '')).strip()} "
            f"Changed files: {summarize_changes(changes)}. "
            f"Collected date: {day_bucket}."
        ).strip(),
        "why_useful_for_nova": determine_why_useful(category),
        "risks": determine_risks(category),
        "related_areas": ", ".join(
            [
                f"source:{source_name}",
                f"repo:{source.get('repo', '')}",
                f"changes:{summarize_changes(changes)}",
            ]
        ),
        "status": config.default_status,
    }

    state["in_progress"][fingerprint] = {
        "artifact": str(artifact_path),
        "source_name": source_name,
        "commit": commit,
        "collected_date": day_bucket,
        "output_path": str(output_path),
        "started_at": utc_now(),
    }
    atomic_write_json(config.state_path, state)

    output_text = render_knowledge_card(template, output_payload)
    atomic_write_text(output_path, output_text)

    processed_entry = {
        "artifact": str(artifact_path),
        "source_name": source_name,
        "source_url": source_url,
        "commit": commit,
        "collected_date": day_bucket,
        "output_path": str(output_path),
        "fingerprint": fingerprint,
        "status": "done",
        "processed_at": utc_now(),
        "changes": [entry.get("filename", "") for entry in changes if str(entry.get("filename", "")).strip()],
    }
    state["processed"][fingerprint] = processed_entry
    state["in_progress"].pop(fingerprint, None)
    state["errors"].pop(fingerprint, None)
    atomic_write_json(config.state_path, state)
    return {
        "artifact": str(artifact_path),
        "status": "created",
        "fingerprint": fingerprint,
        "output_path": str(output_path),
        "card_id": card_id,
    }


def record_error(
    artifact_path: Path,
    *,
    config: ExtractorConfig,
    state: dict[str, Any],
    error: Exception,
) -> dict[str, Any]:
    fingerprint = input_fingerprint(artifact_path)
    entry = {
        "artifact": str(artifact_path),
        "fingerprint": fingerprint,
        "error": str(error),
        "recorded_at": utc_now(),
    }
    state["errors"][fingerprint] = entry
    state["in_progress"].pop(fingerprint, None)
    atomic_write_json(config.state_path, state)
    return {
        "artifact": str(artifact_path),
        "status": "error",
        "fingerprint": fingerprint,
        "error": str(error),
    }


def run_extractor(config: ExtractorConfig) -> dict[str, Any]:
    template = load_template(config.template_path)
    config.candidates_root.mkdir(parents=True, exist_ok=True)
    config.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = load_or_init_state(config.state_path)
    artifacts = list_incoming_files(config.incoming_root)
    results: list[dict[str, Any]] = []
    for artifact_path in artifacts:
        fingerprint = input_fingerprint(artifact_path)
        if fingerprint in state["processed"] and state["processed"][fingerprint].get("status") == "done":
            results.append(
                {
                    "artifact": str(artifact_path),
                    "status": "skipped",
                    "reason": "already_processed",
                    "fingerprint": fingerprint,
                }
            )
            continue
        try:
            result = process_artifact(artifact_path, config=config, template=template, state=state)
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            result = record_error(artifact_path, config=config, state=state, error=exc)
        results.append(result)

    state["updated_at"] = utc_now()
    atomic_write_json(config.state_path, state)
    return {
        "repo_root": str(config.repo_root),
        "incoming_root": str(config.incoming_root),
        "candidates_root": str(config.candidates_root),
        "state_path": str(config.state_path),
        "processed_count": len([entry for entry in results if entry["status"] == "created"]),
        "skipped_count": len([entry for entry in results if entry["status"] == "skipped"]),
        "error_count": len([entry for entry in results if entry["status"] == "error"]),
        "results": results,
        "updated_at": state["updated_at"],
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nova donor knowledge extractor v1")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--incoming", type=Path, default=None)
    parser.add_argument("--candidates", type=Path, default=None)
    parser.add_argument("--state", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = args.root.resolve()
    config_path = args.config or (repo_root / "extractor" / "config.yaml")
    config = load_config(config_path, repo_root=repo_root)
    if args.incoming is not None:
        config = dataclasses.replace(config, incoming_root=args.incoming.resolve())
    if args.candidates is not None:
        config = dataclasses.replace(config, candidates_root=args.candidates.resolve())
    if args.state is not None:
        config = dataclasses.replace(config, state_path=args.state.resolve())
    summary = run_extractor(config)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
