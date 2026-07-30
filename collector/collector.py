from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import fnmatch
import re
import time
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import yaml


UTC = timezone.utc


class CollectorError(RuntimeError):
    """Base collector failure."""


class SourceCatalogError(CollectorError):
    """Raised when the source catalog cannot be parsed."""


class GitHubSourceError(CollectorError):
    """Raised when a GitHub source cannot be read."""


class RegistryError(CollectorError):
    """Raised when the source registry or policy is invalid."""


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    name: str
    canonical_url: str | None
    category: str
    priority: int
    description: str
    update_strategy: str
    enabled: bool = True
    role: str = "KEEP_REFERENCE"
    unique_value: str = ""
    overlap_policy: str = "reference_only"
    canonical_status: str = "proven"
    collection_status: str = "eligible"
    source_type: str = "repository"
    verdict_hint: str = "TAKE_AS_DONOR"
    trust_tier: str = "T1"
    project_id: str | None = None
    expected_donor_value: str = ""
    collection_reason: str = ""
    upstream_ref: str = ""
    topic_tags: tuple[str, ...] = ()
    collect: tuple[str, ...] = ()
    allowed_tiers: tuple[str, ...] = ("T0", "T1", "T2", "T3", "T4")
    filters: dict[str, Any] = field(default_factory=dict)
    license_status: str = "unknown"
    canonical_url_status: str = "proven"

    @property
    def repo(self) -> str:
        if self.canonical_url:
            owner, repo = parse_github_repo(self.canonical_url)
            return f"{owner}/{repo}"
        return self.project_id or self.source_id

    @property
    def slug(self) -> str:
        return safe_slug(self.repo)

    @property
    def url(self) -> str:
        return self.canonical_url or ""

    def to_registry_item(self) -> dict[str, Any]:
        return {
            "id": self.source_id,
            "name": self.name,
            "repository": self.canonical_url,
            "enabled": self.enabled,
            "role": self.role,
            "unique_value": self.unique_value,
            "overlap_policy": self.overlap_policy,
            "canonical_status": self.canonical_status,
            "collection_status": self.collection_status,
            "category": self.category,
            "priority": self.priority,
            "source_type": self.source_type,
            "verdict_hint": self.verdict_hint,
            "trust_tier": self.trust_tier,
            "project_id": self.project_id or self.source_id,
            "expected_donor_value": self.expected_donor_value,
            "collection_reason": self.collection_reason,
            "upstream_ref": self.upstream_ref,
            "topic_tags": list(self.topic_tags),
            "collect": list(self.collect),
            "trust_policy": {"allowed_tiers": list(self.allowed_tiers)},
            "filters": dict(self.filters),
            "license_status": self.license_status,
            "description": self.description,
            "update_strategy": self.update_strategy,
        }


@dataclass(frozen=True)
class FilterPolicy:
    policy_version: int
    allow_topics: tuple[str, ...]
    deny_topics: tuple[str, ...]
    protected_paths: tuple[str, ...]
    protected_content_patterns: tuple[str, ...]
    duplicate_strategy: str
    trust_tier_routes: dict[str, str]
    max_retries: int
    retry_delay_seconds: int


@dataclass(frozen=True)
class SourceDecision:
    source_id: str
    project_id: str
    canonical_url: str | None
    source_type: str
    trust_tier: str
    verdict_hint: str
    route: str
    collection_status: str
    rejection_reason: str
    license_status: str
    retrieved_at: str
    content_hash: str
    topic_tags: tuple[str, ...]
    upstream_ref: str
    collection_reason: str
    expected_donor_value: str
    allowed_tiers: tuple[str, ...]
    writes: bool = False


@dataclass(frozen=True)
class RegistryValidation:
    ok: bool
    sources_total: int
    enabled_sources: int
    unresolved_sources: int
    duplicate_ids: tuple[str, ...] = ()
    invalid_sources: tuple[str, ...] = ()
    details: tuple[str, ...] = ()


def _as_tuple(value: Any, fallback: tuple[str, ...] = ()) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    if value is None:
        return fallback
    return (str(value),)


def _safe_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _normalize_repository(repository: Any) -> str | None:
    if repository in {None, ""}:
        return None
    if not isinstance(repository, str):
        raise RegistryError("canonical repository must be a string or null")
    repository = repository.strip()
    if not repository:
        return None
    if repository.startswith("http://") or repository.startswith("https://"):
        try:
            owner, repo = parse_github_repo(repository)
        except SourceCatalogError as exc:
            raise RegistryError(str(exc)) from exc
        return f"https://github.com/{owner}/{repo}"
    raise RegistryError(f"Unsupported canonical repository URL: {repository}")


