## ADDED Requirements
### Requirement: 嵌套检测不重复占位
同机位同帧嵌套分身 SHALL 只计一人，禁止重复锁定、持有 global、晋升或替换占位。
#### Scenario: 落脚点冲突
- **WHEN** 联合层同时收到嵌套框
- **THEN** 优先保留与对侧机位场地位置一致的框，真实部分重叠或前后站立者保持独立
