# 贡献指南

## 概述

WPAgent 处于开发阶段。本文档说明如何参与开发、代码规范和工作流程。

---

## 开发流程

### 分支策略

```
main          ← 稳定版本
  ├── feat/*  ← 新功能
  ├── fix/*   ← 缺陷修复
  └── doc/*   ← 文档更新
```

### 提交规范

提交信息格式：

```
<类型>: <简短描述>

<详细说明（可选）>
```

类型前缀：

| 前缀 | 含义 |
|------|------|
| `feat` | 新功能 |
| `fix` | 缺陷修复 |
| `docs` | 文档变更 |
| `refactor` | 重构 |
| `test` | 测试 |

示例：

```
feat: 新增 PALMPY 预处理工具

- 支持 DEM 和土地利用数据上传
- 自动生成 PALMPY JSON 配置
- 结果下载与归档
```

---

## 代码规范

### Python

- 目标版本：Python 3.10+（推荐 3.12）
- 用 `from __future__ import annotations` 启用延迟注解求值
- 类型注解：所有公共函数必须有类型注解
- import 顺序：标准库 → 第三方 → 本地（每组间空行）
- 错误处理：使用 `ServiceResult` 统一封装，不直接抛异常

### TypeScript / React

- 使用 TypeScript strict 模式
- 组件用函数式组件 + Hooks
- 状态管理统一在 store 中，不分散在组件内
- CSS 使用 Tailwind 类名，不写自定义 CSS 文件

---

## 文档同步规则

每次提交前检查是否需要更新文档。变更范围与对应文档的对照表见 CLAUDE.md。

### 文档同步检查

```bash
python scripts/check_doc_sync.py
```

自动检测：

1. 比较当前分支与目标分支的文件变更
2. 对照 CLAUDE.md 中的映射表检查是否有文档需要更新
3. 如果检测到遗漏，输出警告

### 新功能需添加的文档

| 新增内容 | 需更新文档 |
|---------|-----------|
| 新工具函数 | `agent-core.md`（工具清单）+ `app-layer.md`（功能描述） |
| 新 Provider | `agent-core.md`（Provider 表格） |
| 新配置项 | `configuration.md` |
| 新知识库目录 | `knowledge-base.md` |
| 新前端组件 | `frontend.md` |

---

## 目录约定

```
agent/tools/*.py      ← Tool 定义（JSON Schema + 函数引用）
app/functions/*.py    ← 工具函数实现（与 AI 框架解耦）
知识库 knowledge/*/   ← 纯 Markdown，不引入向量数据库
SSH 操作              ← 必须通过 SshSkillClient，不直接用 raw SSH
```

---

## 审查要点

代码审查时关注以下方面：

1. **SSH 操作** — 是否通过 `SshSkillClient`？禁止直接使用 `paramiko` 或 raw SSH 命令
2. **错误处理** — 工具函数用 `ServiceResult` 封装，main loop 用 `try/except`
3. **Plan 合规** — 新工具是否需要在 `_ALWAYS_ALLOWED_TOOLS` 白名单中？
4. **知识库** — 是否在决策前查阅了相关知识？
5. **文档同步** — 代码变更是否更新了对应文档？
