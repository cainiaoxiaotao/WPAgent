# 测试指南

## 概述

WPAgent 使用 pytest 覆盖核心确定性逻辑，并保留 Mock 集成测试和真实环境 E2E 验证。

---

## 当前状态

当前自动化测试优先覆盖：

1. 结构化 Trace 的写入、脱敏和查询
2. namelist 参数来源记录
3. 候选评测、发布门控、版本回滚
4. 成功 Trace 的候选提炼和失败质量门拦截
5. `generate_namelist` 的参数溯源产物
6. 后台 Job 的事件重放、单任务并发限制和显式取消

---

## 推荐测试分层

### 第 1 层：单元测试

对无外部依赖的工具函数编写单元测试：

```python
# tests/test_requirement.py 示例
def test_wrf_requirement_check():
    req = WrfRequirement(domains_required=[1, 2, 3])
    domains = {"d01": {"readable": True}, "d02": {"readable": True}}
    result = req.check(domains)
    assert result["passed"] is False  # d03 缺失
    assert "d03" in result["missing"]
```

应优先覆盖的文件：

| 文件 | 测试重点 |
|------|---------|
| `app/functions/requirement.py` | 各 check 方法的边界条件 |
| `app/functions/guard_check.py` | 各类错误的检测逻辑 |
| `app/functions/error_analyzer.py` | 错误分类和修复建议 |
| `app/functions/validate_namelist.py` | 参数校验规则 |
| `app/functions/validate_wrf.py` | wrfout 可读性验证 |

### 第 2 层：Mock 集成测试

使用 mock 模式测试工具调用链，不连接远程服务器：

```python
# tests/test_mock_wrf.py 示例
def test_mock_wrf_flow():
    result = provider_wrf("test_case", mode="mock")
    assert result.is_success
```

### 第 3 层：E2E 测试

需要真实远程服务器连接，覆盖完整 WRF/PALM 流程。适合在部署前手动执行。

### 第 4 层：Agent 行为测试

验证 AI 大脑在给定输入下是否做出预期决策。通过模拟 tool calling 循环中的关键分支进行测试。

---

## 测试工具

### Mock 模式

`provider_wrf` 和 `provider_palm` 支持 `mode="mock"` 参数，返回预制结果而非实际执行：

```python
result = provider_wrf("test_case", mode="mock")
# 返回模拟的成功结果，含预设的 wrfout 路径
```

### SSH 测试

测试 SshSkillClient 时，使用不存在的别名验证错误处理：

```python
client = SshSkillClient()
try:
    client.connect_with_alias("non-existent-host")
except Exception as e:
    assert "连接失败" in str(e)
```

---

## 运行测试

```bash
# 运行所有测试
pytest tests/

# 运行特定测试
pytest tests/test_requirement.py -v

# 跳过需要远程连接的测试
pytest tests/ -m "not remote"
```

前端验证：

```bash
cd frontend
npm run build
npm run lint
```

候选评测数据集位于 `evals/datasets/namelist_regression.json`。修改参数 Skill、匹配规则或 namelist 校验逻辑时，应同步扩充该数据集。
