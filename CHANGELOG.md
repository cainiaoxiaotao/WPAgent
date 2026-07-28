# Changelog

All notable changes to WPAgent should be documented in this file.

The format is inspired by Keep a Changelog, and this project currently uses semantic versioning informally.

## [4.0.1] - 2026-07-28

### Changed

- Expanded first-run documentation for LLM API, Web search, ERA5 CDS API, SSH, WRF/PALM paths, and local data directories.
- Unified Web search configuration around `web.search_api_key`.
- Updated the public `user_config.yaml.example` with WRF geog, PALM, PALMPY, WRF4PALM, and data path fields.

### Fixed

- Added missing runtime dependencies for SSH and ERA5 downloads: `paramiko` and `cdsapi`.
- Clarified that local private FTP helpers and runtime data are not part of the public release package.

## [4.0.0] - 2026-07-27

### Added

- Runtime-driven WRF/PALM agent workflow.
- Dynamic Skill loading and tool group exposure.
- Project, Conversation, SimulationCase, WorkflowStep, SoftwareRun, ConfigVersion, Artifact, AgentRun, and Trace lifecycle models.
- WRF, PALM, PALMPY, WRF4PALM, validation, reporting, optimization, recovery, and experience-management Skills.
- Frontend document viewer.
- User, design, runbook, and developer documentation.
- Public configuration template.

### Changed

- Reworked the old job/session-centered flow into the new lifecycle-centered flow.
- Reorganized tools into tool group directories.
- Split Runtime logic into `agent/runtime_core/`.

### Notes

- This release is a research prototype and may require project-specific WRF/PALM environment setup.