def _source_id_from_entry(entry: Mapping[str, Any]) -> str:
    source_id = entry.get("id") or entry.get("source_id") or entry.get("name")
    if not isinstance(source_id, str) or not source_id.strip():
        raise RegistryError("Each registry entry requires an id")
    return safe_slug(source_id)


def _source_project_id(entry: Mapping[str, Any], source_id: str) -> str:
    project_id = entry.get("project_id") or entry.get("project")
    if isinstance(project_id, str) and project_id.strip():
        return project_id.strip()
    return source_id


def _source_allowed_tiers(entry: Mapping[str, Any], fallback: tuple[str, ...]) -> tuple[str, ...]:
    trust_policy = _safe_mapping(entry.get("trust_policy"))
    return _as_tuple(trust_policy.get("allowed_tiers"), fallback)


def _make_source_spec(entry: Mapping[str, Any], *, priority: int) -> SourceSpec:
    source_id = _source_id_from_entry(entry)
    canonical_url = _normalize_repository(entry.get("repository", entry.get("canonical_url")))
    canonical_status = str(entry.get("canonical_status", "proven" if canonical_url else "unresolved"))
    if canonical_url and urlparse(canonical_url).netloc.lower() != "github.com":
        raise RegistryError(f"Canonical repository must be a GitHub URL for {source_id}")
    if canonical_url and canonical_status == "unresolved":
        raise RegistryError(f"Canonical URL present but status unresolved for {source_id}")
    if not canonical_url:
        canonical_status = "unresolved"
    collection_status = str(entry.get("collection_status", "eligible" if canonical_status == "proven" else "blocked"))
    return SourceSpec(
        source_id=source_id,
        name=str(entry.get("name", source_id)),
        canonical_url=canonical_url,
        category=str(entry.get("category", "uncategorized")),
        priority=int(entry.get("priority", priority)),
        description=str(entry.get("description", "")),
        update_strategy=str(entry.get("update_strategy", entry.get("collection_reason", ""))),
        enabled=bool(entry.get("enabled", True)),
        role=str(entry.get("role", entry.get("verdict_hint", "KEEP_REFERENCE"))),
        unique_value=str(entry.get("unique_value", entry.get("expected_donor_value", ""))),
        overlap_policy=str(entry.get("overlap_policy", "reference_only")),
        canonical_status=canonical_status,
        collection_status=collection_status,
        source_type=str(entry.get("source_type", "repository")),
        verdict_hint=str(entry.get("verdict_hint", "WATCH")),
        trust_tier=str(entry.get("trust_tier", "T1")),
        project_id=_source_project_id(entry, source_id),
        expected_donor_value=str(entry.get("expected_donor_value", "")),
        collection_reason=str(entry.get("collection_reason", "")),
        upstream_ref=str(entry.get("upstream_ref", "")),
        topic_tags=_as_tuple(entry.get("topic_tags")),
        collect=_as_tuple(entry.get("collect")),
        allowed_tiers=_source_allowed_tiers(entry, ("T0", "T1", "T2", "T3", "T4")),
        filters=_safe_mapping(entry.get("filters")),
        license_status=str(entry.get("license_status", "unknown")),
    )


def _load_yaml_document(path: Path) -> Any:
    if not path.exists():
        raise RegistryError(f"Registry file not found: {path}")
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        payload = yaml.safe_load(handle)
    return payload


def load_filter_policy(path: Path) -> FilterPolicy:
    payload = _load_yaml_document(path)
    if not isinstance(payload, Mapping):
        raise RegistryError("filter policy must be a mapping")
    protected = _safe_mapping(payload.get("protected_exclusions"))
    return FilterPolicy(
        policy_version=int(payload.get("policy_version", 1)),
        allow_topics=_as_tuple(payload.get("allow_topics")),
        deny_topics=_as_tuple(payload.get("deny_topics")),
        protected_paths=_as_tuple(protected.get("paths")),
        protected_content_patterns=_as_tuple(protected.get("content_patterns")),
        duplicate_strategy=str(payload.get("duplicate_strategy", "normalized_hash")),
        trust_tier_routes={str(key): str(value) for key, value in _safe_mapping(payload.get("trust_tier_routes")).items()},
        max_retries=int(_safe_mapping(payload.get("retry_policy")).get("max_retries", 2)),
        retry_delay_seconds=int(_safe_mapping(payload.get("retry_policy")).get("delay_seconds", 1)),
    )


