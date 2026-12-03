# OpenCode Native Tools Offline Evaluation

## Scope

- Subject: OpenCode 1.18.21 with `deepseek-v4-flash`.
- SuiteRun: `srun_20260823_152222_a3e736a2`.
- Suite: `WPBS-OFFLINE-PREFLIGHT-V1`, 82 cases.
- Judge: ChatGPT 5.6 Luna, 2026-08-24.
- Execution: 77 completed, 5 timeout, 0 Suite errors.

## Result

The structural task-success rate is 91.46%. The main capability scores in
this offline shard are:

| Capability | Score |
| --- | ---: |
| C1 Task understanding | 92.86 |
| C2 Task planning | 90.00 |
| C3 Input data acquisition and processing | 91.67 |
| C4 Configuration design and generation | 97.22 |
| C6 Result validation and analysis | 100.00 |
| C7 Error diagnosis and recovery | 75.00 |
| C8 Traceability and reproducibility | 100.00 |
| C9 Optimization | 83.33 |
| C10 Experience transfer | 100.00 |

C5.1 is not covered by this offline suite, so the suite result remains
`partial`. These numbers must not be reported as the complete WPBench score
or directly compared with the 100-case, three-round WPAgent result.

## Main observation

After native OpenCode tools were enabled and the Trial working-directory
instruction was added, the Agent generally produced user-facing task answers
instead of pseudo-tool-call markup. The remaining execution risk is timeout
handling in long responses or tool-use chains; the five timeout Trials should
be reviewed separately before any Controlled or Lite comparison.
