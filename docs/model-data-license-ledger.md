# 模型与数据来源、许可台账（PB-020）

> 盘点日期：2026-12-20。盘点对象：负责人 Mac 上的运行目录 `pre-pickleball`（main 2b0fe85）。
> 方法：只读列出 `models/` 与 `backend/` 下的权重文件，计算 SHA-256；Ultralytics 权重读取 checkpoint 内嵌的
> `date`、`version`、`license`、`train_args`（未加载模型、未改动任何文件）。
>
> **本台账只登记事实与待核实项，不构成法律结论。** “许可（声明）”一栏只抄录权重或数据集自身写明的许可，
> 未写明的标“待核实”。

## 1. 唯一权重（运行时实际会加载的）

| # | 用途 | 路径（相对仓库根） | SHA-256 | 大小 | 来源 / 训练信息 | 许可（声明） | 状态 |
|---|---|---|---|---|---|---|---|
| W1 | 人体检测（默认，`default_detector_model`） | `backend/yolo11n.pt` | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` | 5.6 MB | Ultralytics 官方 YOLO11n（COCO 预训练），checkpoint 日期 2024-09-25 | AGPL-3.0（checkpoint 内嵌声明） | 来源清楚；分发条件待核实 |
| W2 | 人体检测（`PersonDetector` 与展示模式的默认值） | `backend/yolov8n.pt` | `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36` | 6.5 MB | Ultralytics 官方 YOLOv8n（COCO 预训练） | AGPL-3.0（Ultralytics 官方权重） | 来源清楚；分发条件待核实 |
| W3 | 球检测（当前默认） | `models/ball/pickleball-ball.pt` | `cf638f6cc06e05ccad04a1e03e023d3236a353a7dd8e1bf9b016fc0dcdcc40fa` | 20.3 MB | 项目自训：以 W4 为初始权重，数据 `data/annotations/yolo/data.yaml`，50 epoch，imgsz 640，AutoDL 云训练（run `v001`），Ultralytics 8.4.134，2026-08-30 | AGPL-3.0（Ultralytics 训练产物内嵌声明） | 训练数据清单与标注来源**待核实** |
| W4 | 球检测（旧模型，回滚用；也是 W3 的初始权重） | `models/ball/tennis-ball.pt` | `4cae1d1239af94f19b9f37502ea9c0f10a82c04d22e7423bd4cf2764c6224f4e` | 20.4 MB | 自训：数据 `datasets/tracknet_yolo/data.yaml`（由 TrackNet 网球数据转换而来，按目录名推断），YOLO26s，200 epoch，imgsz 1280，2026-06-21 | AGPL-3.0（内嵌声明）；**TrackNet 数据集许可待核实** | 数据来源待核实 |
| W5 | 场地线分割（自动标定） | `models/court-line/best.pt` | `a13afa56c259c21f2dbf8a81eea5d49e84948cc3a1a5441752bfa36bc1d4140c` | 20.7 MB | 自训：YOLO11s-seg，数据 `datasets/court-line-yolo`（由 D1 转换），100 epoch，imgsz 1280，Windows 机器训练，2026-05-18 | AGPL-3.0（内嵌声明）；训练数据 CC BY 4.0（见 D1） | 与 `MODEL_MANIFEST.json` 中 SHA 一致 |
| W6 | 骨架（RTMPose-m Body8-Halpe26，26 点） | `models/rtmpose/rtmpose-m_simcc-body7_pt-body7-halpe26_700e-256x192-4d3e73dd_20230605.pth` | `4d3e73ddd31222b7b0db36caeda396af1d7630c3b5a60451bdfa99a79e8dbb90` | 55.9 MB | OpenMMLab 官方 checkpoint（下载地址见 `models/README.md`），在 Body7 等多个公开姿态数据集上训练 | MMPose 代码 Apache-2.0；**权重所用训练数据集各自的许可待核实**（部分公开姿态数据集限非商用） | 与 `MODEL_MANIFEST.json` 中 SHA 一致 |
| W7 | 比赛状态分割（`match_default` 正式包） | `models/match_state/model.pt`（另有 `model_package.json`、`training_profile.json`、`evaluation_report.json`） | `36d58e5afc93d79e911a49e257a1eae8d52293c9ee04ec6c737a596020f76671` | 132.7 MB | 项目自训：`match_state_rgb_only_r3d18_late_fusion` v`rgb_only_v1`，RGB 编码器 torchvision `r3d_18`，训练配置写明 `pretrained: true`（应为 Kinetics-400 预训练，待核实），数据清单 `msd_20260720_34782c9c7907e6ef`（7-20 自采素材） | 预训练权重与 Kinetics 数据集许可**待核实**；自采素材的授权见 §3 | 包内 SHA 与文件一致 |
| W8 | 双摄正手 / 反手（实验中） | `backend/app/resources/stroke_side_model.v1.json` | `b7ceec9a9f869ce9d257189013a39b04d86f258aac6e67e6bdb990097c48bfad` | 87,353 B | 项目自训，D5 三段视频，849 条样本，三个树模型取均值 | 自有数据，依赖 W6 骨架，球员授权待核实 | 已使用，版本 `stroke-side-xgb-20261223` |

不在本机、但代码里预留的路径：`models/pickleball-multitarget/model.pt`、`models/ball/best.pt`、注意力选主球员模型（默认关闭）。本机均不存在，v1.0 不使用。

## 2. 重复副本与非运行时文件（不计入唯一权重）

| 路径 | 说明 |
|---|---|
| `backend/yolo11n-seg.pt`（SHA `55ed65c5…e152`，6.2 MB） | Ultralytics 官方 YOLO11n-seg。后端代码中未找到引用，疑为试验遗留，待负责人确认后可移出运行目录 |
| `backend/.runtime/*/test_model_*/*.pt|*.pth|model_package.json` | 单元测试生成的 7～15 字节假文件，不是模型 |
| `models/MODEL_MANIFEST.json` | 只登记了 W5、W6 与 W7 包；W1～W4 未登记（见 §4 后续） |

## 3. 数据集与素材

| # | 名称 | 位置 | 来源 | 许可（声明） | 用于 |
|---|---|---|---|---|---|
| D1 | Pickleball Court Line v1（4112 图） | `datasets/court-line-coco/` | Roboflow Universe 用户公开数据集，2026-05-16 导出（`universe.roboflow.com/-b82ij/pickleball-court-line-wwxiy-l66du`） | CC BY 4.0（数据集 README） | W5；CC BY 要求署名，发布时需在说明中注明来源 |
| D2 | TrackNet 网球数据（转换为 YOLO 格式） | 训练机 `datasets/tracknet_yolo/`（本机未见） | 按目录名推断为 TrackNet 公开数据 | **待核实** | W4 |
| D3 | 匹克球球检测标注 | 训练机 `data/annotations/yolo/`（本机未见） | 推断为项目自采视频自标，**待核实** | 自有（待确认） | W3 |
| D4 | 比赛状态数据集 `msd_20260720_…` | 外接盘自采素材派生 | 2026-07-20 等场次自采双摄素材 | 自有；**球员肖像与使用授权待确认** | W7 |
| D5 | 动作分类数据（1084 条源标注） | `动作分类/pickleball-action-dataset`（外部目录） | 自采自标 | 自有 | 已使用（W8，849 条人工核对样本） |

## 4. 待核实与建议的后续（不在本次范围内执行）

1. **AGPL-3.0 影响**：W1～W5 均为 Ultralytics 框架权重或训练产物，checkpoint 内嵌 AGPL-3.0 声明；`ultralytics` 包本身也是 AGPL-3.0。v1.0 是负责人自用的单机版，若以后对外分发或提供在线服务，需要先确认是否需要开源相应代码或购买 Ultralytics 企业许可。**这里不下结论，交负责人或指导老师判断。**
2. RTMPose 权重（W6）的训练数据集许可逐个核对。
3. W4 的 TrackNet 数据、W3 的标注数据：找到训练机上的 `data.yaml` 与数据来源说明，补进本表。
4. W7 的 `r3d_18` 预训练来源确认（Kinetics-400），以及自采素材中球员的使用授权。
5. 把 W1～W4 的 SHA-256 补进 `models/MODEL_MANIFEST.json`（目前只登记了 W5～W7），使运行前校验覆盖全部权重。
6. `backend/yolo11n-seg.pt` 无引用，确认后可从运行目录移出。
