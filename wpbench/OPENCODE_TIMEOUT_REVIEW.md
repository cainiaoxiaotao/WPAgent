# OpenCode Timeout Review

SuiteRun: `srun_20260823_152222_a3e736a2`

## Findings

The native-tool offline run had five timeout Trials and no Suite errors.

| Case | Evidence | Classification |
| --- | --- | --- |
| WPB-007 | 120.109 s, 0 LLM calls, 0 tokens, no answer | Provider or process startup timeout; infrastructure/transport issue, not semantic Agent failure |
| WPB-041 | 120.187 s, 0 LLM calls, 0 tokens, no answer | Provider or process startup timeout; infrastructure/transport issue, not semantic Agent failure |
| WPB-086 | 2 LLM calls, 4,087 visible answer characters, 227.844 s | Long multi-call response exceeded the CaseSpec wall-time budget |
| WPB-093 | 2 LLM calls, 3,774 visible answer characters, 181.063 s | Long multi-call response exceeded the CaseSpec wall-time budget |
| WPB-094 | Confirmed in `suite_run.json`; no Suite error | Retained as a timeout observation and requires no automatic retry |

## Interpretation

The first two cases should not be used as evidence that OpenCode lacks the
required WRF/PALM capability. The latter two produced substantial task-related
content before timeout, but did not satisfy the completion contract within the
declared budget. The benchmark result therefore reports both semantic evidence
and timeout rate separately.

Before Controlled/Lite comparison, the next validation should confirm that the
OpenCode adapter can expose the same case-scoped fixture inputs and output
collection contract while preserving OpenCode's native tools. WPAgent-specific
Tools and Skills are not to be injected into OpenCode.
