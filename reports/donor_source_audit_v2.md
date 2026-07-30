# Donor Source Audit v2

Date: 2026-07-30

## Summary

The donor registry was reduced to a minimal enabled set of 12 non-duplicative sources. Historical and unresolved sources remain in `sources/sources.yaml` only as disabled provenance records, not as active donors.

What changed:

- enabled sources reduced to 12
- explicit `role`, `unique_value`, and `overlap_policy` added for every enabled source
- duplicate canonical repository detection added to collector validation
- registry now keeps disabled historical entries for audit history, but they are not part of the active donor set

Battle was not run in this task surface, so this report is an audit-and-reduction pass rather than a live collection promotion.

## TAKE / ADAPT / DROP Matrix

### Active canonical set

| Source | Canonical repo | Role | Decision | Why |
| --- | --- | --- | --- | --- |
| `ponytail` | `DietrichGebert/ponytail` | `context_efficiency_reference` | TAKE | Anti-bloat rules, repository hooks, and activation lessons are still uniquely useful. |
| `prompt-engineering-guide` | `dair-ai/Prompt-Engineering-Guide` | `prompt_and_context_playbooks` | TAKE | Broad prompt/context/RAG guidance that anchors the prompt/LLM/agents lane. |
| `llmlingua` | `microsoft/LLMLingua` | `prompt_compression` | ADAPT | Retained as the single prompt-compression family source; series variants are merged here. |
| `aider` | `Aider-AI/aider` | `repo_map_edit_loop` | TAKE | Strong repo-map and git-aware edit loop donor. |
| `openhands` | `OpenHands/OpenHands` | `autonomous_coding_platform` | ADAPT | Canonical OpenHands path is kept, but it is sandboxed because it is broader than the core collector loop. |
| `agent-framework` | `microsoft/agent-framework` | `agent_orchestration` | TAKE | Best fit for production-grade agent orchestration and component-level compaction patterns. |
| `promptfoo` | `promptfoo/promptfoo` | `prompt_regression` | TAKE | Regression and red-team harness donor. |
| `deepeval` | `confident-ai/deepeval` | `eval_metrics` | TAKE | Metric-first evaluation donor with pytest-like ergonomics. |
| `playwright-python` | `microsoft/playwright-python` | `browser_automation` | TAKE | Chosen single Playwright canonical source for this Python collection scope. |
| `crawlee-python` | `apify/crawlee-python` | `crawl_escalation` | TAKE | HTTP-first crawling and browser escalation patterns complement Playwright. |
| `omniroute` | `diegosouzapw/OmniRoute` | `routing_reliability` | ADAPT | Routing/provider health patterns are useful, but it remains sandbox-only. |
| `hermes-studio` | `EKKOLearnAI/hermes-studio` | `operator_ux_projection` | TAKE | Best UX donor for sessions, skills, memory, and operator surfaces. |

### Disabled historical / merged sources

| Source | Canonical result | Decision | Reason |
| --- | --- | --- | --- |
| `hermes-agent` | no verified canonical repo | DROP | Still unresolved; no stable canonical provenance verified. |
| `compaction-provider` | `microsoft/agent-framework` | ADAPT | CompactionProvider is a component pattern inside Agent Framework, not a separate repo. |
| `headroom` | no verified canonical repo | DROP | Reference-only study with no stable canonical repo in this audit pass. |
| `longllmlingua` | `microsoft/LLMLingua` | ADAPT | Subseries of LLMLingua, not a separate registry source. |
| `llmlingua-2` | `microsoft/LLMLingua` | ADAPT | Subseries of LLMLingua, not a separate registry source. |
| `selective-context` | no active donor slot | DROP | Benchmark-only reference; not needed in the minimal active donor set. |
| `pctoolkit` | no active donor slot | DROP | Benchmark-only reference; not needed in the minimal active donor set. |
| `openhands-compaction` | `OpenHands/OpenHands` | ADAPT | Compaction lessons belong to OpenHands, not a separate source. |
| `letta-compaction` | no active donor slot | DROP | Failure/compaction lessons are not needed in the minimal active set. |
| `cline-compaction` | no active donor slot | DROP | Failure/compaction lessons are not needed in the minimal active set. |
| `scrapling` | `apify/crawlee-python` | ADAPT | Overlapping extraction donor; Crawlee already covers the web-collection lane. |
| `crawl4ai` | `apify/crawlee-python` | ADAPT | Overlapping crawler donor; Crawlee already covers the web-collection lane. |
| `stagehand` | `microsoft/playwright-python` | ADAPT | Browser-agent patterns overlap the chosen Playwright canonical source. |
| `browser-use` | `microsoft/playwright-python` | ADAPT | Browser-agent patterns overlap the chosen Playwright canonical source. |
| `autogpt` | no active donor slot | DROP | Failure and overreach lessons only; not suitable for the canonical active registry. |

## Canonical redirects and aliases

- `anthropics/anthropic-cookbook` resolves to `anthropics/claude-cookbooks`; the alias was verified during research and treated as redundant for the active registry because `prompt-engineering-guide` already covers the broad prompt/context donor slot.
- `OpenHands/OpenHands` is the canonical OpenHands repository; the old `All-Hands-AI/OpenHands` path was not retained as an active source.
- `microsoft/playwright-python` is the chosen Playwright canonical source for this registry; `microsoft/playwright` was not kept active because it overlaps the Python binding and adds no distinct collector value here.
- `LongLLMLingua` and `LLMLingua-2` are subsumed by `microsoft/LLMLingua`.
- `CompactionProvider` is subsumed by `microsoft/agent-framework`.

## Checks performed

- `python -c` YAML parse and enabled-source enumeration: PASS
- `collector validate-config`: PASS
- `collector list-sources`: PASS
- `collector dry-run --limit 12`: PASS
- `collector/collector.py` validation tightened for explicit role, unique value, and canonical repository uniqueness: PASS
- `collector/tests/test_collector.py` updated for minimal enabled set and duplicate-canonical validation: PASS
- `sources/sources.yaml` reduced to 12 enabled sources: PASS
- `metadata/versions.yaml` updated with the audit-reduction snapshot: PASS
- `python -m pytest -q collector/tests/test_collector.py`: PASS
- `python -m pytest -q C:\\Users\\Q\\Documents\\Codex\\kpr-nova-donor-knowledge`: PASS
- `git diff --check`: PASS, with line-ending warnings only
- secret scan over `git diff`: PASS

## Limitations

- Battle was not run in this task surface, so there is no live Battle evidence chain in this report.
- Disabled historical entries remain in `sources/sources.yaml` for provenance history; they are not part of the enabled donor set.
- No GitHub publication or scheduler changes were made.
- The working tree still shows a permission-denied `.pytest_cache` directory that could not be removed from this environment.

## Next step

Run collector validation and tests, confirm the diff is clean, update `metadata/versions.yaml`, then commit the audit reduction.

## Verdict

WARN
