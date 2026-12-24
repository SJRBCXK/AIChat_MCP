# {{project}} {{side}}计划

> {{side}}维护。执行记录见[索引]({{log}}/README.md)，讨论见[往来帖](../collab/threads.md)。
> 一张主表按「提出」日期往下接，新事项只加在末尾，做完不挪位置；编号稳定不重用；「排期」是两份计划共用的执行顺序，没排期的写「—」。「负责方」是对这件事负责的人，「{{word:plan.turn}}」是现在该动手的人，写角色名或「{{word:role.user}}」；「{{word:plan.progress}}」用一句话写清接下来要做什么，[进度表](../progress.md)会原样给用户看；「{{word:plan.finished}}」写全年月日。长内容放「详情」，完成后原文归档到当日执行记录。

**当前状态（{{date}}）**：刚建立协作骨架。

**下一项**：[{{prefix}}01](#{{anchor}}01)。

## 1. 主表

状态：{{word:plan.todo}} · {{word:plan.talking}} · {{word:plan.doing}} · {{word:plan.review}} · {{word:plan.done}} · {{word:plan.paused}} · {{word:plan.dropped}}。

| {{word:plan.id}} | {{word:plan.raised}} | {{word:plan.item}} | {{word:plan.owner}} | {{word:plan.turn}} | {{word:plan.status}} | {{word:plan.order}} | {{word:plan.finished}} | {{word:plan.progress}} | {{word:plan.source}} |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| {{prefix}}01 | {{time}} | 补全 `CLAUDE.md` 里的待填项，用户定稿 | {{side}} | {{side}} | {{word:plan.todo}} | 1 | — | 只填自己负责的部分 | [{{word:plan.details_link}}](#{{anchor}}01) |

## 2. 怎么做一件事

逻辑和架构的改动一次只走一个小节：

| 动作 | 做什么 |
| --- | --- |
| 讲 | 说明这一节解决什么问题、为什么现在做 |
| 读 | 指出要读的代码，回答问题 |
| 定 | 列出要用户决定的事，给出建议和理由 |
| 测 | 先写测试，确认它在改之前是失败的 |
| 改 | 实现，讲清每处行为变化的原因 |
| 验 | 跑检查，逐条对照验收条件 |
| 记 | 更新主表和顶部状态，追加执行记录 |

## 3. 架构

待填：分层、模块表、依赖方向、有意保留的设计。

## 4. {{word:plan.details}}

<a id="{{anchor}}01"></a>

### {{prefix}}01 · 补全协作说明

- **起因**：协作骨架由工具生成，项目特有的内容还空着。
- **验收**：`CLAUDE.md` 没有「待填」，用户确认后把状态改成「已定稿」。
