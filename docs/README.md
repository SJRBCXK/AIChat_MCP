# 文档地图

> 仓库里每份文档写给谁、讲什么、什么时候更新。协作规矩的入口是根目录的 [`CLAUDE.md`](../CLAUDE.md)；项目简介见根目录 [`README.md`](../README.md)。

## 目录

```text
docs/
    README.md           本文：文档地图与 Markdown 规范
    protocol.md         协作协议说明（中文：核心通用协议、预设与无工具指南）
    protocol.en.md      协作协议说明（英文版，与 protocol.md 互链）
    glossary.md         术语表
    api/                源码说明：architecture.html 架构图，用浏览器打开
    backend/            后端：backend_plan.md 计划、backend_log/ 执行记录
    frontend/           前端：frontend_plan.md 计划、frontend_log/ 执行记录
    frontend_mac/       前端-Mac 的 frontend_mac_plan.md 计划、frontend_mac_log/ 执行记录
    reviewer/           第三方自己的 reviewer_plan.md 计划、reviewer_log/ 执行记录
    archive/            12-24 之前的旧计划和记录
    collab/             前后端往来（threads.md 索引 + threads/YYYY-MM-DD.md）
    reviews/            审查材料：报告和正式回复（README.md 索引 + YYYY-MM-DD/）
```

## 三类信息

| 类型 | 回答什么 | 写法 |
| --- | --- | --- |
| **现状** | 架构、契约、现在做到哪、下一步 | 随时改成最新的，不留过时的说法；历史挪到记录里 |
| **记录** | 每一步做了什么、为什么、讨论和验证过程 | 保留原文，补充内容用追加方式；迁移时同步更新链接 |
| **参考** | 用法、术语、规范、插件配置说明 | 跟着代码一起改 |

一件事只写在一个地方，别处放链接。

## 每份文档

