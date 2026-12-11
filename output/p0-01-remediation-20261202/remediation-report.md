# P0-01 Propose Remediation & Independent Review Report

候选工件固定在 `15f38d923392d918a4d1ceeec28d76edf85a6205`。本报告及独立复审和验证证据在其后的证据提交中交付。该提交只增补 `review/`，技术工件以固定候选的 Git 内容与验证清单为准。

## 基线与授权

| 项目 | 核验结果 |
| --- | --- |
| 上轮 GitHub Review | `ace691457cda871dd87ed7161656a09b9d61238f`，对 main ahead 12 / behind 0 |
| 最新核实的 main 与 merge base | `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08` |
| 本轮开始时的目标分支 | `codex/p0-01-preserve-recording-analysis-lineage`，Head 与上轮完全相同，GitHub PR 搜索无结果 |
| 原工作区 | `main`，HEAD `bd136d661bf391104b9193752f7c868878e63a48`；既有本地提案和 output 保留。文件为云盘占位符，读取及完整 Git status 挂起，无法完整核实未提交差异。 |
| 整改工作区 | 现有 GitHub 分支的干净隔离检出。开工前 Git status 干净；远端分支无新增提交。 |
| 决策 | DEC-012 分级验收，DEC-013 方案 B，DEC-014 Q1=A / Q2=A / Q3=A。Apply 仍未授权。 |