def load_source_registry(path: Path) -> list[SourceSpec]:
    payload = _load_yaml_document(path)
    if not isinstance(payload, Mapping):
        raise RegistryError("source registry must be a mapping")
    entries = payload.get("sources", [])
    if not isinstance(entries, list):
        raise RegistryError("source registry sources must be a list")
    sources: list[SourceSpec] = []
    seen_ids: set[str] = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping):
            raise RegistryError(f"Registry entry at index {index} must be a mapping")
        source = _make_source_spec(entry, priority=index)
        if source.source_id in seen_ids:
            raise RegistryError(f"Duplicate source id: {source.source_id}")
        seen_ids.add(source.source_id)
        sources.append(source)
    return sources


def load_sources_catalog(path: Path) -> list[SourceSpec]:
    return load_source_registry(path)


def normalized_content_hash(text: str) -> str:
    normalized = " ".join(str(text).split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def deduplicate_payloads(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, Mapping):
            continue
        content_hash = str(item.get("content_hash", ""))
        if not content_hash:
            continue
        payload = merged.setdefault(
            content_hash,
            {
                **dict(item),
                "upstream_refs": [],
            },
        )
        upstream_ref = item.get("upstream_ref")
        if upstream_ref:
            payload.setdefault("upstream_refs", [])
            if upstream_ref not in payload["upstream_refs"]:
                payload["upstream_refs"].append(upstream_ref)
        provenance = item.get("canonical_url")
        if provenance and provenance not in payload.get("provenance_urls", []):
            payload.setdefault("provenance_urls", [])
            payload["provenance_urls"].append(provenance)
    return list(merged.values())


def _safe_match_any(value: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(value, pattern) for pattern in patterns)


def _content_contains_protected(text: str, patterns: Iterable[str]) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


def _source_route(source: SourceSpec, policy: FilterPolicy) -> str:
    route = policy.trust_tier_routes.get(source.trust_tier, source.verdict_hint)
    if source.verdict_hint in {"REJECT", "QUARANTINE"}:
        return source.verdict_hint
    return route


def classify_source(
    source: SourceSpec,
    *,
    policy: FilterPolicy,
    retrieved_at: str | None = None,
    content_hash_seed: str | None = None,
    gemini_hint: str | None = None,
) -> SourceDecision:
    retrieved_at = retrieved_at or utc_now()
    route = _source_route(source, policy)
    reason_parts = [source.collection_reason or source.description or "registry entry"]
    rejection_reason = ""

    if not source.enabled:
        route = "WATCH"
        rejection_reason = "source disabled"
    elif not source.canonical_url:
        route = "QUARANTINE"
        rejection_reason = "canonical repository unresolved"
    elif source.canonical_status != "proven":
        route = "QUARANTINE"
        rejection_reason = f"canonical status {source.canonical_status}"
    elif source.source_type == "reject":
        route = "REJECT"
        rejection_reason = "source explicitly rejected"
    elif source.trust_tier not in source.allowed_tiers:
        route = "QUARANTINE"
        rejection_reason = f"trust tier {source.trust_tier} outside allowed tiers"
    elif source.verdict_hint == "EVAL_ONLY":
        route = "EVAL_ONLY"
    elif source.verdict_hint in {"WATCH", "SANDBOX", "FAILURE_LESSON", "REJECT", "QUARANTINE"}:
        route = source.verdict_hint

    if gemini_hint and route not in {"REJECT", "QUARANTINE"}:
        if gemini_hint in {"TAKE", "TAKE_AS_DONOR", "EVAL_ONLY", "FAILURE_LESSON", "SANDBOX", "WATCH"}:
            reason_parts.append(f"gemini_hint={gemini_hint}")
        if route == "WATCH" and gemini_hint == "TAKE":
            reason_parts.append("hard policy keeps WATCH")

    if not rejection_reason and route in {"REJECT", "QUARANTINE"}:
        rejection_reason = "policy rejected source"

    content_hash = normalized_content_hash(
        content_hash_seed
        or "|".join(
            [
                source.source_id,
                source.project_id or "",
                source.canonical_url or "",
                source.verdict_hint,
                source.trust_tier,
            ]
        )
    )
    return SourceDecision(
        source_id=source.source_id,
        project_id=source.project_id or source.source_id,
        canonical_url=source.canonical_url,
        source_type=source.source_type,
        trust_tier=source.trust_tier,
        verdict_hint=source.verdict_hint,
        route=route,
        collection_status=source.collection_status if source.enabled else "skipped",
        rejection_reason=rejection_reason,
        license_status=source.license_status,
        retrieved_at=retrieved_at,
        content_hash=content_hash,
        topic_tags=source.topic_tags,
        upstream_ref=source.upstream_ref,
        collection_reason="; ".join(reason_parts),
        expected_donor_value=source.expected_donor_value,
        allowed_tiers=source.allowed_tiers,
        writes=False,
    )


def validate_registry(sources: Iterable[SourceSpec], policy: FilterPolicy | None = None) -> RegistryValidation:
    policy = policy or FilterPolicy(
        policy_version=1,
        allow_topics=(),
        deny_topics=(),
        protected_paths=(),
        protected_content_patterns=(),
        duplicate_strategy="normalized_hash",
        trust_tier_routes={},
        max_retries=2,
        retry_delay_seconds=1,
    )
    seen_ids: set[str] = set()
    seen_canonical_urls: dict[str, str] = {}
    duplicate_ids: list[str] = []
    invalid_sources: list[str] = []
    unresolved = 0
    total = 0
    enabled = 0
    for source in sources:
        total += 1
        if source.source_id in seen_ids:
            duplicate_ids.append(source.source_id)
        seen_ids.add(source.source_id)
        if source.enabled:
            enabled += 1
            if not source.role or source.role == "KEEP_REFERENCE":
                invalid_sources.append(source.source_id)
            if not source.unique_value.strip():
                invalid_sources.append(source.source_id)
            if source.canonical_status != "proven" or not source.canonical_url:
                unresolved += 1
                invalid_sources.append(source.source_id)
            elif source.canonical_url in seen_canonical_urls:
                unresolved += 1
                invalid_sources.extend([source.source_id, seen_canonical_urls[source.canonical_url]])
            else:
                seen_canonical_urls[source.canonical_url] = source.source_id
        elif source.canonical_status != "proven" or not source.canonical_url:
            unresolved += 1
        if source.canonical_url and urlparse(source.canonical_url).netloc.lower() != "github.com":
            invalid_sources.append(source.source_id)
        if source.source_id == "kpr-nova-donor-knowledge":
            invalid_sources.append(source.source_id)
        if source.trust_tier not in source.allowed_tiers:
            invalid_sources.append(source.source_id)
    details = []
    if duplicate_ids:
        details.append(f"duplicate ids: {', '.join(sorted(set(duplicate_ids)))}")
    if invalid_sources:
        details.append(f"invalid sources: {', '.join(sorted(set(invalid_sources)))}")
    return RegistryValidation(
        ok=not duplicate_ids and not invalid_sources,
        sources_total=total,
        enabled_sources=enabled,
        unresolved_sources=unresolved,
        duplicate_ids=tuple(sorted(set(duplicate_ids))),
        invalid_sources=tuple(sorted(set(invalid_sources))),
        details=tuple(details),
    )


def filter_content(
    *,
    path: str,
    content: str,
    policy: FilterPolicy,
    license_status: str = "unknown",
    trust_tier: str = "T1",
    verdict_hint: str = "WATCH",
    gemini_hint: str | None = None,
) -> dict[str, Any]:
    reason_parts: list[str] = []
    normalized_content = " ".join(content.split())
    if _safe_match_any(path, policy.protected_paths):
        reason_parts.append("protected path")
    if _content_contains_protected(normalized_content, policy.protected_content_patterns):
        reason_parts.append("protected content")
    if license_status == "unknown":
        reason_parts.append("license unknown")
    if trust_tier not in {"T0", "T1", "T2"}:
        reason_parts.append(f"trust tier {trust_tier}")
    if verdict_hint == "REJECT":
        reason_parts.append("project rejected")
    if gemini_hint and gemini_hint in {"TAKE", "TAKE_AS_DONOR"} and reason_parts:
        reason_parts.append("gemini hint overridden by hard policy")
    route = "QUARANTINE" if reason_parts else "TAKE"
    if verdict_hint in {"EVAL_ONLY", "FAILURE_LESSON", "SANDBOX", "WATCH"} and route == "TAKE":
        route = verdict_hint
    if verdict_hint == "REJECT":
        route = "REJECT"
    return {
        "route": route,
        "rejection_reason": "; ".join(reason_parts),
        "content_hash": normalized_content_hash(normalized_content),
        "redacted": bool(reason_parts),
    }


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip()).strip("-").lower()
    return slug or "source"


