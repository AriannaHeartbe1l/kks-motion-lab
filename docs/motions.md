# 动作库 · 建库、读取与复查

[返回首页](../README.md) · [免安装工作流](../START_HERE.md) · [打开样本索引](../examples/qc/index.json)

把下表直接交给 Agent 就能安排复查。需要处理动作文件时，再用下方工具。仓库包含一套原创的 KCP1 检查动作，20 根测试骨、8 段、每段 61 帧、30 fps。第 0 和第 60 帧为起止参考。全部动作由 [motions.py](../kks_motion_lab/motions.py) 生成。

## 从本地 KKS 建库

已安装游戏资源时，可按 [本体提取和自动回归指南](runtime.md) 运行 `extract`。它从本机女角动作包和匹配的 ZIPMOD 建立完整的 v1 范围清单。收到原有 KCP1 库时，可从 `pack --deep` 开始。已制作好的角色可用 `regress` 做本体复查，遇到异常见 [Bug 清单](../BUGS.md)。

## 动作选择

| 完整 ID | 重点原帧 | 首查部位 | 复查条件 |
| --- | --- | --- | --- |
| `breath` | 0、30、60 | 领口、腰线、发尾 | 比较静止参考与恢复 |
| `knee_left` | 15、30、45 | 左裙片、袜、膝、腰饰 | 保持抬膝重载，再回正 |
| `knee_right` | 15、30、45 | 右裙片、袜、膝、腰饰 | 复看左右不对称挂点 |
| `squat` | 0、30、60 | 腰口、后裙、脚跟 | 极值周围前后各看 3 帧 |
| `reach` | 15、30、45 | 袖根、肩、手腕 | 放下双臂后检查头发和配饰 |
| `twist` | 15、45 | 腰带、后发、尾部 | 两个方向分别记录 |
| `turn_stop` | 15、16、30、45、60 | 发梢与身后挂件 | 15–45 帧为停留区间，另记真实物理余摆 |
| `walk` | 0、15、30、45、60 | 前后裙、膝、鞋袜 | 检查循环接缝，再单独看真实脚底接触 |

动作是诊断用局部骨变换。原地行走只驱动关节，未求解脚底锁定。布料、毛发与配饰物理由目标模型和运行环境计算。动态视觉效果请在 KKS 本体另行核对。实际角色骨名和参考姿态会不同。直接把这里的 20 个下标套到游戏骨架会得到错误结果。

## 用本仓库提供的分片走一遍

在仓库根目录运行，Python 3.11+，无需安装其他 Python 包。选择尚不存在的输出名。

```sh
python -m kks_motion_lab pack examples/qc --deep
python -m kks_motion_lab sample examples/qc squat --frames 0 15 30 45 60 --out squat-focus.json
python -m kks_motion_lab sample examples/qc reach --out reach.json
python -m kks_motion_lab sample examples/qc twist --out twist.json
python -m kks_motion_lab build reach.json twist.json --out my-library
python -m kks_motion_lab pack my-library --deep
```

第一条应为 8 段、488 帧、20 根骨。重点帧输出保留原号。最后一条应为 2 段、122 帧。用 `python -m kks_motion_lab fixtures --out another-library` 从零生成八段合成动作。

## 接入已有项目

| 已有输入 | 下一步 | 阻止误判的检查 |
| --- | --- | --- |
| 自制 `kk-pose-1` 片段 | `build` 写一个新目录 | 输入须为 `space=local`、`stage=clip`，同一骨表，从 0 连续编号。禁止悄悄重编号稀疏帧 |
| 本地 KCP1 目录 | `pack` 检查索引和骨表，再用 `--deep` 逐片检查 | 保留版本、索引、分片与偏移。空片段和有未映射绑定的片段独立统计 |
| 要复现的一段动作 | 从本地 `index.json` 取完整的 `id`，执行 `sample` | 传 `--frames` 指定原帧，省略时导出全部。更换动作库后不要套用旧序号 |
| 运行期采样 | `align` 读原片段和 [capture 示例](../examples/capture.json) 同结构的文件 | 目标骨路径必须唯一。检查帧率、采样时间及四元数。保留实际 IK 启用状态的独立证据 |
| 身体和衣片的逐帧顶点 | `scan` 和 `compare`，见[网格示例](../examples/README.md) | 姿态文件没有衣片几何。先在目标环境里完成骨映射、蒙皮和相应变形，才能测相交 |

把原文件保留在本地。需要他人复现时交付自己有权分享的输入及精确版本。这个仓库没有随附游戏或第三方动作原件。

## 读写边界

- `skeleton.json` 记录父级在前的骨表和参考局部位置、旋转、缩放。旋转使用 XYZW。自制样本为米制、Y 轴向上，正向为 +Z。
- `index.json` 是有序记录数组。每个 `id` 对应 `data/<shard>.bin.gz` 内**解压后**的 `off` 和 `len`。参考骨路径使用 UTF-8 字节的 CRC32 匹配。发生歧义时停止。
- KCP1 记录按小端写入魔数、元数据长度和 JSON、绑定表长度及每项 `<IBBH`，随后为三组带长度的 32 位数组。读取时按 streamed、dense、constant 累加列偏移。结构检查核对宽度、偏移、长度和未映射数。
- `sample` 支持局部位置、四元数和缩放。欧拉通道占宽度但不转成四元数。未绑定通道填参考姿态。`ignoredBindings` 包含未知路径和未处理的属性，`unknownBindings` 仅统计未知路径。两项有重叠。
- `build` 写一个 dense 分片，逐帧保存 32 位浮点 TRS。每个输入片段必须包含全部骨的完整通道。第一个片段的首帧作为目录的参考姿态，写入前请选好参考帧。建库完成后自动深检。
- `--deep` 核对记录结构，未逐帧验证视觉表现。用 `sample` 读取关键值并核对参考姿态。参考片段时间不从零开始或采样率不同的情况，需要先明确时间映射再与运行采样对齐。

## English quick start

The example library is self-authored, with eight diagnostic clips on a 20-joint rig. Use the commands above to validate it, sample original frame IDs and create a new KCP1 folder from dense local `kk-pose-1` clips. The reader supports streamed, dense and constant curves. The writer stores complete dense TRS channels. Map joint paths, axes and rest poses before applying motion to another character. Euler bindings are counted but not converted. Verify the final result in the main game.
