from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "collector" / "collector.py"


def load_module():
    spec = importlib.util.spec_from_file_location("donor_collector", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def repo_sources_path() -> Path:
    return REPO_ROOT / "sources" / "sources.yaml"


def repo_policy_path() -> Path:
    return REPO_ROOT / "sources" / "filter_policy.yaml"


class FakeGitHubClient:
    def __init__(self, responses: dict[tuple[str, ...], dict[str, object] | Exception]):
        self.responses = responses
        self.calls: list[tuple[str, ...]] = []

    def _get(self, *key: str) -> dict[str, object]:
        self.calls.append(key)
        result = self.responses.get(key)
        if result is None:
            raise RuntimeError(f"missing response for {key}")
        if isinstance(result, Exception):
            raise result
        return result

    def repo_info(self, owner: str, repo: str) -> dict[str, object]:
        return self._get("repo_info", owner, repo)

    def latest_commit(self, owner: str, repo: str, branch: str) -> dict[str, object]:
        return self._get("latest_commit", owner, repo, branch)

    def commit(self, owner: str, repo: str, sha: str) -> dict[str, object]:
        return self._get("commit", owner, repo, sha)

    def compare(self, owner: str, repo: str, base: str, head: str) -> dict[str, object]:
        return self._get("compare", owner, repo, base, head)


class FlakyResponse:
    def __init__(self, payload: bytes):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self.payload


class CollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def _source(self, **overrides):
        base = {
            "source_id": "pony-test",
            "name": "Pony Test",
            "canonical_url": "https://github.com/example/pony-test",
            "category": "context_efficiency",
            "priority": 1,
            "description": "Test source",
            "update_strategy": "Review quarterly.",
            "enabled": True,
            "role": "test_reference",
            "unique_value": "test value",
            "overlap_policy": "primary",
            "canonical_status": "proven",
            "collection_status": "eligible",
            "source_type": "repository",
            "verdict_hint": "TAKE_AS_DONOR",
            "trust_tier": "T1",
            "project_id": "pony-test",
            "expected_donor_value": "test value",
            "collection_reason": "test reason",
            "upstream_ref": "repository_metadata",
            "topic_tags": ("context_efficiency",),
            "collect": ("repository_metadata", "readme"),
            "allowed_tiers": ("T0", "T1", "T2", "T3", "T4"),
            "filters": {},
            "license_status": "unknown",
        }
        base.update(overrides)
        return self.mod.SourceSpec(**base)

    def _temp_registry(self, sources: list[dict[str, object]]) -> tuple[Path, Path]:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        temp_root = Path(temp_dir.name)
        (temp_root / "sources").mkdir(parents=True, exist_ok=True)
        (temp_root / "sources" / "sources.yaml").write_text(
            yaml.safe_dump(
                {
                    "registry_version": 1,
                    "generated_at": "2026-07-30T00:00:00Z",
                    "sources": sources,
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        (temp_root / "sources" / "filter_policy.yaml").write_text(
            repo_policy_path().read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        return temp_root, temp_root / "sources" / "sources.yaml"

    def test_registry_loads_successfully(self) -> None:
        sources = self.mod.load_source_registry(repo_sources_path())
        self.assertGreaterEqual(len(sources), 12)
        self.assertEqual(
            [source.source_id for source in sources[:8]],
            [
                "ponytail",
                "prompt-engineering-guide",
                "llmlingua",
                "aider",
                "openhands",
                "agent-framework",
                "promptfoo",
                "deepeval",
            ],
        )
        self.assertEqual(sources[0].repo, "DietrichGebert/ponytail")
        self.assertEqual(sources[7].repo, "confident-ai/deepeval")

    def test_enabled_registry_is_minimal_and_role_explicit(self) -> None:
        sources = self.mod.load_source_registry(repo_sources_path())
        enabled_sources = [source for source in sources if source.enabled]
        self.assertEqual(
            [source.source_id for source in enabled_sources],
            [
                "ponytail",
                "prompt-engineering-guide",
                "llmlingua",
                "aider",
                "openhands",
                "agent-framework",
                "promptfoo",
                "deepeval",
                "playwright-python",
                "crawlee-python",
                "omniroute",
                "hermes-studio",
            ],
        )
        for source in enabled_sources:
            self.assertTrue(source.role)
            self.assertNotEqual(source.role, "KEEP_REFERENCE")
            self.assertTrue(source.unique_value)

    def test_duplicate_canonical_urls_fail_validation(self) -> None:
        temp_root, sources_path = self._temp_registry(
            [
                {
                    "id": "dup-a",
                    "name": "Dup A",
                    "repository": "https://github.com/example/shared",
                    "enabled": True,
                    "role": "test_reference",
                    "unique_value": "first",
                    "overlap_policy": "primary",
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "dup-a",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                },
                {
                    "id": "dup-b",
                    "name": "Dup B",
                    "repository": "https://github.com/example/shared",
                    "enabled": True,
                    "role": "test_reference",
                    "unique_value": "second",
                    "overlap_policy": "primary",
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 2,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "dup-b",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                },
            ]
        )
        policy = self.mod.load_filter_policy(repo_policy_path())
        sources = self.mod.load_source_registry(sources_path)
        validation = self.mod.validate_registry(sources, policy)
        self.assertFalse(validation.ok)
        self.assertIn("dup-a", validation.invalid_sources)
        self.assertIn("dup-b", validation.invalid_sources)

    def test_duplicate_source_ids_fail(self) -> None:
        temp_root, sources_path = self._temp_registry(
            [
                {
                    "id": "dupe",
                    "name": "Dupe 1",
                    "repository": "https://github.com/example/dupe-one",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "dupe",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                },
                {
                    "id": "dupe",
                    "name": "Dupe 2",
                    "repository": "https://github.com/example/dupe-two",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 2,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "dupe",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                },
            ]
        )
        with self.assertRaises(self.mod.RegistryError):
            self.mod.load_source_registry(sources_path)

    def test_malformed_canonical_url_fails(self) -> None:
        _, sources_path = self._temp_registry(
            [
                {
                    "id": "bad-url",
                    "name": "Bad URL",
                    "repository": "https://example.com/not-github",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "bad-url",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                }
            ]
        )
        with self.assertRaises(self.mod.RegistryError):
            self.mod.load_source_registry(sources_path)

    def test_non_github_repository_not_preferred(self) -> None:
        _, sources_path = self._temp_registry(
            [
                {
                    "id": "forked",
                    "name": "Forked",
                    "repository": "https://gitlab.com/example/project",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "forked",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                }
            ]
        )
        with self.assertRaises(self.mod.RegistryError):
            self.mod.load_source_registry(sources_path)

    def test_disabled_source_is_skipped(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        source = self._source(enabled=False)
        decision = self.mod.classify_source(source, policy=policy)
        self.assertEqual(decision.collection_status, "skipped")
        self.assertEqual(decision.route, "WATCH")
        self.assertIn("source disabled", decision.rejection_reason)

    def test_trust_tier_routing_works(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        source = self._source(trust_tier="T4", allowed_tiers=("T0", "T1", "T2"), collection_status="eligible")
        decision = self.mod.classify_source(source, policy=policy)
        self.assertEqual(decision.route, "QUARANTINE")
        self.assertIn("trust tier T4", decision.rejection_reason)

    def test_denylisted_path_and_content_are_excluded(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        path_result = self.mod.filter_content(
            path="node_modules/pkg/index.js",
            content="safe content",
            policy=policy,
        )
        content_result = self.mod.filter_content(
            path="docs/readme.md",
            content="x-goog-api-key=abcdefghijklmnopqrstuvwxyz123456",
            policy=policy,
        )
        self.assertEqual(path_result["route"], "QUARANTINE")
        self.assertIn("protected path", path_result["rejection_reason"])
        self.assertEqual(content_result["route"], "QUARANTINE")
        self.assertIn("protected content", content_result["rejection_reason"])

    def test_secret_like_material_is_quarantined(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        result = self.mod.filter_content(
            path="docs/notes.md",
            content="x-goog-api-key=SECRET-DO-NOT-LEAK",
            policy=policy,
        )
        self.assertEqual(result["route"], "QUARANTINE")
        self.assertTrue(result["redacted"])

    def test_exact_duplicate_content_dedupes_by_normalized_hash(self) -> None:
        shared_hash = self.mod.normalized_content_hash("same content")
        payloads = [
            {
                "source_id": "one",
                "canonical_url": "https://github.com/example/one",
                "content_hash": shared_hash,
                "upstream_ref": "ref-one",
            },
            {
                "source_id": "two",
                "canonical_url": "https://github.com/example/two",
                "content_hash": shared_hash,
                "upstream_ref": "ref-two",
            },
        ]
        deduped = self.mod.deduplicate_payloads(payloads)
        self.assertEqual(len(deduped), 1)
        self.assertCountEqual(deduped[0]["upstream_refs"], ["ref-one", "ref-two"])
        self.assertCountEqual(deduped[0]["provenance_urls"], ["https://github.com/example/one", "https://github.com/example/two"])

    def test_license_unknown_quarantines(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        result = self.mod.filter_content(
            path="docs/license.md",
            content="plain text",
            policy=policy,
            license_status="unknown",
            trust_tier="T1",
        )
        self.assertEqual(result["route"], "QUARANTINE")
        self.assertIn("license unknown", result["rejection_reason"])

    def test_reject_project_cannot_become_core_candidate(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        source = self._source(verdict_hint="REJECT", trust_tier="T4")
        decision = self.mod.classify_source(source, policy=policy, gemini_hint="TAKE")
        self.assertEqual(decision.route, "REJECT")

    def test_gemini_output_cannot_override_hard_policy(self) -> None:
        policy = self.mod.load_filter_policy(repo_policy_path())
        source = self._source(verdict_hint="REJECT")
        decision = self.mod.classify_source(source, policy=policy, gemini_hint="TAKE_AS_DONOR")
        self.assertEqual(decision.route, "REJECT")

    def test_http_failure_gives_controlled_per_source_error(self) -> None:
        temp_root, sources_path = self._temp_registry(
            [
                {
                    "id": "eligible",
                    "name": "Eligible Source",
                    "repository": "https://github.com/example/eligible",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "eligible",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                }
            ]
        )
        state_path = temp_root / "collector" / "state.json"
        incoming_root = temp_root / "incoming"
        client = FakeGitHubClient({("repo_info", "example", "eligible"): RuntimeError("boom")})
        summary = self.mod.collect(
            repo_root=temp_root,
            sources_path=sources_path,
            state_path=state_path,
            incoming_root=incoming_root,
            github=client,
        )
        self.assertEqual(summary["results"][0]["status"], "error")
        self.assertTrue(state_path.is_file())
        self.assertEqual(summary["results"][0]["error"], "boom")

    def test_timeout_retry_limits_are_bounded(self) -> None:
        calls = {"count": 0}

        def opener(request, timeout):
            calls["count"] += 1
            if calls["count"] == 1:
                raise TimeoutError("timed out")
            return FlakyResponse(b'{"ok": true}')

        client = self.mod.GitHubClient(timeout_seconds=1, max_retries=1, retry_delay_seconds=0, opener=opener)
        payload = client._get_json("https://api.github.com/repos/example/eligible")
        self.assertEqual(payload["ok"], True)
        self.assertEqual(calls["count"], 2)

    def test_cli_validate_list_and_dry_run(self) -> None:
        temp_root, sources_path = self._temp_registry(
            [
                {
                    "id": "cli-one",
                    "name": "CLI One",
                    "repository": "https://github.com/example/cli-one",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "cli-one",
                    "role": "test_reference",
                    "unique_value": "value one",
                    "overlap_policy": "primary",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                },
                {
                    "id": "cli-two",
                    "name": "CLI Two",
                    "repository": "https://github.com/example/cli-two",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "blocked",
                    "category": "context_efficiency",
                    "priority": 2,
                    "source_type": "study",
                    "verdict_hint": "WATCH",
                    "trust_tier": "T3",
                    "project_id": "cli-two",
                    "role": "test_reference",
                    "unique_value": "value two",
                    "overlap_policy": "reference_only",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "chat_reference_only",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["docs"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1", "T2", "T3", "T4"]},
                },
            ]
        )
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = self.mod.main(["--root", str(temp_root), "validate-config"])
        self.assertEqual(exit_code, 0)
        validate_payload = json.loads(buffer.getvalue())
        self.assertEqual(validate_payload["status"], "ok")
        self.assertEqual(validate_payload["sources_total"], 2)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = self.mod.main(["--root", str(temp_root), "list-sources"])
        self.assertEqual(exit_code, 0)
        list_payload = json.loads(buffer.getvalue())
        self.assertEqual(list_payload["count"], 2)
        self.assertEqual(list_payload["sources"][0]["id"], "cli-one")

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = self.mod.main(["--root", str(temp_root), "dry-run", "--limit", "8"])
        self.assertEqual(exit_code, 0)
        dry_run_payload = json.loads(buffer.getvalue())
        self.assertEqual(dry_run_payload["github_writes_observed"], 0)
        self.assertEqual(dry_run_payload["selected_count"], 2)
        self.assertEqual(dry_run_payload["results"][1]["collection_status"], "blocked")

    def test_repository_does_not_ingest_itself(self) -> None:
        temp_root, sources_path = self._temp_registry(
            [
                {
                    "id": "kpr-nova-donor-knowledge",
                    "name": "Self Ingest",
                    "repository": "https://github.com/Q/kpr-nova-donor-knowledge",
                    "enabled": True,
                    "canonical_status": "proven",
                    "collection_status": "eligible",
                    "category": "context_efficiency",
                    "priority": 1,
                    "source_type": "repository",
                    "verdict_hint": "TAKE_AS_DONOR",
                    "trust_tier": "T1",
                    "project_id": "kpr-nova-donor-knowledge",
                    "role": "test_reference",
                    "unique_value": "self ingest guard",
                    "overlap_policy": "primary",
                    "expected_donor_value": "value",
                    "collection_reason": "reason",
                    "upstream_ref": "repository_metadata",
                    "topic_tags": ["context_efficiency"],
                    "collect": ["readme"],
                    "trust_policy": {"allowed_tiers": ["T0", "T1"]},
                }
            ]
        )
        policy = self.mod.load_filter_policy(repo_policy_path())
        sources = self.mod.load_source_registry(sources_path)
        validation = self.mod.validate_registry(sources, policy)
        self.assertFalse(validation.ok)
        self.assertIn("kpr-nova-donor-knowledge", validation.invalid_sources)


if __name__ == "__main__":
    unittest.main()
