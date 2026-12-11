# 瞬境 Platform V1 本轮交付索引

工作日期：2026-11-17（America/Los_Angeles）。本轮完成产品与架构评审稿、真实素材只读审计和Notion同步。**产品范围、目标契约和研发建议待负责人评审；PB-026/030/027/028/029已提交待验收，实时状态以Notion任务库为准。**

主入口：[Notion本轮交付与待决事项](https://app.notion.com/p/41bf602574aa81d0a9a5c552cce0184d)；[项目总控](https://app.notion.com/p/414f602574aa8116888fc885fdc6e0a7)。

## 十份正式交付

| 交付 | 本地文档 | 对应Notion |
| --- | --- | --- |
| 1 产品定位、角色、旅程与V1范围 | [01-product-scope.md](01-product-scope.md) | [01产品定位](https://app.notion.com/p/414f602574aa8152b02cde30eb92e51c) |
| 2 双摄素材与使用关系报告及索引 | [02-assets-report.md](02-assets-report.md) | [16素材审计与11份索引附件](https://app.notion.com/p/41af602574aa81b397d5f9623c38d6e1) |
| 3 当前ER与目标领域关系 | [03-domain-model.md](03-domain-model.md) | [03领域与契约](https://app.notion.com/p/414f602574aa817faa08f95cd730f87e) |
| 4 当前/目标流程与状态机 | [04-workflows-state-machines.md](04-workflows-state-machines.md) | [18业务流程](https://app.notion.com/p/41bf602574aa8154bc8bf19e9da6b003) |
| 5 边缘计算与自有云端职责/接口 | [05-edge-cloud-architecture.md](05-edge-cloud-architecture.md) | [17云边架构](https://app.notion.com/p/41af602574aa81d2aa5ddee38fcb358a) |
| 6 平台25项验收矩阵与回归基线 | [06-acceptance-matrix.md](06-acceptance-matrix.md) | [08验收矩阵](https://app.notion.com/p/414f602574aa810fbbb7ef20ca054aaf) |
| 7 研发优先级与依赖 | [07-priorities-dependencies.md](07-priorities-dependencies.md) | [06路线与依赖](https://app.notion.com/p/414f602574aa81fc81a3f4d18e8b58b7) |
| 8 六项候选OpenSpec建议 | [08-openspec-candidates.md](08-openspec-candidates.md) | [10候选Change评审](https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf) |
| 9 实际Notion操作与读回记录 | [09-notion-sync.md](09-notion-sync.md) | [19交付与同步](https://app.notion.com/p/41bf602574aa81d0a9a5c552cce0184d) |
| 10 负责人9项待决与历史冲突 | [10-owner-decisions.md](10-owner-decisions.md) | [19待决事项](https://app.notion.com/p/41bf602574aa81d0a9a5c552cce0184d) |

## 已确认的关键事实

- 远端main与PB-025同为 `d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08`；本地教学分支为 `f6a1d535b56f6d4c4caf0c9acfe70b3c64c69cfb`，没有把两者混同。三专业子Agent承担Data、Backend/Code Audit/QA、Frontend/QA，主Agent承担架构、文档与交叉核对，不宣称7个独立审核者。
- 现有Camera/单双摄采集、Video登记、Library、Take/Track、Job/Worker、legacy/modular和结果已有真实实现。上传与录制共用下游；需要最小预录双摄来源适配，不是从零重建媒体系统。
- 发现930媒体位置/905解析目标，不等于比赛场数；50 merged全部当前SHA得到40种内容，37文件探测H.264/1080p/60fps、13超时未核实。119上下文文件核摘要；928媒体位置读取前后stat一致、2断链接未知。原始TS、派生和数据集未全hash/全解码。
- 12项主备对照10项SHA相同，核心Take两视频备份各多1B且SHA不同。摄像机174/175在不同Take的cam1/cam2角色互换，必须按使用关系保存。核心同步只覆盖3.4–565.116667秒，不能据698.8秒文件长度宣称全段同步通过。
- 两套本地库含历史/fixture；693 Video登记有161路径失效、22组同路径多ID、294 Jobs有94条引用异常记录，必须先分类，不能直接认作生产事故或执行清理。
- 单摄录制full再分析的提交漏传Session/Take来源，前后端源码交叉确证；尚未浏览器真实复现。正式报告导出、统一复核和云边细节仍有缺口/待决。

## 证据与索引入口

[后端/领域/状态机证据](backend-evidence.md)、[前端与用户旅程证据](frontend-evidence.md)、[素材专业审计](asset-evidence.md)。源码引用固定版本/路径/行号，当前库事实与目标设计分开。

[50文件核心索引](assets/primary-video-assets.csv)、[930位置完整索引](assets/all-video-inventory.csv)、[使用关系](assets/asset-usages.csv)、[主备对照](assets/backup-comparison.csv)、[异常摘要](assets/anomalies-summary.csv)、[最终覆盖摘要](assets/final-summary.json)、[Job关系边](assets/job-relationship-edges.csv)、[上下文摘要](assets/context-assets.json)。assets目录还保留全量登记、Take/Track、标定/VIDAT、既有1084clip索引和只写本交付目录的审计复现脚本。缺失摘要/元数据保留null/not_checked。

本轮main隔离后端193 passed/1 skipped，前端15文件190 passed。后端原始日志为 `main-backend-targeted-tests.log` 与 `main-backend-runtime-tests.log`；前端 `frontend-targeted-tests.log` 明确是执行记录而非原始stdout。部分TestClient API验证与Mock组件验证不能代替前后端真实集成或真实视频/设备E3；本轮未运行后者。当前main CI [43670029841](https://github.com/TuIanL/bsu-pickleball/actions/runs/43670029841) 成功，但仍排除两组后端文件；整改建议详见06。

原片、备份、模型、真实数据库和业务代码保持原状；没有移动/覆盖/重编码、迁移/部署、训练/全片推理、新Change/Apply/Archive或GitHub修改。优先评审01范围、10待决和08研发建议，再单独批准下一步实施。
