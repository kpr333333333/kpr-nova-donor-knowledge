from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from dataclasses import replace
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from adapters import (
    BattleAdapter,
    BattleRuntimeConfig,
    EvaluationCriteria,
    EvaluationRequest,
    EvaluationResult,
    build_adapter,
    build_adapter_chain,
)


UTC = timezone.utc


class BattleError(RuntimeError):
    """Base battle failure."""


class BattleCardError(BattleError):
    """Raised when an approved card is invalid."""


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
class BattleConfig:
    repo_root: Path
    review_root: Path
    battle_root: Path
    config_path: Path
    queue_root: Path
    reports_root: Path
    state_path: Path
    manifest_path: Path


@dataclass(frozen=True)
class ApprovedCard:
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


def load_config(repo_root: Path, battle_root: Path | None = None, review_root: Path | None = None) -> BattleConfig:
    repo_root = repo_root.resolve()
    battle_root = battle_root.resolve() if battle_root is not None else (repo_root / "battle")
    review_root = review_root.resolve() if review_root is not None else (repo_root / "review")
    return BattleConfig(
        repo_root=repo_root,
        review_root=review_root,
        battle_root=battle_root,
        config_path=battle_root / "config.yaml",
        queue_root=battle_root / "queue",
        reports_root=battle_root / "reports",
        state_path=battle_root / "state.json",
        manifest_path=battle_root / "manifest.yaml",
    )


def ensure_directories(config: BattleConfig) -> None:
    for path in (config.battle_root, config.queue_root, config.reports_root):
        path.mkdir(parents=True, exist_ok=True)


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


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "updated_at": None,
            "queue": {"pending": [], "completed": []},
            "records": {},
            "errors": {},
        }
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise BattleError("state.json must contain a JSON object")
    data.setdefault("schema_version", 1)
    data.setdefault("updated_at", None)
    data.setdefault("queue", {"pending": [], "completed": []})
    data.setdefault("records", {})
    data.setdefault("errors", {})
    if not isinstance(data["queue"], dict) or not isinstance(data["records"], dict) or not isinstance(data["errors"], dict):
        raise BattleError("state.json sections must be JSON objects")
    for bucket in ("pending", "completed"):
        data["queue"].setdefault(bucket, [])
        if not isinstance(data["queue"][bucket], list):
            raise BattleError(f"state.json queue.{bucket} must be a list")
    return data


def load_runtime_config(path: Path) -> BattleRuntimeConfig:
    if not path.exists():
        return BattleRuntimeConfig()
    enabled_adapters: list[str] = []
    model_names: dict[str, str] = {}
    fallback_policy: dict[str, str] = {"mode": "mock", "on_error": "continue"}
    timeout_seconds = 30
    current_section: str | None = None
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith(":") and not stripped.startswith("- "):
            current_section = stripped[:-1]
            continue
        if stripped.startswith("- "):
            enabled_adapters.append(stripped[2:].strip().strip('"'))
            continue
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"')
        if key == "timeout_seconds":
            try:
                timeout_seconds = int(value)
            except ValueError:
                timeout_seconds = 30
        elif current_section == "model_names":
            model_names[key] = value
        elif current_section == "fallback_policy":
            fallback_policy[key] = value
        elif key == "enabled_adapters" and value:
            enabled_adapters.append(value)
    if not enabled_adapters:
        enabled_adapters = ["kimi", "deepseek", "qwen"]
    model_names.setdefault("kimi", "kimi-k2")
    model_names.setdefault("deepseek", "deepseek-chat")
    model_names.setdefault("qwen", "qwen-plus")
    model_names.setdefault("mock", "mock")
    fallback_policy.setdefault("mode", "mock")
    fallback_policy.setdefault("on_error", "continue")
    return BattleRuntimeConfig(
        enabled_adapters=enabled_adapters,
        model_names=model_names,
        timeout_seconds=timeout_seconds,
        fallback_policy=fallback_policy,
    )


