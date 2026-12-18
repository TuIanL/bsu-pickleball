# Spec Delta

## ADDED Requirements

### Requirement: 导入场次与采集任务分离

系统 SHALL 为每个 FieldSession 提供派生来源 `origin`：只包含预录导入素材的场次为 `prerecorded_import`，其它场次为 `capture`。采集首页的采集任务列表 SHALL NOT 显示 `prerecorded_import` 场次。

#### Scenario: 采集首页不显示导入场次
- **WHEN** 用户打开采集首页
- **THEN** 列表 SHALL NOT 包含只含导入素材的场次
- **AND** 普通采集任务的显示与操作 SHALL 不变

#### Scenario: 列表接口返回来源
- **WHEN** 客户端读取 FieldSession 列表或单个 FieldSession
- **THEN** 每个场次 SHALL 带 `origin` 字段

### Requirement: 含导入素材的场次删除保护

系统 SHALL 拒绝通过 FieldSession 删除接口删除含有预录导入素材的场次，返回 409，并提示到比赛库删除导入素材；只含该素材的场次 SHALL 由导入素材的删除流程清理。

#### Scenario: 从场次接口删除导入场次
- **WHEN** 客户端请求删除一个含有预录导入素材的 FieldSession
- **THEN** 系统 SHALL 返回 409
- **AND** 场次、CaptureTake 和受管文件 SHALL 保持不变

#### Scenario: 普通场次删除不受影响
- **WHEN** 客户端请求删除一个不含导入素材的 FieldSession
- **THEN** 系统 SHALL 按现有删除规则处理
