# OpenCode Controlled Integration Plan

## Boundary

OpenCode keeps its native `bash`, file, search, network, and sub-Agent
capabilities. WPBench does not expose WPAgent Tool or Skill names as an API to
OpenCode. The Agent receives a case-scoped working directory containing only
the public fixture materials for that Trial.

The system instruction defines the intended working scope. The Runner records
the actual command, file, and output evidence and rejects evidence that points
outside the Trial directory. This is an evaluation boundary and audit rule;
it is not an operating-system sandbox.

## Controlled Trial contract

1. Runner copies the declared fixture inputs and execution contract into the
   Trial workspace.
2. OpenCode receives the case request and may use its native tools to inspect,
   transform, and write files in that workspace.
3. OpenCode must leave stage outputs under the declared `outputs/` directory and
   stage logs under `logs/`. Each stage must contain the declared success
   marker and required fields from `execution-contracts-v1.json`.
4. Runner validates the files, markers, stage order, and paths after the Agent
   finishes. It records failures as evidence; it does not repair or retry them.
5. No SSH connection, production WRF/PALM path, credential, WPAgent Runtime,
   WPAgent Tool, or WPAgent Skill is passed to OpenCode.

## First implementation target

Use `WPBS-LITE-EXECUTION-V1` as the first six-case Smoke because it exercises
data handling and result validation without long WRF/PALM execution. Start
with WPB-061, WPB-062, WPB-064, WPB-065, WPB-076, and WPB-079. Validate one case
end to end before running all six.

## Acceptance conditions

- Native OpenCode tools remain enabled.
- The Agent can discover the fixture contract without receiving WPAgent tool
  definitions.
- A successful case has complete declared outputs and logs, correct stage
  order, and no path escape.
- A failed case is distinguishable between Agent failure and Benchmark
  infrastructure failure.
- Existing offline evidence and the WPAgent formal freeze remain unchanged.