def load_simple_yaml_lines(text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_list: list[dict[str, Any]] | None = None
    current_item: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "evaluations:":
            data["evaluations"] = []
            current_list = data["evaluations"]
            current_item = None
            continue
        if current_list is None:
            raise BattleError("manifest.yaml must begin with evaluations:")
        if stripped == "[]":
            continue
        if stripped.startswith("- "):
            if current_item:
                current_list.append(current_item)
            current_item = {}
            stripped = stripped[2:].strip()
            if stripped:
                if ":" not in stripped:
                    raise BattleError(f"Invalid manifest line: {raw_line}")
                key, value = stripped.split(":", 1)
                current_item[key.strip()] = value.strip().strip('"')
            continue
        if current_item is None:
            raise BattleError(f"Invalid manifest structure: {raw_line}")
        if ":" not in stripped:
            raise BattleError(f"Invalid manifest line: {raw_line}")
        key, value = stripped.split(":", 1)
        current_item[key.strip()] = value.strip().strip('"')
    if current_list is not None and current_item:
        current_list.append(current_item)
    return data


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"evaluations": []}
    return load_simple_yaml_lines(path.read_text(encoding="utf-8", errors="replace"))


def render_manifest(records: dict[str, dict[str, Any]]) -> str:
    items = sorted(
        records.values(),
        key=lambda item: (str(item.get("date", "")), str(item.get("knowledge_id", ""))),
    )
    lines = ["evaluations:"]
    if not items:
        lines.append("  []")
        return "\n".join(lines) + "\n"
    for item in items:
        lines.append("  - id: " + yaml_scalar(item.get("id", "")))
        lines.append("    knowledge_id: " + yaml_scalar(item.get("knowledge_id", "")))
        lines.append("    source: " + yaml_scalar(item.get("source", "")))
        lines.append("    category: " + yaml_scalar(item.get("category", "")))
        lines.append("    created_date: " + yaml_scalar(item.get("created_date", "")))
        lines.append("    status: " + yaml_scalar(item.get("status", "")))
        lines.append("    verdict: " + yaml_scalar(item.get("verdict", "")))
        lines.append("    adapter: " + yaml_scalar(item.get("adapter", "")))
        lines.append("    provider: " + yaml_scalar(item.get("provider", "")))
        lines.append("    model: " + yaml_scalar(item.get("model", "")))
        lines.append("    confidence: " + yaml_scalar(item.get("confidence", "")))
        lines.append("    timestamp: " + yaml_scalar(item.get("timestamp", "")))
        lines.append("    fallback_used: " + yaml_scalar(item.get("fallback_used", False)))
        lines.append("    fallback_reason: " + yaml_scalar(item.get("fallback_reason", "")))
        lines.append("    report_path: " + yaml_scalar(item.get("report_path", "")))
        lines.append("    queue_path: " + yaml_scalar(item.get("queue_path", "")))
        lines.append("    review_notes: " + yaml_scalar(item.get("review_notes", "")))
        lines.append("    date: " + yaml_scalar(item.get("date", "")))
    return "\n".join(lines) + "\n"


def write_manifest(config: BattleConfig, state: dict[str, Any]) -> None:
    atomic_write_text(config.manifest_path, render_manifest(state["records"]))


