# 从 KKS 建库，到本体动作回归

[首页](../README.md) · [Bug 清单](../BUGS.md) · [离线动作与格式](motions.md) · [本体目视复验](review.md)

适用于已经有角色卡、准备验证自带服装和动作的 Agent。`extract` 读本机安装的动作资源，`regress` 启动一次独立的 KKS 本体进程，`review-run` 按套装、动作 ID 和原帧复核两轮记录。模型制作、权重和物理参数的调整由使用者的 Agent 根据证据完成。

## 先选入口

| 手边条件 | 建议先跑 | 产出 |
| --- | --- | --- |
| 只有仓库和 Python 3.11+ | `regress examples/qc --all --prepare-only --out plan-demo` | 8 段、488 帧的预演计划 |
| 有本地游戏资源 | `extract` 盘点，随后提取 | KCP1 分片、骨表、索引、来源和缺项清单 |
| 已有 KCP1 库 | `pack --deep`，随后预演 | 结构与选中记录的校验结果 |
| Windows 上有可用的 KKS、BepInEx 5 和角色依赖 | `regress --take 1`，先查卡和活动网格 | 游戏本体帧尾记录与渲染器清单 |
| 已有可重复的问题和修改版 | 相同选择加 `--baseline` | 新增异常、改善帧、未覆盖项和待回看的原帧 |

**验证进度**　当前通用驱动已用 KKS、Unity 和 BepInEx 引用编译，并完成合成资源、跨语言数值对照和模拟进程测试。Windows 游戏本体和完整安装库仍待现场复验。建议首次运行先测一段，再扩大范围。

## 1　离线预演

从仓库根目录运行。每次选择一个尚不存在的输出目录，父目录需要已存在。

```sh
python -m kks_motion_lab regress examples/qc --all --outfits 0 1 --frames 15 30 45 --prepare-only --out plan-demo
```

预期 `launched=false`、`expectedSteps=976`、`expectedRows=48`。两套服装各播 488 帧，每段只记 3 个原帧。自制示例用 20 根测试骨，适合检查计划和数据格式。本体回放需要以 `cf_j_root` 为根的 KKS 骨表。

## 2　从本机提取 v1 动作库

以下示例用 PowerShell。将 `$game` 设为含 `KoikatsuSunshine.exe` 的目录，输出放在游戏目录外。示例假定仓库与游戏目录相邻，已有游戏资源副本也可用于提取。

```powershell
$game = (Resolve-Path '..\Koikatsu Sunshine').Path
$pack = Join-Path $PWD 'motions-local'
python -m kks_motion_lab extract "$game" --inventory
```

盘点只用 Python 标准库。实际提取使用 UnityPy。建议由 Agent 在项目环境里准备一次，已有兼容版本可以直接使用。

```powershell
python -m pip install ".[extract]"
python -m kks_motion_lab extract "$game" --out "$pack"
python -m kks_motion_lab pack "$pack" --deep
```

| 本地来源 | 范围 |
| --- | --- |
| `abdata/chara/oo_base.unity3d` | `p_cf_body_bone/cf_j_root` 下的女角骨架和参考局部变换 |
| `abdata/h/anim/female/**/*.unity3d` | v1 原生女角动作包，读取各包内全部 AnimationClip |
| `mods/**/*.zipmod` | 默认加读包内路径含 `anim` 和 `/female/` 的 Unity3D 资源。只读原生资源可加 `--native-only` |

这里的全库指当前安装中上述 v1 范围。男角、日常场景其他目录、工作室姿势和未安装资源在本范围之外。ZIPMOD 是按本机文件盘点的，某个包能被读取与 Sideloader 在运行中实际选中它是两件事。

- `index.json` 保留完整 ID、来源分片、原始对象 ID、帧率、帧数、绑定数、记录指纹和解压后偏移。`skeleton.json` 存骨表，`data/*.bin.gz` 存原曲线。分片内按对象 ID 排序。
- `extraction.json` 记录范围、成功数、空动作、未知绑定和读取错误。`errors.local.json` 可查到损坏包或失败对象。`clips.local.json` 和 `sources.local.json` 用于在本机找原名、控制器与来源。控制器读取失败和曲线失败分别计数。
- `SHA256SUMS.txt` 记录提取产物指纹。遇到坏包会保留已读结果并返回 3。建议先检查缺项，再决定用哪一批作基线。空动作保留索引位置，没有回放帧。空条目同时缺少两种采样率时沿用 v1 的 30 Hz 占位值。未知骨路径单独计数。
- 动作 ID 依赖当前资源集合和排序。换包后建议保留旧库，另建一批，用记录指纹核对同一动作。

## 3　Windows 本体首轮