| 文档 | 写给谁 | 讲什么 | 类型 | 什么时候更新 |
| --- | --- | --- | --- | --- |
| [`../README.md`](../README.md) | 使用者与协作者 | 英文项目首页：定位、安装、安全与隐私边界及快速开始 | 参考 | 公开用法变了（第三方维护） |
| [`../README.zh-CN.md`](../README.zh-CN.md) | 中文使用者与协作者 | 简体中文版 README（与英文版顶部互链） | 参考 | 公开用法变了（第三方维护） |
| [`../CLAUDE.md`](../CLAUDE.md) | 所有参与者 | 协作规矩与分工：项目地图、总约定、文件归属、往来格式、测试门禁、收尾与归档 | 现状 | 约定变了（先提议，用户定稿） |
| [`../AGENTS.md`](../AGENTS.md) | Codex 等读 `AGENTS.md` 的工具 | 只指向 `CLAUDE.md` | 现状 | 一般不用改 |
| [`protocol.md`](protocol.md) | 中文参与者与接入方 | 通用 Markdown 协作协议、领域预设、手工参与指南与 `.collab/` 说明 | 参考 | 协议格式或状态约定变了（第三方维护） |
| [`protocol.en.md`](protocol.en.md) | 英文参与者与接入方 | 英文版协作协议说明（与 `protocol.md` 顶部互链） | 参考 | 协议格式或状态约定变了（第三方维护） |
| [`glossary.md`](glossary.md) | 所有参与者 | 角色、建联、回信地址、通知链、叫停等统一术语 | 参考 | 新增或改用词 |
| [`api/architecture.html`](api/architecture.html) | 想读懂源码的人 | 源码架构图：模块、主要方法、七个工具各走哪条路；用浏览器打开，推送后自动发布成网页 | 现状 | 模块、主要方法或调用关系变了（第三方维护，前后端在交付帖里列出改动） |
| [`backend/backend_plan.md`](backend/backend_plan.md) | 所有参与者 | 后端的计划：主表、架构、未完成事项的详情 | 现状 | 事项、排期或状态变了 |
| [`backend/backend_log/`](backend/backend_log/README.md) | 所有参与者 | 后端的按日执行记录 | 记录 | 每做完一步 |
| [`frontend/frontend_plan.md`](frontend/frontend_plan.md) | 所有参与者 | 前端的计划：主表、架构、未完成事项的详情 | 现状 | 事项、排期或状态变了 |
| [`frontend/frontend_log/`](frontend/frontend_log/README.md) | 所有参与者 | 前端的按日执行记录 | 记录 | 每做完一步 |
| [`frontend_mac/frontend_mac_plan.md`](frontend_mac/frontend_mac_plan.md) | 所有参与者 | 前端-Mac 的计划、桌面投递范围和真机验收顺序 | 现状 | 事项、排期或状态变了 |
| [`frontend_mac/frontend_mac_log/`](frontend_mac/frontend_mac_log/README.md) | 所有参与者 | 前端-Mac 的按日执行记录 | 记录 | 每做完一步 |
| [`reviewer/reviewer_plan.md`](reviewer/reviewer_plan.md) | 所有参与者 | 第三方的计划：只收第三方独立主导的事项；随前后端做的复验不算 | 现状 | 事项、排期或状态变了 |
| [`reviewer/reviewer_log/`](reviewer/reviewer_log/README.md) | 所有参与者 | 第三方的按日执行记录，复验引用原来的 B／F 编号 | 记录 | 每做完一步 |
| [`archive/plan.md`](archive/plan.md) | 所有参与者 | 12-24 之前的共用计划，不再增加 | 记录 | — |
| [`archive/log/`](archive/log/README.md) | 所有参与者 | 12-24 之前的执行记录，不再增加 | 记录 | — |
| [`progress.md`](progress.md) | 用户 | 进度表：哪些事在等用户、各方在办什么、暂停了什么、最近做完什么 | 现状 | 工具自动生成，不要手改 |
| [`collab/threads.md`](collab/threads.md) | 前端、后端、用户 | 往来索引：进行中与已结束的主题、按日文件、发帖用法 | 现状 | 新建当天文件、开启或结束主题、状态变化时 |
| [`collab/threads/`](collab/threads/) | 前端、后端、用户 | 前后端的讨论、通知、确认、交付，一天一个文件 `YYYY-MM-DD.md`（超 3000 行续 `-2`） | 记录 | 每次往来追加一帖，格式见 `CLAUDE.md` 第 7 节 |
| [第三方审查归档索引](reviews/README.md) | 审阅方、用户、后端、前端 | 按发起日期查找第三方报告、复验及前后端正式回复 | 记录 | 新开一轮审查或新增材料时登记 |
| [`../tests/README.md`](../tests/README.md) | 所有参与者 | 每个测试文件保证了什么，不用逐行读测试 | 现状 | 测试增删或改了保证的行为 |

## Markdown 写法

前后端共用仓库根目录的 [markdownlint 配置](../.markdownlint.jsonc)。
新写和改动的 Markdown 按下面的格式检查。

- **标题和空行**。一份文档用一个一级标题，之后逐级增加。
  按日往来帖沿用日期一级、帖子三级的模板。
  标题、列表、表格和代码块前后各留一个空行。行尾去掉多余空白，文件以一个换行结束。
- **列表**。每项单独起行。同一层用同一种标记，子列表和续段对齐父项正文的起始列。
  普通无序项缩进 2 格，`1.` 的续行缩进 3 格，`10.` 的续行缩进 4 格。
  两个独立列表之间空一行。
- **表格**。用 `| 列一 | 列二 |` 和 `| --- | --- |`，省去为了对齐而补的空格。
  每行和表头格数一致，无内容时写 `—`。单元格内用 `<br>` 换行，字面竖线写 `\|`。
- **代码和链接**。围栏代码块标上语言，如 `python`、`text` 或 `jsonc`。
  链接用可读的短标签和相对路径，较长的目标可放在引用定义中。
  行内 HTML 用于稳定锚点 `<a id="..."></a>` 和表格内换行 `<br>`。

交付前消除改过文件的 markdownlint 告警；以命令行工具 `markdownlint-cli2` 的结果为准：

```powershell
markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#src"
```

第三方原始材料沿用来源格式，不在检查范围内。
