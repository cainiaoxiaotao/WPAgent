# 测试与验证

WPAgent 的测试需要覆盖三类问题：

| 类型 | 说明 |
| --- | --- |
| 单元行为 | 某个函数或工具是否按预期工作。 |
| Runtime 行为 | Skill、Tool、生命周期和上下文是否能串起来。 |
| 端到端流程 | WRF、WRF4PALM、PALM、优化等流程是否能跑通。 |

## 推荐测试顺序

修改代码后建议按风险从小到大测试：

1. 运行相关单元测试。
2. 运行 Runtime 动态加载测试。
3. 运行生命周期相关测试。
4. 用 CLI 做短流程 smoke test。
5. 用前端做一次 AgentRun 交互测试。
6. 必要时跑远程 WRF 或 PALM smoke test。

## 常用测试

| 测试 | 关注点 |
| --- | --- |
| `tests/test_runtime_skill_loading.py` | Skill 动态加载是否正常。 |
| `tests/test_runtime_dynamic_tools.py` | Tool group 动态暴露是否正常。 |
| `tests/test_runtime_lifecycle_scope.py` | Runtime 生命周期范围是否正确。 |
| `tests/test_config_version_lifecycle.py` | 配置版本和产物关系。 |
| `tests/test_wrf_namelist_tool_boundary.py` | WRF namelist 工具边界。 |
| `tests/test_palm_gis_projection.py` | PALM GIS 投影判断。 |
| `tests/test_runtime_managed_optimization.py` | 优化流程闭环。 |

## 文档测试

文档修改后至少检查：

| 检查 | 说明 |
| --- | --- |
| 前端排序 | `/api/docs` 返回顺序是否符合预期。 |
| 图片链接 | Markdown 图片是否存在。 |
| 相对链接 | 文档中的相对链接是否能解析。 |
| 敏感信息 | 不包含 API key、服务器地址、用户名。 |

## 远程流程测试

远程 WRF/PALM 流程很耗时，应优先使用 smoke test：

| 流程 | 建议 |
| --- | --- |
| WRF | 先跑短时段，确认 WPS、real.exe、wrf.exe 和下载闭环。 |
| WRF FDDA | 先确认雷达数据转换和同化参数合法。 |
| PALM | 先跑 5 分钟、60 秒输出间隔。 |
| 优化 | 先用已有结果做分析，再决定是否重跑。 |

## 失败时怎么判断

| 现象 | 优先检查 |
| --- | --- |
| 测试导入失败 | 文件移动后 import 路径是否更新。 |
| Runtime 卡住 | LLM 是否持续调用工具、上下文是否反复压缩。 |
| 前端没有日志 | AgentRun 事件流和 readable log 绑定。 |
| 软件运行失败 | 远程日志、namelist、输入文件是否匹配。 |
