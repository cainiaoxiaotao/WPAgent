# web_search Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装联网搜索与网页资料获取能力：

- 互联网搜索（支持限定域名和时效性）
- 网页正文提取与去广告
- JS 动态页面内容读取（通过 Playwright）

## 预计依赖

- `app/web_search/` — 搜索 provider 和页面抓取
- `config/user_config.yaml` — 搜索 API 配置

## 预计对应 @tool

- `web_search`
- `fetch_webpage`
- `browser_read_page`