def parse_github_repo(url: str) -> tuple[str, str]:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != "github.com":
        raise SourceCatalogError(f"Unsupported GitHub source URL: {url}")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise SourceCatalogError(f"Invalid GitHub repository URL: {url}")
    owner = parts[0]
    repo = parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    return owner, repo


def load_sources_catalog(path: Path) -> list[SourceSpec]:
    return load_source_registry(path)


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "updated_at": None, "sources": {}}
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise CollectorError("state.json must contain a JSON object")
    data.setdefault("schema_version", 1)
    data.setdefault("updated_at", None)
    data.setdefault("sources", {})
    if not isinstance(data["sources"], dict):
        raise CollectorError("state.json sources must be a mapping")
    return data


def _default_filter_policy_path(sources_path: Path) -> Path:
    return sources_path.with_name("filter_policy.yaml")


def _validate_paths(source: SourceSpec, policy: FilterPolicy) -> tuple[str, ...]:
    reasons: list[str] = []
    if source.source_id == "kpr-nova-donor-knowledge":
        reasons.append("self-ingest blocked")
    if not source.enabled:
        reasons.append("disabled source")
    if source.canonical_status != "proven" or not source.canonical_url:
        reasons.append("canonical repository unresolved")
    if source.trust_tier not in source.allowed_tiers:
        reasons.append(f"trust tier {source.trust_tier} not allowed")
    if source.verdict_hint == "REJECT":
        reasons.append("rejected project")
    if source.verdict_hint == "QUARANTINE":
        reasons.append("quarantine required")
    if source.category and source.category.lower() in {"marketing", "pricing"}:
        reasons.append("denylisted topic")
    if source.collection_status == "blocked":
        reasons.append("blocked by registry")
    if source.collection_status == "skipped":
        reasons.append("skipped by registry")
    if policy.allow_topics and source.category not in policy.allow_topics:
        reasons.append("topic not allowed")
    return tuple(reasons)


