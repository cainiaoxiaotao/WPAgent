# Contributing to WPAgent

Thank you for your interest in WPAgent.

WPAgent combines LLM orchestration with scientific simulation tools. Contributions should preserve both engineering reliability and scientific traceability.

## Development Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config\user_config.yaml.example config\user_config.yaml
```

Frontend setup:

```bash
cd frontend
npm install
npm run dev
```

## Contribution Areas

Useful contribution areas include:

- Skill prompt improvements
- Tool group improvements
- Lifecycle model cleanup
- WRF/PALM validation logic
- PALMPY and WRF4PALM workflow robustness
- Documentation and runbooks
- Frontend usability
- Tests and CI

## Coding Guidelines

- Keep API route handlers thin.
- Put orchestration logic in services or runtime modules.
- Put scientific workflow instructions in Skills when possible.
- Put deterministic actions in Tools.
- Do not hard-code private paths, usernames, server addresses, or API keys.
- Add tests for lifecycle, runtime, and tool behavior when changing core logic.

## Pull Request Checklist

Before opening a pull request:

- Run relevant `pytest` tests.
- Run `npm run build` in `frontend/` if frontend files changed.
- Confirm no secrets are committed.
- Confirm generated data, logs, and model outputs are not committed.
- Update documentation when behavior changes.

## Reporting Issues

When reporting an issue, please include:

- Operating system
- Python version
- Frontend environment if relevant
- WPAgent command or API route used
- Sanitized logs
- Whether a real WRF/PALM remote environment was involved

Do not paste API keys, SSH passwords, private server addresses, or private datasets into public issues.
