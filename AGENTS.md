# KKS Motion Lab

先读 [中文工作流](START_HERE.md) 和 [Bug 清单](BUGS.md)。角色建模及穿模、形变返修由使用者的 Agent 根据参考和本体复现结果完成。默认只检查角色自带服装与配饰。游戏本体优先，工作室补充观察。

有本机游戏资源时，按 [回归指南](docs/runtime.md) 盘点与提取。先预演，再用一段动作核对卡片和活动网格。建议按相同的动作来源、套装、原帧、回放路径和网格选择比较两轮。自动报告保留 `visualReview=pending`，实际目视结果另行记录。生成的运行文件放在仓库外或本地忽略目录中。

For a character request, start with [START_HERE.md](START_HERE.md). A short description or reference image is enough to begin. Follow the user's design, preserve approved features and keep reference files intact. Work in a new output folder. Separate offline measurements from main-game visual acceptance. Check the character's own wardrobe first. Studio is a secondary view.

For a repository change, the Python core uses the standard library. Run `python -m unittest discover -s tests` from the root. Run the optional Blender smoke test only when changing the Blender adapter. Keep real motion shards, personal mappings, cards, game files, screenshots and machine-specific configuration out of source commits. Prefer synthetic fixtures. UnityPy integration and .NET decoder tests run when the optional dependencies are available. A prepared plan or a simulated run provides no main-game visual evidence.

角色工作流可直接使用 [START_HERE.md](START_HERE.md)。生成任务书无需安装软件。工具开发与实际角色制作可分别进行。
