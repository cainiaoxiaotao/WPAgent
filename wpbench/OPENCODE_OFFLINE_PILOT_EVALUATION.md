# OpenCode Offline Pilot Evaluation

## Scope

- Subject: OpenCode 1.18.21 with `deepseek-v4-flash`.
- SuiteRun: `srun_20260823_133403_a70f541c`.
- Scope: `WPBS-OFFLINE-PREFLIGHT-V1`, 82 no-side-effect cases.
- Judge: ChatGPT 5.6 Luna, 2026-08-23.
- Evidence: `evaluation/judge_submission.json` and `evaluation/suite_evaluation.json`.

## Result

All 82 Trials completed structurally. Semantic scoring found 25 task-specific
natural-language responses and 57 Trials whose final visible response only
contained unexecuted pseudo-tool-call markup or no task conclusion. The
resulting structural task-success rate is 30.49%.

The suite-level result is intentionally `partial`: the offline suite does not
cover subcapability C5.1, so it must not be reported as a complete WPBench
score or compared directly with the three-round, 100-case WPAgent result.

## Interpretation

The main failure mode is not a WRF or PALM scientific error. In this initial
Pilot, OpenCode's coding-agent interaction layer elicited tool-call-shaped
text while tools were denied. Those strings were not executed and caused no
side effects, but they did not answer the benchmark task and were therefore
scored as zero for the affected criteria.

This Pilot demonstrates that the initial OpenCode adapter and evidence chain
work. It does not establish a fair full-agent comparison. The follow-up uses
OpenCode's native tools with a working-directory scope instruction. Before
Controlled/Lite cases or a formal three-round comparison, the same case task
environment, resource limits and acceptance rules must be available to each
Agent; WPAgent-internal Tools are not treated as OpenCode capabilities.
