# Release Zip Quickstart

This page is for users who receive WPAgent as a zip package instead of cloning the Git repository.

## 1. Unzip

Unzip the package to a normal workspace path, for example:

```text
D:\WPAgent
```

Avoid paths that require administrator permissions.

## 2. Install

Double-click:

```text
install.bat
```

The script creates `.venv`, installs Python dependencies, installs frontend dependencies, and creates `config\user_config.yaml` from `config\user_config.yaml.example` if it does not already exist.

## 3. Configure

Edit:

```text
config\user_config.yaml
```

Fill in your own LLM API key, SSH settings, remote WRF/PALM paths, and local data paths.

Do not share this file publicly.

## 4. Run CLI

Double-click:

```text
start_cli.bat
```

## 5. Run Web UI

Open two terminals, or double-click these scripts in two windows:

```text
start_server.bat
start_frontend.bat
```

Then open:

```text
http://127.0.0.1:5173
```

## Notes

- The zip package does not include real ERA5, radar, GIS, WRF output, PALM output, runtime logs, or private configuration.
- Real WRF/PALM simulations still require a correctly configured remote Linux environment.
- WPAgent is a research prototype. Review generated configuration files and simulation results before using them in formal research.

