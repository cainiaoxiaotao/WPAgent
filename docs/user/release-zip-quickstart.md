# 发布包快速开始

本页面向直接下载 zip 发布包的用户，不要求了解 Git。

## 1. 解压

把压缩包解压到普通工作目录，例如：

```text
D:\WPAgent
```

不要放在需要管理员权限的目录中。

## 2. 安装

双击：

```text
install.bat
```

该脚本会创建 `.venv`、安装 Python 依赖、安装前端依赖，并在 `config\user_config.yaml` 不存在时从 `config\user_config.yaml.example` 复制一份。

## 3. 配置

编辑：

```text
config\user_config.yaml
```

至少填写这些内容：

- `ai.provider`、`ai.model`、`ai.api_key`、`ai.base_url`：LLM 服务。
- `web.search_api_key`：Tavily API Key，用于 Web 搜索。
- `server.ssh_alias`、`server.project_root`、`server.allowed_paths`：远程服务器入口和允许操作的目录。
- `wrf.wps_dir`、`wrf.wrf_run_dir`、`wrf.wps_geog_dir`：WRF/WPS 环境。
- `palm.palmpy_dir`、`palm.wrf4palm_dir`、`palm.palmrun_path`、`palm.palm_jobs_dir`：PALM/PALMPY/WRF4PALM 环境。
- `data.local_path`、`data.radar_local_path`、`data.gis_local_path`：本地输入数据目录。

不要公开分享 `config\user_config.yaml`。

## 4. ERA5 和 SSH

如果要自动下载 ERA5，需要先注册 Copernicus CDS 账号，并在本机用户目录创建 `.cdsapirc`：

```text
C:\Users\<用户名>\.cdsapirc
```

如果要运行远程 WRF/PALM，需要先配置 SSH 别名。确认下面命令能在普通终端里成功：

```text
ssh wrf-server
```

其中 `wrf-server` 应与 `config\user_config.yaml` 中的 `server.ssh_alias` 一致。

## 5. 本地数据目录

发布包不包含真实数据。推荐放置位置：

```text
data\sources\wrf_input\   # ERA5 或其它 WRF 输入数据
data\sources\radar\       # 雷达 CSV 或 obs 文件
data\gis\                 # PALM/PALMPY 使用的建筑、地形、土地利用数据
```

## 6. 运行 CLI

双击：

```text
start_cli.bat
```

## 7. 运行前端

打开两个终端，或分别双击：

```text
start_server.bat
start_frontend.bat
```

然后打开：

```text
http://127.0.0.1:5173
```

## 注意

- 发布包不包含真实 ERA5、雷达、GIS、WRF 输出、PALM 输出、运行日志或私有配置。
- 真实 WRF/PALM 模拟仍然需要正确配置的远程 Linux 环境。
- WPAgent 是研究原型。正式科研使用前，请人工审查配置文件、运行日志、验证结果和模拟产物。