def source_registry_rows(sources: Iterable[SourceSpec]) -> list[dict[str, Any]]:
    return [source.to_registry_item() for source in sources]


def validate_config_report(sources: list[SourceSpec], policy: FilterPolicy) -> dict[str, Any]:
    validation = validate_registry(sources, policy)
    return {
        "status": "ok" if validation.ok else "invalid",
        "sources_total": validation.sources_total,
        "enabled_sources": validation.enabled_sources,
        "unresolved_sources": validation.unresolved_sources,
        "duplicate_ids": list(validation.duplicate_ids),
        "invalid_sources": list(validation.invalid_sources),
        "details": list(validation.details),
        "policy_version": policy.policy_version,
    }


def list_sources_report(sources: list[SourceSpec]) -> dict[str, Any]:
    return {
        "count": len(sources),
        "sources": source_registry_rows(sources),
        "source_ids": [source.source_id for source in sources],
    }


def dry_run_report(
    sources: list[SourceSpec],
    policy: FilterPolicy,
    *,
    limit: int | None = None,
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    retrieved_at = retrieved_at or utc_now()
    selected = sources[: max(0, limit) if limit is not None else None]
    decisions: list[SourceDecision] = []
    for source in selected:
        reasons = _validate_paths(source, policy)
        gemini_hint = None
        if source.verdict_hint in {"TAKE", "TAKE_AS_DONOR"}:
            gemini_hint = "TAKE"
        decisions.append(
            classify_source(
                source,
                policy=policy,
                retrieved_at=retrieved_at,
                gemini_hint=gemini_hint,
                content_hash_seed="|".join([source.source_id, source.project_id or source.source_id]),
            )
        )
        if reasons:
            # Preserve dry-run determinism: hard policy always wins.
            last = decisions[-1]
            decisions[-1] = dataclasses.replace(
                last,
                route="QUARANTINE" if "canonical repository unresolved" in reasons or "blocked by registry" in reasons else last.route,
                rejection_reason="; ".join(reasons if reasons else (last.rejection_reason,)),
            )
    results = [dataclasses.asdict(decision) for decision in decisions]
    deduplicated = deduplicate_payloads(results)
    return {
        "mode": "dry_run",
        "retrieved_at": retrieved_at,
        "selected_count": len(selected),
        "sources_total": len(sources),
        "results": results,
        "deduplicated_results": deduplicated,
        "github_writes_observed": 0,
        "rejection_reasons": [
            {
                "source_id": decision.source_id,
                "rejection_reason": decision.rejection_reason,
                "route": decision.route,
            }
            for decision in decisions
            if decision.rejection_reason
        ],
    }


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent), suffix=".tmp") as tmp:
        json.dump(payload, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
        temp_name = tmp.name
    Path(temp_name).replace(path)


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def normalize_change(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "filename": entry.get("filename", ""),
        "status": entry.get("status", ""),
        "additions": entry.get("additions", 0),
        "deletions": entry.get("deletions", 0),
        "changes": entry.get("changes", 0),
    }


class GitHubClient:
    def __init__(
        self,
        *,
        timeout_seconds: int = 20,
        max_retries: int = 2,
        retry_delay_seconds: int = 1,
        opener: Callable[..., Any] | None = None,
        user_agent: str = "kpr-nova-donor-collector-v1",
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, int(max_retries))
        self.retry_delay_seconds = max(0, int(retry_delay_seconds))
        self.opener = opener or urlopen
        self.user_agent = user_agent

    def _get_json(self, url: str) -> dict[str, Any]:
        request = Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": self.user_agent,
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with self.opener(request, timeout=self.timeout_seconds) as response:  # type: ignore[misc]
                    payload = response.read().decode("utf-8", errors="replace")
                data = json.loads(payload)
                if not isinstance(data, dict):
                    raise GitHubSourceError(f"GitHub response was not a JSON object: {url}")
                return data
            except HTTPError as exc:
                last_error = exc
                retryable = exc.code >= 500 or exc.code == 429
                if attempt >= self.max_retries or not retryable:
                    raise GitHubSourceError(f"GitHub request failed for {url}: {exc.code}") from exc
            except URLError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise GitHubSourceError(f"GitHub request failed for {url}: {exc.reason}") from exc
            except TimeoutError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise GitHubSourceError(f"GitHub request timed out for {url}") from exc
            except json.JSONDecodeError as exc:
                raise GitHubSourceError(f"GitHub response was not valid JSON: {url}") from exc
            if attempt < self.max_retries:
                time.sleep(self.retry_delay_seconds)
        if last_error is not None:
            raise GitHubSourceError(f"GitHub request failed for {url}") from last_error
        raise GitHubSourceError(f"GitHub request failed for {url}")

    def repo_info(self, owner: str, repo: str) -> dict[str, Any]:
        return self._get_json(f"https://api.github.com/repos/{owner}/{repo}")

    def latest_commit(self, owner: str, repo: str, branch: str) -> dict[str, Any]:
        return self._get_json(f"https://api.github.com/repos/{owner}/{repo}/commits/{branch}")

    def commit(self, owner: str, repo: str, sha: str) -> dict[str, Any]:
        return self._get_json(f"https://api.github.com/repos/{owner}/{repo}/commits/{sha}")

    def compare(self, owner: str, repo: str, base: str, head: str) -> dict[str, Any]:
        return self._get_json(f"https://api.github.com/repos/{owner}/{repo}/compare/{base}...{head}")


@dataclass
class CollectorResult:
    source: str
    repo: str
    status: str
    commit: str | None = None
    previous_commit: str | None = None
    collected_at: str | None = None
    incoming_path: str | None = None
    changes: list[dict[str, Any]] | None = None
    error: str | None = None


def incoming_artifact_path(incoming_root: Path, source: SourceSpec, commit_sha: str, collected_at: str) -> Path:
    stamp = collected_at.replace(":", "").replace("-", "")
    return incoming_root / source.slug / f"{stamp}_{commit_sha[:12]}.json"


def make_metadata(
    *,
    source: SourceSpec,
    commit_sha: str,
    commit_date: str,
    collected_at: str,
    previous_commit: str | None,
    changes: Iterable[dict[str, Any]],
    note: str,
) -> dict[str, Any]:
    retrieved_at = collected_at
    content_hash = normalized_content_hash("|".join([source.source_id, source.repo, commit_sha, collected_at]))
    return {
        "source_id": source.source_id,
        "project_id": source.project_id or source.source_id,
        "canonical_url": source.canonical_url,
        "source_type": source.source_type,
        "trust_tier": source.trust_tier,
        "license_status": source.license_status,
        "topic_tags": list(source.topic_tags),
        "upstream_ref": source.upstream_ref,
        "collection_reason": source.collection_reason or source.description,
        "expected_donor_value": source.expected_donor_value,
        "verdict_hint": source.verdict_hint,
        "retrieved_at": retrieved_at,
        "content_hash": content_hash,
        "source": {
            "source_id": source.source_id,
            "name": source.name,
            "url": source.url,
            "category": source.category,
            "priority": source.priority,
            "repo": source.repo,
            "canonical_status": source.canonical_status,
            "collection_status": source.collection_status,
        },
        "commit": commit_sha,
        "commit_date": commit_date,
        "collected_at": collected_at,
        "previous_commit": previous_commit,
        "changes": list(changes),
        "note": note,
    }


def collect_source(
    source: SourceSpec,
    *,
    github: GitHubClient,
    state: dict[str, Any],
    incoming_root: Path,
) -> CollectorResult:
    if not source.enabled:
        return CollectorResult(
            source=source.name,
            repo=source.repo,
            status="skipped",
            error="source disabled",
            collected_at=utc_now(),
        )
    if source.canonical_status != "proven" or not source.canonical_url:
        return CollectorResult(
            source=source.name,
            repo=source.repo,
            status="blocked",
            error="canonical repository unresolved",
            collected_at=utc_now(),
        )

    previous = state.get("sources", {}).get(source.repo, {})
    previous_commit = str(previous.get("last_seen_commit", "") or "") or None
    owner, repo = parse_github_repo(source.canonical_url)
    repo_info = github.repo_info(owner, repo)
    default_branch = str(repo_info.get("default_branch", "main") or "main")
    latest = github.latest_commit(owner, repo, default_branch)
    latest_commit = str(latest.get("sha", "") or "").strip()
    if not latest_commit:
        raise GitHubSourceError(f"Could not determine latest commit for {source.repo}")

    if previous_commit == latest_commit:
        return CollectorResult(
            source=source.name,
            repo=source.repo,
            status="unchanged",
            commit=latest_commit,
            previous_commit=previous_commit,
            collected_at=utc_now(),
        )

    commit_detail: dict[str, Any]
    change_entries: list[dict[str, Any]]
    note = "latest commit snapshot"
    if previous_commit:
        try:
            compare = github.compare(owner, repo, previous_commit, latest_commit)
            note = f"compare from {previous_commit} to {latest_commit}"
            change_entries = [normalize_change(entry) for entry in compare.get("files", []) if isinstance(entry, dict)]
            if not change_entries:
                commit_detail = github.commit(owner, repo, latest_commit)
                change_entries = [normalize_change(entry) for entry in commit_detail.get("files", []) if isinstance(entry, dict)]
            else:
                commit_detail = github.commit(owner, repo, latest_commit)
        except GitHubSourceError:
            commit_detail = github.commit(owner, repo, latest_commit)
            change_entries = [normalize_change(entry) for entry in commit_detail.get("files", []) if isinstance(entry, dict)]
            note = "compare unavailable; fell back to latest commit snapshot"
    else:
        commit_detail = github.commit(owner, repo, latest_commit)
        change_entries = [normalize_change(entry) for entry in commit_detail.get("files", []) if isinstance(entry, dict)]

    collected_at = utc_now()
    commit_date = (
        str(commit_detail.get("commit", {}).get("author", {}).get("date", "") or "")
        or str(commit_detail.get("commit", {}).get("committer", {}).get("date", "") or "")
    )
    artifact = make_metadata(
        source=source,
        commit_sha=latest_commit,
        commit_date=commit_date,
        collected_at=collected_at,
        previous_commit=previous_commit,
        changes=change_entries,
        note=note,
    )
    artifact_path = incoming_artifact_path(incoming_root, source, latest_commit, collected_at)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    state.setdefault("sources", {})[source.repo] = {
        "name": source.name,
        "url": source.url,
        "category": source.category,
        "priority": source.priority,
        "source_id": source.source_id,
        "canonical_url": source.canonical_url,
        "source_type": source.source_type,
        "trust_tier": source.trust_tier,
        "verdict_hint": source.verdict_hint,
        "license_status": source.license_status,
        "last_seen_commit": latest_commit,
        "last_commit_date": commit_date,
        "last_collected_at": collected_at,
        "last_incoming": str(artifact_path),
        "last_status": "collected",
    }
    return CollectorResult(
        source=source.name,
        repo=source.repo,
        status="collected",
        commit=latest_commit,
        previous_commit=previous_commit,
        collected_at=collected_at,
        incoming_path=str(artifact_path),
        changes=change_entries,
    )


def collect(
    *,
    repo_root: Path,
    sources_path: Path,
    state_path: Path,
    incoming_root: Path,
    github: GitHubClient | None = None,
    policy_path: Path | None = None,
) -> dict[str, Any]:
    sources = load_sources_catalog(sources_path)
    policy = load_filter_policy(policy_path or sources_path.with_name("filter_policy.yaml"))
    github = github or GitHubClient(
        max_retries=policy.max_retries,
        retry_delay_seconds=policy.retry_delay_seconds,
    )
    state = load_state(state_path)
    ensure_directory(incoming_root)

    results: list[CollectorResult] = []
    for source in sources:
        decision = classify_source(source, policy=policy)
        if decision.collection_status != "eligible" or decision.route in {"REJECT", "QUARANTINE", "WATCH", "SANDBOX", "FAILURE_LESSON"}:
            blocked_result = CollectorResult(
                source=source.name,
                repo=source.repo,
                status="skipped" if not source.enabled else "blocked",
                error=decision.rejection_reason or decision.route,
                collected_at=decision.retrieved_at,
            )
            results.append(blocked_result)
            state.setdefault("sources", {})[source.repo] = {
                "name": source.name,
                "url": source.url,
                "category": source.category,
                "priority": source.priority,
                "source_id": source.source_id,
                "canonical_url": source.canonical_url,
                "source_type": source.source_type,
                "trust_tier": source.trust_tier,
                "verdict_hint": source.verdict_hint,
                "license_status": source.license_status,
                "last_status": blocked_result.status,
                "last_error": blocked_result.error,
                "last_collected_at": blocked_result.collected_at,
            }
            continue
        try:
            result = collect_source(source, github=github, state=state, incoming_root=incoming_root)
        except KeyboardInterrupt:
            raise
        except CollectorError as exc:
            error_result = CollectorResult(
                source=source.name,
                repo=source.repo,
                status="error",
                error=str(exc),
                collected_at=utc_now(),
            )
            state.setdefault("sources", {})[source.repo] = {
                "name": source.name,
                "url": source.url,
                "category": source.category,
                "priority": source.priority,
                "source_id": source.source_id,
                "canonical_url": source.canonical_url,
                "source_type": source.source_type,
                "trust_tier": source.trust_tier,
                "verdict_hint": source.verdict_hint,
                "license_status": source.license_status,
                "last_status": "error",
                "last_error": str(exc),
                "last_collected_at": error_result.collected_at,
            }
            results.append(error_result)
            continue
        except Exception as exc:
            error_result = CollectorResult(
                source=source.name,
                repo=source.repo,
                status="error",
                error=str(exc),
                collected_at=utc_now(),
            )
            state.setdefault("sources", {})[source.repo] = {
                "name": source.name,
                "url": source.url,
                "category": source.category,
                "priority": source.priority,
                "source_id": source.source_id,
                "canonical_url": source.canonical_url,
                "source_type": source.source_type,
                "trust_tier": source.trust_tier,
                "verdict_hint": source.verdict_hint,
                "license_status": source.license_status,
                "last_status": "error",
                "last_error": str(exc),
                "last_collected_at": error_result.collected_at,
            }
            results.append(error_result)
            continue
        results.append(result)

    state["updated_at"] = utc_now()
    state["schema_version"] = 1
    atomic_write_json(state_path, state)
    summary = {
        "repo_root": str(repo_root),
        "sources_path": str(sources_path),
        "state_path": str(state_path),
        "incoming_root": str(incoming_root),
        "results": [dataclasses.asdict(result) for result in results],
        "updated_at": state["updated_at"],
    }
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nova donor knowledge collector v1")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--sources", type=Path, default=None)
    parser.add_argument("--policy", type=Path, default=None)
    subparsers = parser.add_subparsers(dest="command", required=False)

    validate = subparsers.add_parser("validate-config", help="Validate the source registry and filter policy")
    validate.set_defaults(command="validate-config")

    list_sources_cmd = subparsers.add_parser("list-sources", help="List the canonical source registry")
    list_sources_cmd.set_defaults(command="list-sources")

    dry_run = subparsers.add_parser("dry-run", help="Run a bounded collector dry-run with no GitHub writes")
    dry_run.add_argument("--limit", type=int, default=8)
    dry_run.set_defaults(command="dry-run")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = args.root.resolve()
    sources_path = args.sources or (repo_root / "sources" / "sources.yaml")
    policy_path = args.policy or _default_filter_policy_path(sources_path)
    sources = load_sources_catalog(sources_path)
    policy = load_filter_policy(policy_path)

    if args.command == "validate-config":
        summary = validate_config_report(sources, policy)
    elif args.command == "list-sources":
        summary = list_sources_report(sources)
    elif args.command == "dry-run":
        summary = dry_run_report(sources, policy, limit=args.limit)
    else:
        state_path = repo_root / "collector" / "state.json"
        incoming_root = repo_root / "incoming"
        summary = collect(
            repo_root=repo_root,
            sources_path=sources_path,
            state_path=state_path,
            incoming_root=incoming_root,
            policy_path=policy_path,
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
