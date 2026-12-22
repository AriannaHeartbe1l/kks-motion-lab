# KKS Motion Lab

**简体中文** · [English](README.en.md) · [glm 1.2.10 发行页](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/tag/glm-v1.2.10) · [安装与回退](docs/glm.md)

把角色设定或参考图交给自己的 Agent。Agent 负责建模和返修，仓库提供从本地游戏提取动作、驱动 Koikatsu Sunshine 本体回放和逐帧比较的工具。

**[建库与本体回归](docs/runtime.md)**　·　**[独立 Bug 清单，28 个调试场景](BUGS.md)**　·　[本体目视验收](docs/review.md)

## 直接发给 Agent

**[打开免安装工作流](START_HERE.md)**　·　[看一份填写示例](docs/agent-example.md)　·　[下载完整工具源码](https://github.com/AriannaHeartbe1l/kks-motion-lab/archive/refs/heads/main.zip)

把下面这段和参考图一起发给 Agent，改掉角色描述即可。生成建模方案无需安装任何工具。Agent 读不了 GitHub 时，直接附上 `START_HERE.md`。

> 请阅读 https://github.com/AriannaHeartbe1l/kks-motion-lab/blob/main/START_HERE.md ，按这套流程做我的角色。保留参考图的眼型、发型和服装配色，先出正面、斜侧、侧面的头部方案，再做比例初模。重点检查抬膝、转身和换装恢复。给我中间结果，注明还没有做过的实机检查。

| 你手上的材料 | Agent 应从哪里开始 |
| --- | --- |
| 一句话、单张图、三视图或现成模型 | [选制作路线，拆出脸、比例、服装与骨架](docs/modeling.md) |
| 已有游戏和角色卡，准备自动回放 | [提取本机动作，先播一段，再按套装、网格对和原帧回归](docs/runtime.md) |
| 已有初模，准备检查穿模 | [按动作 ID 和原帧复查](docs/motions.md) |
| 已经进游戏，出现身体错位、衣片漂移或回正失败 | [本体复验与 16 步换装检查](docs/review.md) · [复查记录模板](examples/review.csv) |

只用游戏本体时，Agent 先按角色编辑器现有能力给方案。自建网格和依赖插件的角色包走单独的接入流程。

**找角色卡请下载 [glm 1.2.10 完整安装包](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip)**。内含长短裙两套服装、角色卡和五个配套插件。外部依赖见[安装说明](docs/glm.md)。

## 动作库

[8 段自制检查动作](examples/qc)　·　[动作 ID 与重点帧](docs/motions.md)　·　[建库与读取代码](kks_motion_lab/library.py)

内含呼吸、左右抬膝、下蹲、双臂上举、扭腰、转身急停与原地行走，共 488 帧。Agent 可以直接按照动作表安排复查，也能读取实际分片。已备好本地动作库时，可按完整 ID 和原帧取样。

## 从本机游戏建库和自动回归

[完整操作步骤](docs/runtime.md) · [提取器](kks_motion_lab/extract.py) · [Windows 启动器](kks_motion_lab/replay.py) · [本体驱动源码](kks_motion_lab/runtime) · [逐帧比较](kks_motion_lab/results.py)

以下命令从仓库根目录运行。PowerShell 变量 `$game` 指向游戏目录，`$card` 指向实际 KKS 角色卡。每次用新的输出目录。

```powershell
python -m kks_motion_lab extract "$game" --inventory
python -m pip install ".[extract]"
python -m kks_motion_lab extract "$game" --out motions-local
python -m kks_motion_lab regress motions-local --all --prepare-only --out plan-all
python -m kks_motion_lab regress motions-local --game "$game" --card "$card" --take 1 --out first-run
```

- 提取覆盖本机 v1 女角动作目录和匹配的 ZIPMOD，`--native-only` 可只读本体。UnityPy 用于解析游戏资源。
- 自动回归需要 Windows KKS、BepInEx 5、卡片依赖和 C# 编译器。先核对首段的 `renderers.tsv`，再用 `--pair` 测指定网格，用 `--baseline` 对照旧版。支持单段、分片与全库播放。
- 通用驱动已通过游戏引用编译与模拟流程测试，Windows 本体实测仍待完成。结果留出目视复验，由使用者的 Agent 根据 [Bug 清单](BUGS.md) 调整模型并复跑。

## 30 秒跑一个复查案例

在仓库根目录使用 Python 3.11 或更新版本。核心命令只用标准库，无需启动游戏。

```sh
python -m kks_motion_lab pack examples/qc --deep
python -m kks_motion_lab compare examples/before.json examples/after.json
```

第一条检查自制动作库，第二条比较两个网格版本。五个采样帧中有三个值得回看。

| 原帧 | 修前相交面配对 | 修后相交面配对 | 结果 |
| ---: | ---: | ---: | --- |
| 7 | 2 | 0 | 起始折叠处已分开 |
| 15 | 12 | 0 | 原峰值已消除 |
| 28 | 0 | 1 | 回程新增穿模 |

只看总数容易漏掉第 28 帧。保留原帧号，可以直接回到有问题的姿势。

## 从初模到实机复查

| 环节 | 代码入口 |
| --- | --- |
| 初模指导与服装变体核对 | [比较两份 GLB 的网格、骨架、形态和部件变化](kks_motion_lab/model.py) |
| 本体提取与回归 | [提取动作](kks_motion_lab/extract.py) · [回放计划](kks_motion_lab/plan.py) · [本体驱动](kks_motion_lab/runtime) · [回归报告](kks_motion_lab/results.py) |
| 动作库 | [KCP1 索引、骨表、绑定与分片校验](kks_motion_lab/pack.py) |
| 运行姿态 | [按完整骨路径匹配，校验时间与四元数](kks_motion_lab/pose.py) |
| 模型采样 | [Blender 导出两个变形后的网格](adapters/blender_export.py) |
| 穿模定位 | [三角面包围盒树](kks_motion_lab/geometry.py) · [逐帧比较](kks_motion_lab/scan.py) |
| 结果回看 | [复查报告](kks_motion_lab/report.py) · [命令与示例](examples/README.md) |
| 角色安装 | [glm 整包与六个安装文件校验](adapters/verify_glm.py) |

```sh
python -m kks_motion_lab scan examples/before.json --json
python -m kks_motion_lab align examples/clip.json examples/capture.json --out aligned.json
python -m kks_motion_lab sample examples/qc squat --frames 0 15 30 45 60 --out focus.json
python -m unittest discover -s tests
```

`pack` 读取已有 KCP1 目录。游戏及第三方 MOD 的动作原件不随库提供。

## 怎样验收

先看 KKS 本体，工作室用于补查。范围限角色自带服装与配饰。复看目标帧、相邻部件、重载和回正。数值检测只统计所采帧的三角面穿越，遮挡、帧间物理、贴边、共面重叠和完整包裹仍需另查。

[MIT 许可证](LICENSE)适用于仓库中的工具源码、文档和合成示例。单独发布的角色包及第三方依赖不在此授权范围内。