[Notion 原评审与索引](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf) · [DEC-012](https://app.notion.com/p/41bf602574aa81ccaf75e4c28b8c8ca8) · [DEC-013](https://app.notion.com/p/41cf602574aa8196b946cc2eecb0b5db) · [DEC-014](https://app.notion.com/p/41ff602574aa8154bc11e1d961935b53)

Project Architect 与 Documentation 由主 Agent 担任。Backend、Frontend、QA 为三个独立执行子 Agent。Independent Reviewer 仅审阅固定提交，修订由主 Agent 完成。

## 问题与验收追溯

| 问题 | Design 与整改 | Capability 需求 | 实施任务 | 验收 |
| --- | --- | --- | --- | --- |
| C1 | D-01/D-08/D-12。内部 AnalysisJobRecord 承接 JobStore、Worker、镜像以及 Modular 事务往返。API 使用白名单 Summary。 | analysis-job-orchestration 内部持久化；analysis-task-management 公共投影 | 1.4、3.7、4.4、6.6–6.7 | A-01/02/27/38/51–54/67 |
| C2 | D-03/D-12。服务端核验后的 asset ref 统一 Session 筛选和素材卡/历史/活动/结果/报告。冲突来源为 unknown 且仍可按 Job ID 读。 | recording-analysis-bridge 分析任务归属录制；analysis-task-management Session 筛选及双摄归属；library-item-workspace 历史与 selected Job | 3.5–3.6、6.3、6.5–6.7 | A-25/33/38–41/55/64 |
| C3 | D-03/D-08。不同 Registry ID 隔离 Job 与版本前序。计算节点仍按原合同复用。 | analysis-job-orchestration 来源等价、幂等提交 | 3.5、3.7–3.8、6.5、6.7 | A-03/31/41/50/63/65–66 |
| C4 | D-01/D-09/D-11。记录内持久化根槽位、相对键、来源绑定和可信卷身份。Worker 与读取端同一解析。缺省才回退，离线停止。回滚隔离旧写入入口。 | analysis-artifact-lineage 四项产物要求 | 1.4–1.5、2.1、4.2、4.4 | A-08/26/42–48/51–52/56–58 |
| W1 | D-05/D-06/D-07。单摄登记验证、双摄权威绑定、停录可信入口各自对应 main 路径。Modular 显式 Take 校验先于 Planner。 | recording-analysis-bridge 单双摄兼容、来源错误 | 1.6、2.1–2.3、4.1–4.2、5.1–5.2 | A-08/16–18/35/37/59 |
| W2 | D-03/D-06。核验后取唯一登记 slot，再计算规范 fingerprint。 | analysis-job-orchestration 历史解析与等价；library-analysis-start 请求契约 | 3.5–3.6、5.1 | A-16/34/60 |
| W3 | D-02/D-08。完整枚举，同源同签名且 eligible；UTC 创建时间和 ID 降序，状态无排名。Legacy 显式版本使用同源前序。 | analysis-job-orchestration 候选枚举、幂等提交 | 3.1–3.4 | A-11–13/61/65/68 |
| W4 | D-10。E1 单元/组件/Mock，E2a 隔离 API，E2b 真实浏览器。E3 另行授权。 | 各需求按矩阵分级 | 7.1–7.3 | A-19/24/62 |
| S1 | 核对 proposal 能力数、本文映射、任务和验收统计。逐个对比五个 MODIFIED 区块的主规格场景标题。 | 七份 delta | 全部 35 项 | 68 个场景 |
| S2 | 使用 OpenSpec 1.16.0，在固定 main 与候选用相同 strict 参数复验，逐文件内容摘要记录在静态证据中。 | 七份 delta | Propose 静态检查 | 详见静态验证记录 |

### Capability 需求补充映射

| Capability / Requirement | Design | 任务 | 验收 |
| --- | --- | --- | --- |
| analysis-artifact-lineage：新建任务的产物位置来自可信持久化关系 | D-11 | 1.5、4.2 | A-26/42–44/47/56 |
| analysis-artifact-lineage：任务级可信定位经持久化与状态更新保持 | D-01/D-11 | 1.4、1.5 | A-43/47/51/52 |
| analysis-artifact-lineage：客户端路径不得获得产物定位信任 | D-07/D-11 | 1.5、4.4 | A-22/46/54/57 |
| analysis-artifact-lineage：存储不可用与历史产物读取保持可区分 | D-09/D-11 | 1.5 | A-08/44/45/48/57/58 |
| analysis-job-orchestration：任务来源快照与计算签名分离 | D-01/D-08 | 1.4、3.7、3.8 | A-02/27/31/65–66 |
| analysis-job-orchestration：业务来源与可信位置随内部任务记录持久化 | D-01/D-08/D-11 | 1.4、1.5、3.7 | A-51/52/67 |
| analysis-job-orchestration：来源身份等价与历史声明解析 | D-03 | 3.5、3.6 | A-32–34/50/60/63–64 |
| analysis-job-orchestration：同签名候选的完整枚举与稳定选择 | D-02 | 3.1–3.4 | A-11–13/15/61/65 |
| analysis-job-orchestration：Idempotent job submission | D-02/D-03/D-08 | 3.1–3.8 | A-27–31/49/50/68 |
| analysis-task-management：来源不可证的历史任务保持可读 | D-03/D-12 | 6.3、6.7 | A-33/55/64 |
| analysis-task-management：公共分析任务来源使用显式安全投影 | D-01/D-12 | 6.6、6.7 | A-38/53/54/67 |
| analysis-task-management：Analysis task list filters by recording session | D-12 | 6.5–6.7 | A-39/55 |
| analysis-task-management：双摄录制派生任务归属一致性 | D-06/D-12 | 5.2、6.5–6.7 | A-18/40/49/55 |
| frontend-analysis-mode-creation：来源错误的 machine code 解析 | D-05/D-10 | 6.1–6.4、7.1 | A-19/62 |
| library-analysis-start：分析创建请求的来源契约 | D-03–D-06 | 1.2、2.1、5.1–5.3 | A-01–03/06/09/16–18/59 |
| library-analysis-start：重复来源声明与显式 Take 边界 | D-04/D-05 | 1.6、2.2–2.3 | A-35–37 |
| library-item-workspace：素材历史按同源收拢 | D-12 | 6.3、6.5–6.7 | A-25/40/41/50/55 |
| library-item-workspace：selected Job 必须通过素材归属校验 | D-12 | 6.5、6.7 | A-25/40/55 |
| recording-analysis-bridge：录制来源的服务端归属核验 | D-03–D-05 | 1.1–1.3、1.6、2.1 | A-01/06/07/09/10/35–37/59 |
| recording-analysis-bridge：单摄登记核验与双摄同步绑定兼容 | D-06 | 2.1、5.1–5.3 | A-16–18/49/59 |
| recording-analysis-bridge：Take 解析的四态语义 | D-04 | 1.1–1.3 | A-08–10/14/56 |
| recording-analysis-bridge：来源错误的对外契约 | D-05 | 1.6、2.2–2.3、6.2 | A-04–08/14/19/35/37/54 |
| recording-analysis-bridge：内部自动分析的可信来源上下文 | D-07 | 4.1–4.4 | A-20–23/54/59 |
| recording-analysis-bridge：分析任务归属录制 | D-03/D-06/D-12 | 2.1、5.1、6.5–6.7 | A-01/16/25/38–41/55/64 |

## 验证与范围

| 检查 | 候选 | 固定 main |
| --- | --- | --- |
| P0-01 strict | valid，退出 0 | 该 Change 尚未进入 main |
| active changes strict | 6 通过，0 失败 | 全量中 active 为 5 通过，0 失败 |
| main specs strict | 183 通过，31 失败 | 同一批 31 项主规格失败 |
| 全量 strict | 189 通过，31 失败 | 188 通过，31 失败 |
| archive 校验 | 195 通过，17 失败 | 同一批 17 项归档任务检查失败 |
| restore-confirmed-four-player-joint-analysis strict | valid，退出 0 | valid，退出 0 |

比较按事项 ID、类型和每项诊断内容逐条一致。固定 main 的 1,849 个 OpenSpec 文件已通过 Git blob 字节校验。早期记录的 219/1 未复现。四人联合分析的三条 MODIFIED 需求均已保留当前主规格场景，五份 delta 与 P0-01 的七份 delta 无交集。两者共用 joint 执行与产物读取入口；实施时要复验既有双摄产物逻辑引用。没有冲突规格要求变更。

七份 delta 含 24 条 Requirements（19 ADDED、5 MODIFIED）及 116 个 Specs Scenarios。矩阵为 68 条，所有 35 项实施任务均有引用且全部未完成。整改自上一轮修改 10 个技术文件，两个保持原样。证据提交再追加三份评审文件，与 main 的总差异为 15 文件，均在本 Change 内。验证输出附有实际命令、退出码、Git 状态、变更范围及 12 个技术文件的 SHA-256。E1、E2a、E2b、E3 均未执行，本轮仅运行静态校验。

[设计](https://github.com/TuIanL/bsu-pickleball/blob/d61770671e18dedc9264445bba8822c4254d2184/openspec/changes/preserve-recording-analysis-lineage/design.md) · [任务](https://github.com/TuIanL/bsu-pickleball/blob/d61770671e18dedc9264445bba8822c4254d2184/openspec/changes/preserve-recording-analysis-lineage/tasks.md) · [验收矩阵](https://github.com/TuIanL/bsu-pickleball/blob/d61770671e18dedc9264445bba8822c4254d2184/openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md) · [验证证据](validation-evidence.md) · [独立审阅原记录](independent-review.md)

## 独立复审

首审候选 fd497f2 的结论为 CRITICAL 0 / WARNING 3 / SUGGESTION 1。后续修正卷身份与旧写入隔离、Modular 前置错误顺序及 Legacy 版本前序；另纳入隐藏的前端原字段归属入口。独立 Reviewer 复验 15f38d9 后提交 **CRITICAL 0 / WARNING 0 / SUGGESTION 1**，C1–C4、W1–W4 和 S1–S2 均 Closed。唯一建议是在实施时避免 Modular 两次登记读取间的竞态，保持 404/503 公共语义。原始报告见上方链接。

当前状态为 **Propose Remediation 已完成，独立复审已提交，待负责人最终 Review。**

## 后续边界

来源投影用于读取、筛选和素材结果选择。录制批量清理有独立的既有准入合同，本次不授权扩大删除范围。带新内部字段的 Job 需要兼容读写入口才能回滚。若设备环境无法核验持久卷身份，外接盘产物仍返回位置不可用。

## 发布与 Notion 回执

已正常快进推送到现有 GitHub 分支。最终 Head 为 `d61770671e18dedc9264445bba8822c4254d2184`，main 与 merge base 都是 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`，ahead 16 / behind 0。GitHub compare 确认相对独立审阅候选仅增加三份 review 文档。GitHub 读回的 15 个 Git blob SHA 与本地提交全部一致，12 个已审阅技术文件在证据提交中未改变。PR 查询与本次插件可见的 PR 触发 Actions 记录均为空。

[发布分支](https://github.com/TuIanL/bsu-pickleball/tree/codex/p0-01-preserve-recording-analysis-lineage) · [固定 Change](https://github.com/TuIanL/bsu-pickleball/tree/d61770671e18dedc9264445bba8822c4254d2184/openspec/changes/preserve-recording-analysis-lineage) · [与 main 比较](https://github.com/TuIanL/bsu-pickleball/compare/d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08...d61770671e18dedc9264445bba8822c4254d2184)

Notion 候选索引已添加「2026-12-02｜P0-01 Propose Remediation 与独立复审」。直接读回确认最新 Head、68 项验收、116 个规格场景、0/35 任务、0 Critical / 0 Warning、Apply 未授权及历史附件标记。任务页读回确认 PB-027、PB-028、PB-029 均待验收，决策页确认 DEC-013 和 DEC-014 均已批准。同步只更新现有索引，P0-02 保持 Explore。原工作区技术文件为云盘占位符，交付和推送均使用隔离检出完成。

[Notion 评审记录](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf) · [GitHub 独立复审报告](https://github.com/TuIanL/bsu-pickleball/blob/d61770671e18dedc9264445bba8822c4254d2184/openspec/changes/preserve-recording-analysis-lineage/review/independent-review.md)
