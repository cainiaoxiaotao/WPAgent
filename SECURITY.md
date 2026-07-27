# Security Policy

WPAgent can access LLM APIs, local files, remote SSH servers, and scientific model outputs. Treat it as an automation system with real side effects.

## Supported Versions

WPAgent is currently in active research development. Security fixes should target the latest main branch unless a maintained release branch exists.

## Reporting a Vulnerability

Please report security issues privately to the project maintainer. Do not open a public issue for:

- leaked API keys
- SSH credential exposure
- unsafe remote command execution
- path traversal vulnerabilities
- unintended data exfiltration
- private simulation data exposure

If this repository is hosted under an organization, use that organization’s private security advisory process.

## Secrets

Never commit:

- `config/user_config.yaml`
- `.env` files
- API keys
- Tavily or other search provider keys
- SSH credentials
- private server addresses
- private data paths

Use `config/user_config.yaml.example` as the public template.

## Remote Execution

WPAgent includes SSH tools. Remote execution should be limited by:

- configured allowed paths
- command allowlists and blocklists
- SSH user permissions
- model run directories scoped to the current project

Do not run WPAgent with a highly privileged SSH user.

## Data Safety

Large simulation data and scientific datasets should not be committed to Git. Use external storage, artifact stores, or local ignored directories.
