## MODIFIED Requirements

### Requirement: RTMPose model configuration

后端 SHALL 为真实上传视频任务提供可加载已配置 RTMPose runtime、model config、checkpoint 或导出模型的姿态引擎；启用姿态且资源可用时 SHALL 为符合条件的真实任务运行。本条既有行为与场景 SHALL 适用于 `analysisEngine=legacy_v1`（含未声明 engine 的历史任务）。`modular_v1` SHALL 遵循独立的冻结计划与运行清单合同。任务创建 SHALL NOT 要求或生成 demo Job。

#### Scenario: RTMPose 资源已配置

- **WHEN** 姿态已启用且配置的 RTMPose runtime、model config、checkpoint 或导出模型可用
- **THEN** 后端 SHALL 懒初始化姿态引擎供 Pipeline 使用

#### Scenario: RTMPose 资源缺失

- **WHEN** 姿态已启用但无法找到或加载已配置的 RTMPose 资源
- **THEN** 姿态阶段 SHALL 明确报告 skipped 或 failed，不宣称骨架叠加可用

#### Scenario: 轻量模式导入姿态模块

- **WHEN** 禁用姿态时导入后端模块
- **THEN** 导入 SHALL 成功，且不要求模型文件、GPU 或重型姿态 runtime 初始化

#### Scenario: 姿态推理被主动禁用

- **WHEN** 真实视频任务完成且配置禁用了姿态
- **THEN** 后端 SHALL 报告 RTMPose 已禁用，不将缺少骨架解释成检测或过滤失败
