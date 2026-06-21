# remote_access Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装远程服务器访问能力：

- SSH 命令执行（任意 shell 命令）
- 本地文件读取（安全受限）
- 源代码编辑（高风险）
- 文件传输（上传/下载）

## 预计依赖

- `app/services/ssh_skill_client.py` — SSH 共享客户端

## 预计对应 @tool

- `ssh_execute`
- `read_file`
- `edit_source_file`
