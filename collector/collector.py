from __future__ import annotations

import argparse
import dataclasses
import json
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


UTC = timezone.utc


class CollectorError(RuntimeError):
    """Base collector failure."""


class SourceCatalogError(CollectorError):
    """Raised when the source catalog cannot be parsed."""


class GitHubSourceError(CollectorError):
    """Raised when a GitHub source cannot be read."""


@dataclass(frozen=True)
class SourceSpec:
    name: str
    url: str
    category: str
    priority: int
    description: str
    update_strategy: str

    @property
    def repo(self) -> str:
        owner, repo = parse_github_repo(self.url)
        return f"{owner}/{repo}"

    @property
    def slug(self) -> str:
        return safe_slug(self.repo)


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
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = [line.rstrip() for line in text.splitlines()]
    if not lines or lines[0].strip() != "sources:":
        raise SourceCatalogError("sources.yaml must begin with 'sources:'")

    items: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in lines[1:]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            if current:
                items.append(current)
                current = {}
            key, value = stripped[2:].split(":", 1)
            current[key.strip()] = value.strip()
            continue
        if ":" not in stripped:
            raise SourceCatalogError(f"Invalid line in sources.yaml: {raw_line}")
        key, value = stripped.split(":", 1)
        current[key.strip()] = value.strip()
    if current:
        items.append(current)

    required = {"name", "url", "category", "priority", "description", "update_strategy"}
    sources: list[SourceSpec] = []
    for entry in items:
        missing = required - entry.keys()
        if missing:
            raise SourceCatalogError(f"Missing required fields in sources.yaml entry: {sorted(missing)}")
        try:
            priority = int(entry["priority"])
        except ValueError as exc:
            raise SourceCatalogError(f"Invalid priority value for {entry['name']!r}") from exc
        sources.append(
            SourceSpec(
                name=entry["name"],
                url=entry["url"],
                category=entry["category"],
                priority=priority,
                description=entry["description"],
                update_strategy=entry["update_strategy"],
            )
        )
    return sources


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
        opener: Callable[..., Any] | None = None,
        user_agent: str = "kpr-nova-donor-collector-v1",
    ) -> None:
        self.timeout_seconds = timeout_seconds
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
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:  # type: ignore[misc]
                payload = response.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            raise GitHubSourceError(f"GitHub request failed for {url}: {exc.code}") from exc
        except URLError as exc:
            raise GitHubSourceError(f"GitHub request failed for {url}: {exc.reason}") from exc
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise GitHubSourceError(f"GitHub response was not a JSON object: {url}")
        return data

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
    return {
        "source": {
            "name": source.name,
            "url": source.url,
            "category": source.category,
            "priority": source.priority,
            "repo": source.repo,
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
    previous = state.get("sources", {}).get(source.repo, {})
    previous_commit = str(previous.get("last_seen_commit", "") or "") or None
    owner, repo = parse_github_repo(source.url)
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
) -> dict[str, Any]:
    github = github or GitHubClient()
    sources = load_sources_catalog(sources_path)
    state = load_state(state_path)
    ensure_directory(incoming_root)

    results: list[CollectorResult] = []
    for source in sources:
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
    parser.add_argument("--state", type=Path, default=None)
    parser.add_argument("--incoming", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = args.root.resolve()
    sources_path = args.sources or (repo_root / "sources" / "sources.yaml")
    state_path = args.state or (repo_root / "collector" / "state.json")
    incoming_root = args.incoming or (repo_root / "incoming")
    summary = collect(
        repo_root=repo_root,
        sources_path=sources_path,
        state_path=state_path,
        incoming_root=incoming_root,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
