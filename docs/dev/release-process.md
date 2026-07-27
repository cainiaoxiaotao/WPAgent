# 发布流程

本文记录 WPAgent 发布到 GitHub 前的整理流程。

## 发布前目标

发布前要确认三件事：

| 目标 | 说明 |
| --- | --- |
| 能安全公开 | 仓库中没有 API key、SSH 用户名、内网地址、真实运行数据。 |
| 能被别人运行 | README、配置模板、依赖和启动命令足够清楚。 |
| 能被持续维护 | CI 能自动检查基础问题，文档说明代码边界。 |

## 文件分类

发布前把文件分成四类：

| 类别 | 处理方式 |
| --- | --- |
| 源码和测试 | 提交。包括 `agent/`、`app/`、`frontend/src/`、`tests/`。 |
| 文档和模板 | 提交。包括 `README.md`、`docs/`、`config/user_config.yaml.example`。 |
| 运行数据 | 忽略。包括 `data/`、`outputs/`、`.wpagent_tmp/`、日志和模型输出。 |
| 真实配置 | 忽略。包括 `config/user_config.yaml` 和 `agent/config/user_config.yaml`。 |

## 推荐检查顺序

1. 查看工作区状态：

```bash
git status --short
```

2. 确认真实配置不会被提交：

```bash
git check-ignore -v config/user_config.yaml agent/config/user_config.yaml
```

3. 执行敏感信息扫描：

```bash
python scripts/check_no_secrets.py
```

4. 执行核心测试：

```bash
python -m pytest tests/test_runtime_skill_loading.py tests/test_runtime_dynamic_tools.py tests/test_runtime_lifecycle_scope.py tests/test_remote_command_policy_v4.py tests/test_config_version_lifecycle.py tests/test_conversation_records.py tests/test_main_cli.py -q
```

5. 构建前端：

```bash
cd frontend
npm run build
```

## 不应发布的内容

| 内容 | 原因 |
| --- | --- |
| `data/projects/` | 包含真实对话、日志和运行产物。 |
| `data/sources/` | 可能包含 ERA5、雷达、GIS 等大文件或私有数据。 |
| `outputs/` | 运行产物，不属于源码。 |
| `.wpagent_tmp/` | 临时目录。 |
| `docs/*-bk/` | 旧文档备份，可能包含过时路径或历史敏感信息。 |
| `config/user_config.yaml` | 真实 API key、SSH 和路径配置。 |

## GitHub CI

当前 CI 位于 [.github/workflows/ci.yml](../../.github/workflows/ci.yml)，包含：

| Job | 作用 |
| --- | --- |
| `Secret scan` | 运行轻量敏感信息扫描。 |
| `Python checks` | 编译核心模块并运行不依赖远程环境的测试。 |
| `Frontend build` | 安装前端依赖并构建。 |

CI 是最低门槛，不代表 WRF/PALM 真实远程流程已经可用。真实流程仍需要按 [运行手册](../runbooks/README.md) 做 smoke test。

## 发布前人工确认

发布前还需要人工确认：

| 项目 | 说明 |
| --- | --- |
| License | 当前默认 MIT，若后续有 GPL 依赖或机构要求，需要重新确认。 |
| README | 是否准确描述项目状态和限制。 |
| 配置模板 | 是否覆盖当前代码需要的关键字段。 |
| 测试范围 | CI 是否覆盖了当前最关键的 Runtime、Skill、Tool 和生命周期链路。 |
| Git 历史 | 如果历史提交过密钥，需要清理 Git 历史或重新建公开仓库。 |