def parse_approved_card(path: Path) -> ApprovedCard:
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
        raise BattleCardError(f"Approved card missing required fields: {sorted(missing)}")
    return ApprovedCard(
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


def approved_card_paths(config: BattleConfig) -> list[Path]:
    approved_root = config.review_root / "approved"
    if not approved_root.exists():
        return []
    return sorted(path for path in approved_root.rglob("knowledge_card.md") if path.is_file())


def queue_report_paths(config: BattleConfig, card: ApprovedCard, created_date: str) -> tuple[Path, Path]:
    queue_path = config.queue_root / created_date / card.id / "battle_candidate.json"
    report_dir = config.reports_root / created_date / card.id
    return queue_path, report_dir


def build_evaluation_request(
    config: BattleConfig,
    runtime: BattleRuntimeConfig,
    card: ApprovedCard,
    created_date: str,
    source_path: Path,
) -> EvaluationRequest:
    return EvaluationRequest(
        knowledge_card=card,
        source_metadata={
            "id": card.id,
            "source": card.source,
            "source_url": card.source_url,
            "commit": card.commit,
            "category": card.category,
            "pattern": card.pattern,
            "created_date": created_date,
            "related_areas": card.related_areas,
            "status": card.status,
            "source_path": str(source_path),
        },
        criteria=EvaluationCriteria(),
        fallback_mode=runtime.fallback_policy.get("mode", "mock"),
        timeout_seconds=runtime.timeout_seconds,
    )


def evaluate_card_with_chain(
    *,
    card: ApprovedCard,
    request: EvaluationRequest,
    adapters: list[BattleAdapter],
    runtime: BattleRuntimeConfig,
) -> tuple[EvaluationResult, list[dict[str, Any]], str]:
    errors: list[dict[str, Any]] = []
    for adapter in adapters:
        try:
            result = adapter.evaluate(request)
            if adapter.name == "mock" and any(item.get("adapter") != "mock" for item in errors):
                result = replace(result, fallback_used=True, fallback_reason="adapter chain fallback to mock")
            return result, errors, adapter.name
        except Exception as exc:
            errors.append({"adapter": getattr(adapter, "name", "unknown"), "error": str(exc), "recorded_at": utc_now()})
            continue
    fallback_adapter = build_adapter("mock", settings=runtime)
    fallback_result = fallback_adapter.evaluate(request)
    fallback_result = replace(fallback_result, fallback_used=True, fallback_reason="all enabled adapters failed; mock fallback")
    return fallback_result, errors, "mock"


def load_or_init_state(path: Path) -> dict[str, Any]:
    state = load_state(path)
    state.setdefault("queue", {"pending": [], "completed": []})
    state.setdefault("records", {})
    state.setdefault("errors", {})
    return state


def create_queue_record(
    *,
    config: BattleConfig,
    card_path: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    fingerprint = sha256_file(card_path)
    if fingerprint in state["records"] and state["records"][fingerprint].get("status") == "evaluated":
        record = state["records"][fingerprint]
        return {
            "status": "skipped",
            "reason": "already_evaluated",
            "fingerprint": fingerprint,
            "knowledge_id": record.get("knowledge_id", ""),
        }
    card = parse_approved_card(card_path)
    created_date = card_path.parent.parent.name if re.fullmatch(r"\d{4}-\d{2}-\d{2}", card_path.parent.parent.name) else utc_now()[:10]
    queue_path, report_dir = queue_report_paths(config, card, created_date)
    queue_payload = {
        "id": fingerprint,
        "knowledge_id": card.id,
        "source": card.source,
        "source_url": card.source_url,
        "category": card.category,
        "pattern": card.pattern,
        "created_date": created_date,
        "status": "queued",
        "source_path": str(card_path),
        "queue_path": str(queue_path),
        "report_dir": str(report_dir),
        "fingerprint": fingerprint,
        "queued_at": utc_now(),
    }
    atomic_write_json(queue_path, queue_payload)
    state["records"][fingerprint] = {
        "id": fingerprint,
        "knowledge_id": card.id,
        "source": card.source,
        "source_url": card.source_url,
        "category": card.category,
        "created_date": created_date,
        "commit": card.commit,
        "pattern": card.pattern,
        "description": card.description,
        "why_useful_for_nova": card.why_useful_for_nova,
        "risks": card.risks,
        "related_areas": card.related_areas,
        "status": "queued",
        "verdict": "",
        "review_notes": "",
        "adapter": "",
        "date": "",
        "source_path": str(card_path),
        "queue_path": str(queue_path),
        "report_path": "",
        "fingerprint": fingerprint,
        "updated_at": utc_now(),
    }
    if fingerprint not in state["queue"]["pending"]:
        state["queue"]["pending"].append(fingerprint)
    state["queue"]["pending"] = sorted(dict.fromkeys(state["queue"]["pending"]))
    state["queue"]["completed"] = [item for item in state["queue"].get("completed", []) if item != fingerprint]
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return {"status": "queued", "fingerprint": fingerprint, "knowledge_id": card.id, "queue_path": str(queue_path)}


def recover_pending_queue(config: BattleConfig, state: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for fingerprint in list(state["queue"].get("pending", [])):
        record = state["records"].get(fingerprint)
        if not record:
            continue
        queue_path = Path(str(record.get("queue_path", "")))
        source_path = Path(str(record.get("source_path", "")))
        if queue_path.exists():
            results.append({"status": "restored", "fingerprint": fingerprint, "knowledge_id": record.get("knowledge_id", "")})
            continue
        if not source_path.exists():
            state["errors"][fingerprint] = {
                "knowledge_id": record.get("knowledge_id", ""),
                "error": "missing_source_path",
                "recorded_at": utc_now(),
            }
            results.append({"status": "error", "fingerprint": fingerprint, "knowledge_id": record.get("knowledge_id", ""), "error": "missing_source_path"})
            continue
        card = parse_approved_card(source_path)
        atomic_write_json(
            queue_path,
            {
                "id": fingerprint,
                "knowledge_id": card.id,
                "source": card.source,
                "source_url": card.source_url,
                "category": card.category,
                "pattern": card.pattern,
                "created_date": record.get("created_date", ""),
                "status": "queued",
                "source_path": str(source_path),
                "queue_path": str(queue_path),
                "report_dir": str(config.reports_root / str(record.get("created_date", utc_now()[:10])) / card.id),
                "fingerprint": fingerprint,
                "queued_at": utc_now(),
            },
        )
        results.append({"status": "restored", "fingerprint": fingerprint, "knowledge_id": record.get("knowledge_id", ""), "queue_path": str(queue_path)})
    return results


def render_report(card: ApprovedCard, record: dict[str, Any]) -> str:
    lines = [
        "# Nova Donor Knowledge Battle Report",
        "",
        f"knowledge_id: {card.id}",
        f"source: {card.source}",
        f"source_url: {card.source_url}",
        f"category: {card.category}",
        f"pattern: {card.pattern}",
        f"commit: {card.commit}",
        f"adapter: {record.get('adapter', '')}",
        f"provider: {record.get('provider', '')}",
        f"model: {record.get('model', '')}",
        f"confidence: {record.get('confidence', '')}",
        f"timestamp: {record.get('timestamp', '')}",
        f"fallback_used: {record.get('fallback_used', False)}",
        f"fallback_reason: {record.get('fallback_reason', '')}",
        f"date: {record.get('date', '')}",
        "",
        "checks:",
        f"- usefulness: {record.get('checks', {}).get('usefulness', '')}",
        f"- correctness: {record.get('checks', {}).get('correctness', '')}",
        f"- duplication: {record.get('checks', {}).get('duplication', '')}",
        f"- risk: {record.get('checks', {}).get('risk', '')}",
        f"- relevance_to_nova: {record.get('checks', {}).get('relevance_to_nova', '')}",
        "",
        f"verdict: {record.get('verdict', '')}",
        "",
        "review_notes:",
        record.get("review_notes", ""),
        "",
        "adapter_errors:",
        json.dumps(record.get("adapter_errors", []), ensure_ascii=False, indent=2),
        "",
    ]
    return "\n".join(lines)


def evaluate_pending_queue(
    *,
    config: BattleConfig,
    state: dict[str, Any],
    adapters: list[BattleAdapter],
    runtime: BattleRuntimeConfig,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for fingerprint in list(state["queue"].get("pending", [])):
        record = state["records"].get(fingerprint)
        if not record:
            continue
        source_path = Path(str(record.get("source_path", "")))
        if not source_path.exists():
            state["errors"][fingerprint] = {
                "knowledge_id": record.get("knowledge_id", ""),
                "error": "missing_source_path",
                "recorded_at": utc_now(),
            }
            results.append({"status": "error", "fingerprint": fingerprint, "knowledge_id": record.get("knowledge_id", ""), "error": "missing_source_path"})
            continue
        try:
            card = parse_approved_card(source_path)
            request = build_evaluation_request(
                config=config,
                runtime=runtime,
                card=card,
                created_date=str(record.get("created_date", "")),
                source_path=source_path,
            )
            evaluation, adapter_errors, selected_adapter = evaluate_card_with_chain(
                card=card,
                request=request,
                adapters=adapters,
                runtime=runtime,
            )
            record.update(
                {
                    "status": "evaluated",
                    "verdict": evaluation.verdict,
                    "reason": evaluation.reason,
                    "checks": evaluation.checks,
                    "review_notes": evaluation.reason,
                    "adapter": evaluation.adapter or selected_adapter,
                    "provider": evaluation.provider,
                    "model": evaluation.model,
                    "confidence": evaluation.confidence,
                    "timestamp": evaluation.timestamp,
                    "fallback_used": evaluation.fallback_used,
                    "fallback_reason": evaluation.fallback_reason,
                    "adapter_errors": adapter_errors,
                    "date": utc_now(),
                    "updated_at": utc_now(),
                }
            )
            report_dir = config.reports_root / str(record.get("created_date", utc_now()[:10])) / card.id
            report_md = report_dir / "battle_report.md"
            report_json = report_dir / "battle_report.json"
            record["report_path"] = str(report_md)
            queue_path = Path(str(record.get("queue_path", "")))
            if queue_path.exists():
                try:
                    queue_payload = json.loads(queue_path.read_text(encoding="utf-8", errors="replace"))
                except json.JSONDecodeError:
                    queue_payload = {}
                queue_payload.update(
                    {
                        "status": "evaluated",
                        "verdict": record["verdict"],
                        "model": record["model"],
                        "report_path": str(report_md),
                        "evaluated_at": record["date"],
                    }
                )
                atomic_write_json(queue_path, queue_payload)
            report_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_text(report_md, render_report(card, record))
            atomic_write_json(
                report_json,
                {
                    "task": "battle",
                    "fingerprint": fingerprint,
                    "knowledge_id": card.id,
                    "source": card.source,
                    "source_url": card.source_url,
                    "category": card.category,
                    "pattern": card.pattern,
                    "created_date": record.get("created_date", ""),
                    "checks": record["checks"],
                    "verdict": record["verdict"],
                    "review_notes": record["review_notes"],
                    "adapter": record["adapter"],
                    "provider": record["provider"],
                    "model": record["model"],
                    "confidence": record["confidence"],
                    "timestamp": record["timestamp"],
                    "fallback_used": record["fallback_used"],
                    "fallback_reason": record["fallback_reason"],
                    "adapter_errors": record.get("adapter_errors", []),
                    "date": record["date"],
                    "report_md": str(report_md),
                },
            )
            state["records"][fingerprint] = record
            state["queue"]["pending"] = [item for item in state["queue"].get("pending", []) if item != fingerprint]
            if fingerprint not in state["queue"]["completed"]:
                state["queue"]["completed"].append(fingerprint)
            state["queue"]["completed"] = sorted(dict.fromkeys(state["queue"]["completed"]))
            results.append({"status": "evaluated", "fingerprint": fingerprint, "knowledge_id": card.id, "verdict": record["verdict"], "report_path": str(report_md)})
        except Exception as exc:
            state["errors"][fingerprint] = {
                "knowledge_id": record.get("knowledge_id", ""),
                "error": str(exc),
                "recorded_at": utc_now(),
            }
            results.append({"status": "error", "fingerprint": fingerprint, "knowledge_id": record.get("knowledge_id", ""), "error": str(exc)})
    return results


def sync_battle_gate(config: BattleConfig, state: dict[str, Any] | None = None, adapter: BattleAdapter | None = None) -> dict[str, Any]:
    ensure_directories(config)
    state = state or load_or_init_state(config.state_path)
    runtime = load_runtime_config(config.config_path)
    adapters = [adapter] if adapter is not None else build_adapter_chain(runtime)
    state.setdefault("queue", {"pending": [], "completed": []})
    state.setdefault("records", {})
    state.setdefault("errors", {})
    results = recover_pending_queue(config, state)
    for card_path in approved_card_paths(config):
        try:
            results.append(create_queue_record(config=config, card_path=card_path, state=state))
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            fingerprint = sha256_file(card_path)
            state["errors"][fingerprint] = {
                "artifact": str(card_path),
                "error": str(exc),
                "recorded_at": utc_now(),
            }
            results.append({"status": "error", "artifact": str(card_path), "error": str(exc)})
    results.extend(evaluate_pending_queue(config=config, state=state, adapters=adapters, runtime=runtime))
    state["updated_at"] = utc_now()
    atomic_write_json(config.state_path, state)
    write_manifest(config, state)
    return {
        "repo_root": str(config.repo_root),
        "review_root": str(config.review_root),
        "battle_root": str(config.battle_root),
        "config_path": str(config.config_path),
        "queue_root": str(config.queue_root),
        "reports_root": str(config.reports_root),
        "state_path": str(config.state_path),
        "manifest_path": str(config.manifest_path),
        "runtime": {
            "enabled_adapters": runtime.enabled_adapters,
            "model_names": runtime.model_names,
            "timeout_seconds": runtime.timeout_seconds,
            "fallback_policy": runtime.fallback_policy,
        },
        "updated_at": state["updated_at"],
        "results": results,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nova donor knowledge battle gate v1")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--review-root", type=Path, default=None)
    parser.add_argument("--battle-root", type=Path, default=None)
    parser.add_argument("--adapter", type=str, default="mock")
    parser.add_argument("--action", choices=("sync",), default="sync")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    config = load_config(args.root, battle_root=args.battle_root, review_root=args.review_root)
    adapter = build_adapter(args.adapter)
    if args.action == "sync":
        summary = sync_battle_gate(config, adapter=adapter)
    else:
        raise BattleError(f"Unsupported action: {args.action}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
