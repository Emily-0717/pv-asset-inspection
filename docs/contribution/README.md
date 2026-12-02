# 开源协作记录

本目录收录在**外部开源仓库**中参与协作的凭证（issue 截图 + 可复核链接），作为"在别人仓库里发过 issue"的证明材料。

## 01 · anbeime/solar #2

| 项 | 内容 |
| --- | --- |
| 目标仓库 | [anbeime/solar](https://github.com/anbeime/solar)（光伏储能数据地图 + 光储智脑一体机，Apache-2.0，TypeScript/Next.js） |
| Issue | [#2 crawler.log 运行日志被提交进仓库根目录（约 50 KB），建议移出版本库并加入 .gitignore](https://github.com/anbeime/solar/issues/2) |
| 发起人 | Emily-0717（对该仓库 `author_association: NONE`，即非仓库成员，属外部贡献者） |
| 提交时间 | 2026-12-02 12:51（北京时间，API `created_at` 为 2026-12-02T04:51:19Z） |
| 状态 | `open` |
| 截图 | `github-issue-anbeime-solar-002.png`（本目录） |
| Word 版 | [`开源协作记录-anbeime-solar-002.docx`](<开源协作记录-anbeime-solar-002.docx>)（三页，含截图与事实依据，可直接打印提交） |

![issue #2 页面截图](github-issue-anbeime-solar-002.png)

### 问题摘要

该仓库根目录把 50,016 字节的运行日志 `crawler.log` 一并提交进了版本库。提出三点影响：日志随抓取持续增长会放大仓库体积与 clone 成本；日志可能含接口地址、时间戳、异常堆栈与本地路径，公开仓库存在信息暴露风险；日志与本项目源码无关，干扰目录阅读。

建议 `git rm --cached crawler.log` 清出索引、在 `.gitignore` 中忽略 `*.log`，并把运行日志改写到本地目录或日志服务。

### 事实依据（可独立复核）

- 仓库根目录树 API 中该条目 `size=50016`，commit `f18e3dc`（main 分支）：
  `https://api.github.com/repos/anbeime/solar/git/trees/main`
- Issue 本体（标题、作者、时间、状态、正文）：
  `https://api.github.com/repos/anbeime/solar/issues/2`

### 说明

- 截图取自 GitHub issue 页面，未包含浏览器地址栏；对应的线上地址即上表 Issue 链接，可点开逐条核对。
- 该 issue 为原创报告，正文中的核对依据（文件大小、commit）均来自仓库实际内容，非转述他人结论。
