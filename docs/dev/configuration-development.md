# 配置开发

WPAgent 的配置主要来自 [config/user_config.yaml](../../config/user_config.yaml) 和 [config/system_prompt.md](../../config/system_prompt.md)。

## user_config.yaml

`user_config.yaml` 存放用户环境相关配置，例如：

| 配置类型 | 说明 |
| --- | --- |
| LLM provider | 模型、base URL、API key。 |
| SSH | 远程地址、用户名、项目目录。 |
| 路径 | 本地数据目录、远程工作目录。 |
| 下载服务 | ERA5、Tavily 等外部服务配置。 |

开发时不要把具体服务器地址、用户名、密钥写入文档或代码默认值。

## system_prompt.md

`system_prompt.md` 是 WPAgent 的全局行为约束。

它适合放：

| 内容 | 说明 |
| --- | --- |
| Agent 身份 | WPAgent 是什么。 |
| 总体运行原则 | 动态加载 Skill、强制失败路由、生命周期意识。 |
| Skill 清单 | 让 LLM 知道有哪些 Skill 可以加载。 |
| 全局禁忌 | 不编造路径、不绕过生命周期、不跳过用户目标。 |

它不适合放：

| 内容 | 应放位置 |
| --- | --- |
| WRF namelist 细节 | `wrf-namelist-generation` Skill。 |
| PALM 配置细节 | `palm-namelist-generation` Skill。 |
| FDDA 流程 | `simulation-planning` 或相关 reference。 |
| 优化算法细节 | `simulation-optimization` Skill。 |
| 失败诊断细节 | `recovery-management` Skill。 |

## 配置开发原则

| 原则 | 说明 |
| --- | --- |
| 用户环境放配置 | 不要把本地路径和远程服务器写死到代码里。 |
| 科学策略放 Skill | 不要把可变策略固化在全局系统提示词。 |
| 确定性规则放代码 | 路径安全、命令白名单、JSON schema 等应由代码兜底。 |
| 敏感信息不入库 | API key 和密码只在用户配置中保存。 |

## 常见问题

| 问题 | 处理方向 |
| --- | --- |
| LLM 杜撰配置路径 | 在 Skill 或系统提示词中明确配置路径。 |
| SSH 使用了错误用户 | 工具应统一读取 `user_config.yaml`，不要让 LLM 自己传 alias。 |
| 远程路径混乱 | 所有远程操作应限制在用户配置允许的路径下。 |
| 临时文件跑到系统目录 | 默认临时目录应位于项目目录内。 |
