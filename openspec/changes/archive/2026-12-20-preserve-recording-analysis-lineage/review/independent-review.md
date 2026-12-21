# P0-01 Independent Technical Re-review

复审对象为 `15f38d923392d918a4d1ceeec28d76edf85a6205`。源码基线为 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`，上一轮 GitHub 评审基线为 `ace691457cda871dd87ed7161656a09b9d61238f`。我未参与候选工件修改。本结论适用于静态技术评审及未来实施契约。

## CRITICAL

0 项。

## WARNING

0 项。对 `fd497f24c434ca46928dc500e608cc4922625e7d` 首审提出的三个 Warning 均已关闭：

- **C4 存储根与回滚。** D-11 明确 Legacy Take、Session、配置根如何从稳定逻辑标识恢复，要求冻结登记摘要和持久卷标识，并在读写前核验真实挂载。已覆盖旧 dispatcher 的 `metadata.session_dir` 分支和旧 API、Worker、维护进程的写入隔离。依据为 `design.md:240–259`、产物血缘规格及 A-44、A-47、A-57、A-58；主线触点是 `storage_service.py:97–127,181–251` 和 `analysis_executor_dispatch.py:151–158`。
- **W1 与 D-05 的 Modular 错误顺序。** 重复来源声明冲突和显式 Take 查询先于 Planner 绑定或预览检查，合法 Take 仍执行既有权威同步校验。依据为 `design.md:133`、录制桥接规格的新增场景、任务 2.2/2.3、A-08、A-35、A-37、A-59；主线触点是 `analysis_runtime/service.py:30–34` 和 `web_sources.py:22–33,61–110`。
- **S1 Legacy 版本关系。** D-08 区分了主规格的版本关联要求和旧代码只跳过去重的实际行为。实施任务 3.2 和 A-68 覆盖同源前序、无前序和版本号，Modular 前序仍沿用当前状态准入。依据为 `design.md:208`、`mock_analysis.py:325–359`、`artifact_store.py:114–129`。

## SUGGESTION

1 项，供 Apply 后实施参考。若 Modular 前置核验与 Planner 分别查询登记，采用一致的登记读取，或将二次读取中的 Take 消失、登记暂不可用继续映射到同一套 404/503。这样可以覆盖两次读取间发生变化的情况。现有 D-05 已规定对外契约，本条无需追加负责人决策。

## 原评审问题

| 问题 | 状态 | 复审依据 |
|---|---|---|
| C1 内部 Job 与公共 API | Closed | D-01、D-08、D-12 明确独立内部类型、状态补丁、JSON 镜像、Modular 提交事务与公共允许字段投影。A-51～A-54、A-67 覆盖持久化和公开响应。 |
| C2 后端与前端素材归属 | Closed | D-12、桥接及任务管理规格统一服务器素材引用。素材与报告入口保留 Job ID 直接读取，明确覆盖客户端归一化、双摄分组、任务页与详情页。A-39～A-41、A-55、A-64。 |
| C3 Upload Video 身份 | Closed | D-03、D-08 要求非空且相同的 Registry Video ID，保持计算计划和节点缓存合同。主线 `planner.py:16–17,34–43,51–65` 表明同字节异 Video 的计划及缓存碰撞可构造。A-50、A-63。 |
| C4 可信产物定位 | Closed | D-11、产物血缘规格及相关验收明确了持久化、挂载核验与历史回滚。 |
| W1 Modular 单单双摄源码 | Closed | D-06 与录制桥接规格区分无绑定单摄、权威绑定双摄及可信自动入口，D-05 明确执行顺序。 |
| W2 机位规范与指纹 | Closed | D-03 在登记核验后才形成规范元组和指纹，默认视图不产生来源身份。A-60。 |
| W3 Legacy 候选选择 | Closed | D-02 完整枚举并先验来源，固定六种状态的资格，合格集合按创建时刻和 ID 排序。A-11、A-13、A-61。 |
| W4 验收分级 | Closed | D-10、任务 7.1～7.3 以及 A-24、A-62 区分 E1、隔离 API 的 E2a 与真实浏览器 E2b。E3 单独授权。 |
| S1 工件及追溯 | Closed | 7 份 delta，24 条需求（19 ADDED、5 MODIFIED），116 个规格场景。5 条 MODIFIED 需求保留主规格场景标题。35 项实施任务均未勾选且有验收引用，验收编号 A-01～A-68 连续。 |
| S2 静态证据 | Closed | 固定候选 target strict 与 Git diff whitespace 检查通过。主线和候选的全量 strict 分别为 188/31 与 189/31，相同 31 项主规格失败。归档检查均为 195/17，相同 17 项问题。`restore-confirmed-four-player-joint-analysis` 单独 strict 通过，五份 delta capability 与本 Change 无交集。 |

候选相较上一轮评审分支的 10 个变更文件全部位于本 Change，业务代码和其他 Change 无变更。复审结论为**可提交负责人最终 Propose Review**。最终发布须将复审结论明确绑定此候选工件，证据提交可以另有 SHA。E1、E2a、E2b、E3 属后续验收，本次独立复审未执行。
