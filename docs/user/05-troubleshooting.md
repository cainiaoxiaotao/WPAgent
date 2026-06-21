# 故障排除

---

## 启动问题

### 启动后没有反应

**可能原因**：AI API 配置不正确。

**解决**：
```bash
# 检查配置文件
cat config/user_config.yaml

# 确认 API Key 已设置
# 或者在环境变量中设置
set ANTHROPIC_API_KEY=sk-...
set OPENAI_API_KEY=sk-...
```

### pip install 失败

**Windows 下 netCDF4 编译失败**：
从 https://www.lfd.uci.edu/~gohlke/pythonlibs/ 下载预编译 whl，然后：
```bash
pip install netCDF4‑1.6.*.whl
```

---

## 连接问题

### SSH 连接失败

```
[ERROR] SSH 连接失败
```

**排查步骤**：

1. 确认 SSH 配置正确：
```bash
# 检查 wrf-server 别名配置
cat ~/.ssh/config

# 测试连接
ssh wrf-server
```

2. 确认远程服务器可达：
```bash
ping 10.130.2.13
```

3. 如果只有特定工具需要远程服务器，可以用 `check_remote_env` 先验证

### AI API 调用失败

**可能原因**：
- API Key 无效或过期
- `base_url` 配置错误
- 网络无法访问 API 端点

**排查**：
```bash
# 确认配置
python -c "import yaml; c=yaml.safe_load(open('config/user_config.yaml')); print(c['ai'])"
```

---

## 运行问题

### WRF 崩溃

系统会自动诊断常见错误：

| 错误特征 | 自动诊断 | 自动修复 |
|---------|---------|---------|
| CFL 不稳定 | 检测到 "cfl/blow" 关键词 | 建议减小 time_step |
| MPI 错误 | 检测到 "mpi_abort" | 建议检查进程数 |
| NaN | 检测到 "nan/overflow" | 建议检查物理方案 |
| 段错误 | 检测到 "segmentation fault" | 建议检查内存 |

AI 会自动查询 `knowledge/troubleshooting/` 获取更详细的排查路径。

### WRF 结果异常

- 温度异常偏高/偏低 → AI 检查物理方案配置
- 降水分布不合理 → AI 检查微物理方案
- 某个域数据缺失 → 对照需求契约检查

---

## 桌面客户端问题

### 前端无法连接后端

**解决**：
1. 确认后端已启动：`python main.py --server`
2. 确认端口一致（默认 8000）
3. 浏览器访问 `http://127.0.0.1:8000/api/health` 查看状态

### 消息发送后无响应

- 检查后端控制台是否有错误输出
- 检查浏览器控制台的网络请求
- 确认 API Key 配置正确
