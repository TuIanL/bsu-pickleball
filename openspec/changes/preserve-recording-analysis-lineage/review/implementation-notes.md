## 外接卷与冻结定位

为覆盖休眠唤醒，diskutil 查询超时设为 30 秒。仅缓存成功的 UUID，以挂载点和 st_dev 为键，有效期 60 秒。每次解析仍检查根、路径边界、挂载和设备号，并比对冻结的 volumeId。相同设备号快速复用时，UUID 变化最多延迟 60 秒发现。

按控制库和 Job ID 缓存解码结果，删除时失效。Take 根登记另做有界缓存。两者都检查 SQLite 主文件和 WAL 的文件状态变化，避免忽略登记迁移或其他进程的删除。Session 登记仍实时读取。历史缺字段、查询失败不缓存。

## Windows 卷身份

CPython 3.11 的 WindowsPath 不支持 is_mount。每次先用 GetVolumePathNameW 取实际挂载根，再按根缓存 GetVolumeNameForVolumeMountPointW 返回的持久卷 GUID，最长 60 秒。同一挂载根快速换卷可能在缓存到期后才被发现。仅缓存有效 GUID，每次仍比对冻结位置。包括网络共享在内，无法证明卷身份时返回 location_unavailable，不以盘符、卷标或目录存在代替。相对键保留跨平台的正斜杠格式，解析交给 pathlib；Windows 文件名额外拒绝备用数据流、保留设备名及尾点、尾空格别名。

## 歧义与取舍

### F3 任务来源与分析产物

逐项核对本变更的 design.md、验收矩阵及增量规格。以下简称中，任务管理指 analysis-task-management，任务编排指 analysis-job-orchestration，录制桥接指 recording-analysis-bridge。

| 验收项 | 设计与增量规格 | 对本轮的约束 |
| --- | --- | --- |
| A-01 | D-01、D-12，录制桥接「创建分析任务携带归属」 | Legacy 内部快照独立持久化，公开 DTO 只给核验后允许的归属。 |
| A-03 | D-01、D-03，任务编排「无来源请求与无来源候选」 | 上传快照的 provenance=none 只在内部有意义，不能据此删除算法证据。 |
| A-32 | D-03，任务编排「完整一致的历史声明重新核验」 | 旧任务仍按登记重核验，读取产物不回填、不参与判定。 |
| A-38 | D-12，任务管理「公共分析任务来源使用显式安全投影」 | 三态和素材引用来自服务端，保留任务白名单。 |
| A-39 | D-03、D-12，录制桥接「冲突历史 Job 不归属 A 或 B」 | 不改列表筛选，产物字段不能用作 Session 凭据。 |
| A-41 | D-12，library-item-workspace「上传素材只接纳明确无录制来源任务」 | 上传归属继续核对 Registry Video 引用，不从产物推断。 |
| A-53 | D-01、D-11、D-12，任务管理「公共入口共享投影且不泄露内部字段」 | 创建、摘要、回退、报告、清单继续使用各自 DTO。所有层级保护内部记录和宿主路径。 |
| A-54 | D-07、D-11，录制桥接「伪造内部来源参数无效」、analysis-artifact-lineage「客户端路径不得获得产物定位信任」 | 不改变请求模型和定位流程，不回显伪造路径，异常文本保持严格过滤。 |
| A-55 | D-12，任务管理「来源不可证的历史任务保持可读」 | 保留按 ID 访问合法结果和报告的能力，不改归属或历史文件。 |

规格没有给算法产物规定通用字段黑名单。依据 A-53 和既有检测 JSONL 断言，遇到明确嵌入的 AnalysisJobRecord、recordingSourceSnapshot、trustedArtifactLocation、trustedSource 仍移除整个容器。独立出现的 provenance、declaredBy、viewBindings 保留。路径键和 internal_message 按大小写、下划线归一后删除，其他字符串仅替换宿主路径，保留 /api/、/assets/、/static/ 公共引用和 missing_view_bindings 等原因码。整条文本隐藏限于日志、运行轨迹和异常出口（含嵌套日志字段）。Modular 内容沿用 ArtifactStore 校验和既有异常栈过滤，清单仍走任务侧投影。

### F4 文件预检与耗时

对已经受控定位的 JSON 检查原始字节。任何正反斜杠、NUL、NaN、Infinity 都进入慢路径。正反斜杠覆盖绝对路径、file URI、盘符、UNC 及 JSON 转义，NUL 防止宽字符编码绕过。无转义时，bytes.translate 统一 ASCII 大小写并去下划线，预编译 bytes 正则检查引号、键名和冒号，键集合与慢路径共用。宁可让带公共 URL 或 Unicode 转义的文件多做解析。JSONL 按约 1 MiB 的完整行组预检，存在命中时逐行复检并只解析命中行。未命中走 FileResponse，含敏感内容时不对原文执行 Range。预检依赖已发布文件在单次响应期间保持稳定，不缓存跨请求判定。

双摄 overlay 仅在可能是旧 v1 时检查修复条件。球路优先使用新鲜紧凑文件，缺失或过期时仍须裁剪完整证据里的 diagnostics，不能直接发送原文件。分片只检查所选分片。预检仍需顺序扫描文件，JSON 预检会临时分配原始字节及归一化副本。

在同一 worktree、指定 Python 3.11 和临时目录下，通过 FastAPI TestClient 请求 fused-player-overlay 路由，模拟任务查找和存储定位，不启动监听。合成 v2 文件 24,295,065 字节，215,000 帧，每帧一个含 player_id、provenance=offline_refinement 和 bbox 的球员。各预热一次，再取三次完整响应的中位数（包括接收响应体）。改前 10.1735 秒（10.4337、10.1735、9.7964），返回 16,985,065 字节；改后 0.3826 秒（0.4567、0.3826、0.3683），原样返回 24,295,065 字节，约快 26.6 倍。改后同轮直接 FileResponse 对照 0.1470 秒。此结果只反映本机合成夹具，不能直接推算外接盘或整场耗时。

### 真实产物复核（2026-12-13）

只读核对 7 月 20 日 take 的旧任务 job-faf852782a，共 19 个 JSON 产物。overlay（23.8 MB）、球员轨迹（26.4 MB）、展示诊断（16.5 MB）、球路播放（4.2 MB）和单机位 overlay（5.1 MB）都走直出，预检耗时 0.04–0.21 秒。其余文件因含斜杠走慢路径，最大的 result.json 用时 0.2 秒以内。各产物的 provenance 一个都没有删。result.json 只删内部消息和媒体、sidecar 路径，产物路径替换为 <path>。

复核还发现：本轮放宽的路径正则会把“双视频 / 双标定 / 同步信息检查通过”吞成“双视频 <path>”。这句是双摄任务的阶段说明。已改为斜杠后紧跟空白时不算路径起点，带空格的真实路径仍整段隐藏，并补了回归测试。
