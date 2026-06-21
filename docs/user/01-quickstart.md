# 快速入门

> 5 分钟内让 WPAgent 跑起来。

---

## 前置条件

- Python 3.10+
- AI API Key（DeepSeek / OpenAI / Anthropic）
- （可选）SSH 访问远程 WRF 服务器

## 安装

```bash
# 1. 创建虚拟环境
python -m venv venv

# Windows
venv\Scripts\activate
# Linux / Mac
source venv/bin/activate

# 2. 安装依赖
pip install -r requirements.txt

# 3. 配置 API Key
# 编辑 config/user_config.yaml，填入 API Key
# 或设置环境变量：
#   set ANTHROPIC_API_KEY=sk-...
#   set OPENAI_API_KEY=sk-...
```

## 运行

```bash
python main.py
```

预期看到：

```
╔══════════════════════════════════════════╗
║      WPAgent — WRF/PALM 模拟智能体     ║
╚══════════════════════════════════════════╝

> _
```

在 `>` 提示符下输入你的需求：

```
> 你好
```

Agent 应能正常响应问答。

## 第一个模拟任务

```
> 成都区域 4层嵌套 WRF 模拟，中心 30.5°N 104.0°E，
  最内层 1km 分辨率，模拟 2025-01-08 00:00 开始，跑 3 小时
```

Agent 会自动：
1. 解析需求 → 创建计划
2. 检查远程环境
3. 查询知识库获取最佳参数
4. 生成 namelist 配置
5. 执行 WPS + WRF
6. 提取结果指标
7. 验证结果
8. 生成图表

## 下一步

- [CLI 使用指南](02-cli-usage.md) — 命令行选项详解
- [典型场景](04-scenarios.md) — 更多使用场景
- [配置参考](06-config-reference.md) — 所有配置项说明