建议在可加载这张卡的 KKS 测试副本上运行。驱动使用该副本的 `BepInEx/core/BepInEx.dll`、`BepInEx/plugins` 和 `KoikatsuSunshine_Data/Managed`。需要的角色组件和身体资源随卡而定。已有的 [glm 安装说明](glm.md) 可以用来核对 glm 1.2.10。

启动器优先找 Windows 的 .NET Framework C# 编译器，其次找 .NET SDK。也可用 `--compiler` 指定 `csc.exe` 或配合 `dotnet` 使用的 `csc.dll`。编译引用均取自当前游戏，仓库只附驱动源代码。

```powershell
$card = Join-Path $game 'UserData\chara\female\KKS_F_glm.png'
python -m kks_motion_lab regress "$pack" --take 1 --prepare-only --out plan-first
python -m kks_motion_lab regress "$pack" --game "$game" --card "$card" --take 1 --outfits 0 1 --out first
Get-Content -Encoding UTF8 first\summary.json
Import-Csv first\renderers.tsv -Delimiter "`t" | Where-Object active -eq '1'
```

例子使用 glm 的两个自带套装。其他卡请换成实际 PNG 和对应栏位。命令行 `0 1` 对应界面第 1、2 栏，单套可只用 `0`。驱动会核对本体返回的当前栏位。它保留卡片当前的服装层设置。[16 步换装与重载](review.md) 另行目视复查。

**首轮判断**　建议先看 `started.txt`、`rig.tsv`、`renderers.tsv` 和 `frames.csv`。确认载入角色、有效绑定、活动身体与服装路径，再看 `summary.json`。这轮主要查播放和骨骼覆盖，`hits=-1` 表示尚未测网格相交。

### 选择动作与原帧

每轮选用一种方式，先小范围复现，再做较大批次。以下命令读取本机动作 ID，可替换为已经确认的问题片段。

```powershell
$index = Get-Content -Raw -Encoding UTF8 (Join-Path $pack 'index.json') | ConvertFrom-Json
$row = $index | Where-Object { $_.frames -gt 31 } | Select-Object -First 1
$id = $row.id
$shard = $row.shard
python -m kks_motion_lab regress "$pack" --clips "$id" --frames 13 14 15 16 17 28 29 30 31 --prepare-only --out plan-focus
python -m kks_motion_lab regress "$pack" --shards "$shard" --prepare-only --out plan-shard
python -m kks_motion_lab regress "$pack" --all --prepare-only --out plan-full
```

| 选择 | 行为 |
| --- | --- |
| `--take N` | 从索引开头选至多 N 段非空动作 |
| `--clips ID ...` | 按完整 ID 选取，保留原始索引号 |
| `--shards NAME ...` | 选中指定分片内全部动作 |
| `--all` | 处理索引中的所有片段。零帧条目保留在计划中 |
| `--frames 0 15 30` | 可附在上述任一选择后。帧号从 0 开始、递增且在每个选中非空动作的范围内。回放仍按顺序走完整段，只有指定帧写入表格 |

全库运行可先按分片估算总耗时和剩余空间。默认启动时限为 3,600 秒。下面是整库运行示例，时限可按预演的步数和首批速度调整。

```powershell
python -m kks_motion_lab regress "$pack" --game "$game" --card "$card" --all --outfits 0 1 --timeout 86400 --out full-run
```

## 4　测一对网格，比较修前修后

从 `first/renderers.tsv` 选同一套装下两条活动网格路径。名称唯一时可直接用短名。`@body` 指向当前 `rendBody`，自定义身体接管显示时建议用实际路径。若两套裙子节点名不同，可按套装分别跑。

把 `$garment` 换成清单内的活动路径，`$newCard` 换成候选卡。也可改成裙摆和袖口两个明确路径。使用相同卡、只调整外部组件时，建议另记组件版本和改动项。

```powershell
$garment = '在此填写活动衣片路径'
$newCard = (Resolve-Path '.\candidate.png').Path
python -m kks_motion_lab regress "$pack" --game "$game" --card "$card" --clips "$id" --outfits 0 --pair '@body' "$garment" --out before-run
python -m kks_motion_lab regress "$pack" --game "$game" --card "$newCard" --clips "$id" --outfits 0 --pair '@body' "$garment" --baseline before-run --out after-run --fail-on-regression
python -m kks_motion_lab review-run after-run --baseline before-run --out comparison
Import-Csv comparison\findings.csv | Where-Object regressions
```

`review-run` 可离线复核已有报告，省略 `--out` 时只打印结果。它核对回执、计划、文件指纹、每一行的套装和原帧。比较要求动作库、选段、帧号、套装顺序、网格选择、控制器、驱动源码及游戏构建一致。角色卡允许不同，报告会记录两次卡的指纹。

- 默认曲线路径在本体内按原帧率写入已绑定的局部位置、四元数和缩放。每段从该套装的初始变换恢复，未绑定通道保留角色值。在帧尾读取实际姿态。不同动作间的物理历史仍可能影响结果，建议用相同的播放顺序，问题段再单独复跑。
- `--pair` 在测量帧对两个活动的 SkinnedMeshRenderer 执行 BakeMesh，在同一坐标系计算非共面三角面内部相交配对。`flat` 记录两侧退化面数量。相交计数适合定位原帧，换了网格密度时还需对照形状和可见性。
- `delta` 是已映射通道相对于原动作姿态的最大分量差，旋转考虑四元数正负号。`--delta-tolerance` 默认 0.001，控制前后两轮增量提示。它混合了位置、旋转、缩放，不能直接换算成毫米。
- `bound / unmapped / ignored` 分别为可驱动、在运行骨架缺失、源路径或属性未处理的绑定数。`renderers / changed` 统计载入套装时列出的活动网格及相对初始状态有变化的数量。`bodyVertices / bodyVisible` 对应 `rendBody` 的顶点数和渲染器开关，实际画面还受遮罩和材质影响。

## 5　用指定控制器复现单个动作

适合核对状态机和 IK 对姿态的影响。先从 `clips.local.json` 找该片段的控制器名，再用本机已经确认的单片段状态短名。控制器名与状态名分别来自两处。示例中的 `$id` 需要对应具有可用控制器的动作。

```powershell
$mapping = Get-Content -Raw -Encoding UTF8 (Join-Path $pack 'clips.local.json') | ConvertFrom-Json
$mapping.clips.$id
$controller = $mapping.clips.$id.controllers[0]
$state = '在此填写已核实的状态短名'
python -m kks_motion_lab regress "$pack" --game "$game" --card "$card" --clips "$id" --controller "$controller" "$state" --out native-state
```

需要测试 IK 时，再加 `--ik` 并换用新输出目录。驱动请求本体的 MotionIK 数据，逐帧核对状态、播放时间和实际片段。映射缺失、状态混合或 IK 配置加载失败时会留下错误。`ik=1` 表示该采样时刻启用，`0` 表示未启用，`-1` 表示没有请求。两种播放路径各自建基线。旧版 KCP1 缺少本地映射时，可以直接用曲线路径，或从本地资源重建映射。

## 6　查看报告和处理异常

| 文件 | 用途 |
| --- | --- |
| `plan.json`、`jobs.tsv`、`bones.tsv` | 选中片段、源记录偏移、骨表和预期数量 |
| `driver.txt`、`run.json`、`build/`、`compiler.log` | 本次本机参数、运行标识、指纹、临时驱动副本与编译日志 |
| `unity.log`、`started.txt`、`progress.tsv`、`failure.txt` | 定位启动和中断位置。进度行表示刚进入该动作，失败时另写错误文件 |
| `rig.tsv`、`renderers.tsv`、`frames.csv` | 运行骨映射、套装加载后的渲染器清单和帧尾测量 |
| `receipt.txt`、`summary.json`、`findings.csv` | 核对完成步数和原帧，定位需目视复看的具体动作、套装与帧 |

`status=measured` 表示运行数据已通过行数与顺序检查。`visualReview=pending` 留给使用者的 Agent 在本体里做目视复验。`--fail-on-hit` 用于指定网格对，`--fail-on-regression` 需要有基线。每帧分别查新增相交、姿态偏差增加、骨覆盖下降、活动渲染器变化、身体丢失、IK 关闭和退化面增加。

| 退出码 | 含义 |
| --- | --- |
| 0 | 命令完成，未触发所选失败条件。预演仍然只是计划 |
| 1 | 触发指定的相交或回归条件 |
| 2 | 参数、文件、编译、启动、运行或回执校验失败 |
| 3 | 发现读取缺项或运行覆盖不足，优先于 1 返回。建议同时查 `regressed` 和 `issuesByFrame` |

启动前会检查已有 KKS 进程和同名插件。驱动临时放入 `BepInEx/plugins/KksMotionLab.Replay.dll`，只响应匹配的批处理任务。正常退出后启动器移除本轮未被修改的临时副本。要中断可在本轮输出目录创建名为 `stop` 的空文件。若进程未退出或驱动文件被改动，启动器会保留它并给出路径。建议先核实 PID 和指纹，再处理该副本。

本地映射、动作分片、角色卡、驱动参数及游戏日志建议保留在测试机。交给建模 Agent 的重点是实际身体、两条网格路径、动作 ID、异常前后原帧和同机位观察。参见 [Bug 清单](../BUGS.md)。

## 7　复查工具本身

```sh
python -m unittest discover -s tests
```

只装 Python 时运行标准库测试。有 UnityPy 时再用自制 LZ4 UnityFS 资源检查原生目录、ZIPMOD、零帧记录和损坏分片。有可用 .NET SDK 时还会编译独立的 C# 测试，逐值对照 Python 解码结果，并复查相交和退化面。以上测试都无需启动游戏。
