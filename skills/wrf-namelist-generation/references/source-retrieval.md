# 资料查找与 Web 补偿

## 资料优先级

按以下顺序获取依据，越靠前越能约束最终配置：

1. 当前用户要求、SimulationCase 和已登记输入产物。
2. 目标服务器实际安装的 WRF／WPS 版本、编译能力和数据路径。
3. 与目标版本一致的官方默认模板、Registry、`README.namelist` 和 `README.obs_fdda`。
4. 知识库中版本相容且已经成功运行的案例。
5. NCAR 官方用户指南、最佳实践和官方 GitHub 仓库。
6. 其他可信资料。非官方资料只能形成候选建议，不能单独证明参数有效。

## 必须联网查证的情况

出现以下任一情况时，使用 Web 工具补偿本地知识：

- 本地模板版本与目标版本不同。
- 不确定参数是否存在、属于哪个 namelist 分组、是单值还是每个 domain 一个值。
- 不确定物理方案编号、方案兼容关系、FDDA 参数或版本默认值。
- 本地成功案例与官方文档冲突，或校验错误表明参数可能已变更。
- 用户要求使用较新方案，而知识库没有对应版本资料。

## 工具使用顺序

1. 调用 `web_search`，优先限制域名为 `www2.mmm.ucar.edu,github.com`。查询中同时写明软件、目标版本、参数名和 namelist 分组。
2. 对普通页面调用 `fetch_webpage` 获取正文。
3. 只有 `fetch_webpage` 失败、正文缺失或页面依赖 JavaScript 时，才调用较慢的 `browser_read_page`。
4. 对关键参数至少读取包含参数定义或示例的正文，不能只依据搜索结果摘要。
5. 把实际采用的官方 URL 写入 `reference_files`，并在 `generation_summary` 中注明目标版本和采用结论。

## 推荐官方入口

- [WRF Namelist Variables](https://www2.mmm.ucar.edu/wrf/users/wrf_users_guide/build/html/namelist_variables.html)：参数分组、类型、默认值和单值／多域维度。
- [WRF namelist.input Best Practices](https://www2.mmm.ucar.edu/wrf/site/documentation/namelist.input_best_practices.html)：运行参数的推荐设置。
- [WPS namelist.wps Best Practices](https://www2.mmm.ucar.edu/wrf/site/namelist.wps_best_practices.html)：投影、嵌套和 WPS 参数建议。
- [WRF 官方仓库](https://github.com/wrf-model/WRF)：目标版本的 Registry、默认 namelist 和 FDDA README。
- [WPS 官方仓库](https://github.com/wrf-model/WPS)：目标版本的 WPS 默认配置和全参数示例。

## 查证边界

官网说明某参数存在，不代表目标服务器的二进制一定支持它。目标版本源代码、服务器实际安装版本和后续程序校验优先于通用网页。Web 不可用时，采用版本一致的本地官方模板和保守设置，并在摘要中明确未完成的查证，不得伪造来源。

## 去重边界

资料查找不能替代配置生成。若某个事实已经由当前上下文、SoftwareRun、ConfigVersion、日志或已读取文件确认，不得再次搜索同一事实。重复读取只允许用于处理新的校验错误、用户需求变更或前一次读取失败。

每次继续查资料前，先写出缺失事实；如果缺失事实无法具体到参数名、版本、文件路径、维度或错误字段，应停止查找并进入生成／保存步骤。
