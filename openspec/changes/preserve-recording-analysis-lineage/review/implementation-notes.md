## 外接卷与冻结定位

为覆盖休眠唤醒，diskutil 查询超时设为 30 秒。仅缓存成功的 UUID，以挂载点和 st_dev 为键，有效期 60 秒。每次解析仍检查根、路径边界、挂载和设备号，并比对冻结的 volumeId。相同设备号快速复用时，UUID 变化最多延迟 60 秒发现。

按控制库和 Job ID 缓存解码结果，删除时失效。Take 根登记另做有界缓存。两者都检查 SQLite 主文件和 WAL 的文件状态变化，避免忽略登记迁移或其他进程的删除。Session 登记仍实时读取。历史缺字段、查询失败不缓存。

## Windows 卷身份

CPython 3.11 的 WindowsPath 不支持 is_mount。每次先用 GetVolumePathNameW 取实际挂载根，再按根缓存 GetVolumeNameForVolumeMountPointW 返回的持久卷 GUID，最长 60 秒。同一挂载根快速换卷可能在缓存到期后才被发现。仅缓存有效 GUID，每次仍比对冻结位置。包括网络共享在内，无法证明卷身份时返回 location_unavailable，不以盘符、卷标或目录存在代替。相对键保留跨平台的正斜杠格式，解析交给 pathlib；Windows 文件名额外拒绝备用数据流、保留设备名及尾点、尾空格别名。
