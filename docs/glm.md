# glm 1.2.10 · Windows / Koikatsu Sunshine

[下载完整安装包](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip) · [Release](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/tag/glm-v1.2.10) · [SHA-256](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip.sha256)

这张角色卡带长裙、短裙两套服装。下载 `glm-KKS-1.2.10-3D.zip`，保留包内的原始 PNG。封面图只用于展示。GitHub 自动生成的 Source code 压缩包只含工具源码。

## 安装

1. 准备能加载扩展卡和 BepInEx 插件的 KKS。历史测试环境使用 BepInEx 5.4.22、KKSAPI 1.36、Extended Save 19.2.1、Sideloader 19.2.1、Uncensor Selector 3.11.7 和对应依赖。游戏、第三方组件和第三方素材均需自行准备。
2. 在选择器里确认有 **SAC Puffy**（`SAC.puffy`）。分发卡为 glm 单独记录了这个选项。缺少对应资源时，历史测试中角色会改用备用身体，外观与贴合可能不同。
3. 退出游戏，把下面六个文件的旧版备份到游戏目录之外。解压到空目录，把 `BepInEx` 和 `UserData` **合并**到 `KoikatsuSunshine.exe` 所在目录。保留其他文件。安装后检查插件子目录，确保每个 glm DLL 只有一份。
4. 进 KKS 本体，读取角色，依次切换服装栏 1、2、1，检查长裙、短裙、长裙。再试屈膝、抬腿、回正、重新加载。工作室可作补查。

```text
UserData/chara/female/KKS_F_glm.png
BepInEx/plugins/KKS_glmWardrobe.dll
BepInEx/plugins/KKS_glmPhase1.dll
BepInEx/plugins/KKS_glmPhase2.dll
BepInEx/plugins/KKS_glmPhase6.dll
BepInEx/plugins/KKS_glmLayerFit.dll
```

主模型组件 Wardrobe 沿用 1.2.0，另外四个修正组件是 1.2.10，六个文件配套使用。已包含修正，无需叠加旧补丁。

## 检查与回退

- 可在 `BepInEx/LogOutput.log` 中查找 `bodyId=SAC.puffy`、`data=match` 和 `bones=100/100`。这些字段记录加载结果。请在游戏里看实际效果。
- 极端屈髋时腰部附近仍可能局部相交。历史测试覆盖两套自带服装。其他身体、第三方服装和所有动作组合未逐一验证。
- 若需回退，退出游戏，移走上列六项，恢复相应备份。保留其他角色和配置。

## Windows / English

Download the **[player ZIP](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip)**. The separate PNG is only a preview. The ZIP contains the actual character card, five matching glm plugins, a Chinese guide and a checksum list.

The tested setup used the KKS plugins listed above and the SAC Puffy body. Without that resource the card may fall back to a different body. Close the game, back up any older copies of the six files, extract to an empty folder and merge the two folders into the directory containing `KoikatsuSunshine.exe`. Preserve unrelated files. Keep one copy of each glm plugin. The Wardrobe 1.2.0 component belongs with the four 1.2.10 components.

Load the card in the main game. Check slots 1 → 2 → 1, then bend, return to rest and reload. Extreme hip flexion can still cause local clipping. Restore your six backups to revert. Game files and third-party dependencies are separate.

## 完整性检查 / Integrity check

从仓库根目录运行以下命令，路径换成下载的 ZIP。此步骤可选，需要 Python 3.11 或更新版本。脚本只读取 ZIP。

```sh
python adapters/verify_glm.py glm-KKS-1.2.10-3D.zip
```

SHA-256 · `63f20a9f6caf0d44e16270561f87f11e7dcf5dbc491ccdc2f61bb733fdb5c22e`

The repository's MIT license covers the published tool source and documentation. The separate character package and third-party dependencies are outside that grant.

## 对照本机安装目录

Windows 自带的 PowerShell 可以先检查整包摘要。把当前目录切到下载位置，再执行下面的命令。

```powershell
Get-FileHash -LiteralPath ".\glm-KKS-1.2.10-3D.zip" -Algorithm SHA256
```

已经有 Python 3.11+ 时，可以用主分支中的校验器比对安装后的六个文件。将示例目录替换成实际游戏根目录。

```powershell
python adapters/verify_glm.py ".\glm-KKS-1.2.10-3D.zip" --game ".\KKS"
```

检查只读。脚本逐项报告缺失、与分发原件不同、同名插件存在多份的情况。用户在游戏内另存或修改原卡也会改变文件摘要。请保留自行修改过的卡片。目录对比不检测 DLL 是否已被游戏加载，仍需重启、确认本体日志和画面。
