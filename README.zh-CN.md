# KKS Motion Lab

**[直接把这份免安装工作流发给你的 Agent](START_HERE.md)**　·　[下载主分支 ZIP](https://github.com/AriannaHeartbe1l/kks-motion-lab/archive/refs/heads/main.zip)

[English](README.md) · [glm 1.2.10 发行页](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/tag/glm-v1.2.10) · [安装与回退](docs/glm.md)

定位服装穿模发生的原帧，比较改动前后的模型，再把需要复看的部位和帧号带回恋活 Sunshine 本体。

**找角色卡请下载 [glm 1.2.10 完整安装包](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip)**。内含长短裙两套服装、角色卡和五个配套插件。外部依赖见[安装说明](docs/glm.md)。

## 30 秒跑一个复查案例

在仓库根目录使用 Python 3.11 或更新版本。核心命令只用标准库，无需启动游戏。

```sh
python -m kks_motion_lab demo --html review.html
python -m kks_motion_lab compare examples/before.json examples/after.json
```

用浏览器打开 `review.html`。合成样例有五个采样帧，最值得回看的有三个。

| 原帧 | 修前相交面配对 | 修后相交面配对 | 结果 |
| ---: | ---: | ---: | --- |
| 7 | 2 | 0 | 起始折叠处已分开 |
| 15 | 12 | 0 | 原峰值已消除 |
| 28 | 0 | 1 | 回程新增穿模 |

只看总数容易漏掉第 28 帧。保留原帧号，可以直接回到有问题的姿势。

## 从动作库到实机复查

| 环节 | 代码入口 |
| --- | --- |
| 动作库 | [KCP1 索引、骨表、绑定与分片校验](kks_motion_lab/pack.py) |
| 运行姿态 | [按完整骨路径匹配，校验时间与四元数](kks_motion_lab/pose.py) |
| 建模与采样 | [Blender 导出两个变形后的网格](adapters/blender_export.py) |
| 穿模定位 | [三角面包围盒树](kks_motion_lab/geometry.py) · [逐帧比较](kks_motion_lab/scan.py) |
| 结果回看 | [离线 HTML 报告](kks_motion_lab/report.py) · [命令与示例](examples/README.md) |
| 角色安装 | [glm 整包与六个安装文件校验](adapters/verify_glm.py) |

```sh
python -m kks_motion_lab scan examples/before.json --json
python -m kks_motion_lab align examples/clip.json examples/capture.json --out aligned.json
python -m kks_motion_lab pack PATH_TO_LIBRARY --deep
python -m unittest discover -s tests
```

`pack` 读取已有 KCP1 目录。游戏及第三方 MOD 的动作原件不随库提供。

## 怎样验收

先看 KKS 本体，工作室用于补查。范围限角色自带服装与配饰。复看目标帧、相邻部件、重载和回正。数值检测只统计所采帧的三角面穿越，遮挡、帧间物理、贴边、共面重叠和完整包裹仍需另查。

[MIT 许可证](LICENSE)适用于仓库中的工具源码、文档和合成示例。单独发布的角色包及第三方依赖不在此授权范围内。
