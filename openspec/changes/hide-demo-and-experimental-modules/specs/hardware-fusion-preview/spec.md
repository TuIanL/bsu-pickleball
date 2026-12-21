## REMOVED Requirements

### Requirement: Phase-two hardware preview labeling

**Reason**: `/hardware` 在 v1.0 重定向到比赛库，不能继续要求用户访问硬件融合预览页。
**Migration**: 若未来重新开放硬件预览，需另行提出可访问路由与数据来源规格。

### Requirement: Sensor metric display

**Reason**: v1.0 不展示硬件预览中的模拟传感器指标。
**Migration**: 后续若开放此能力，应明确模拟/真实传感器数据来源后再恢复要求。

### Requirement: Sweet-zone visualization

**Reason**: v1.0 隐藏硬件预览页及其模拟甜区图。
**Migration**: 后续硬件预览重新开放时恢复并标注数据来源。

### Requirement: Visual and sensor fusion narrative

**Reason**: v1.0 不展示硬件页面上的视觉与传感器融合叙事。
**Migration**: 后续重新开放预览页时按新的产品范围提出要求。

### Requirement: Future data replacement path

**Reason**: 该独立硬件预览数据契约不适用于 v1.0 隐藏页面。
**Migration**: 硬件页面重新开放时再定义实时数据替换接口。

### Requirement: Dedicated hardware fusion page

**Reason**: `/hardware` 在 v1.0 不可达，且应用内不再提供入口。
**Migration**: 未来若开放独立硬件融合页，需通过新变更恢复页面和入口规格。
