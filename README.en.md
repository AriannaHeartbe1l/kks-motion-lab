# KKS Motion Lab

**[Start with an agent-ready brief in Simplified Chinese](START_HERE.md)** · [Download the repository](https://github.com/AriannaHeartbe1l/kks-motion-lab/archive/refs/heads/main.zip)

[简体中文](README.md) · [glm 1.2.10 for Windows](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/tag/glm-v1.2.10) · [Setup and rollback](docs/glm.md)

Find the original animation frames where a garment crosses a second surface. Compare a revision with its baseline, check the motion data that drove it, and take a short list of frames back to Koikatsu Sunshine.

**Looking for the character?** [Download glm 1.2.10](https://github.com/AriannaHeartbe1l/kks-motion-lab/releases/download/glm-v1.2.10/glm-KKS-1.2.10-3D.zip). The player ZIP contains the card and five matching plugins. The [setup guide](docs/glm.md) lists the external dependencies.

## Give this to your agent

Attach [START_HERE.md](START_HERE.md) and a short description or reference image. This planning step requires no installation. For an example of a game-only request, see the [worked brief](docs/agent-example.md).

> Follow the attached workflow in English. Preserve the expression and silhouette in my reference. Start with front, three-quarter and side views of the same head. Use the existing KKS editor first. Record which details are guesses, which parts need custom assets and which poses still need to be checked in the main game.

## Production workflow

[Character setup](docs/modeling.md) · [Motion checks](docs/motions.md) · [Main-game automation](docs/runtime.md) · [Debugging checklist](BUGS.md) · [Visual acceptance](docs/review.md) · [Review CSV](examples/review.csv)

The detailed workflow is in Simplified Chinese. Ask your agent to follow the brief in your preferred language. A description or one reference image is enough to plan the first pass. Additional tools depend on the target format.

## Motion library

[Eight authored test motions](examples/qc) · [Frame guide and commands](docs/motions.md) · [KCP1 reader and writer](kks_motion_lab/library.py)

Check 488 frames on a synthetic 20-joint skeleton, or use your own local library. The fixtures cover breathing, left and right knee lifts, a squat, a reach, a twist, a turn with a hold and an in-place walk.

## Extract and drive the main game

Your agent builds the character and makes any mesh, weight or physics changes. The tools collect evidence for those decisions. Set `$game` to the game directory and `$card` to the KKS card in PowerShell. Use new output folders.

```powershell
python -m kks_motion_lab extract "$game" --inventory
python -m pip install ".[extract]"
python -m kks_motion_lab extract "$game" --out motions-local
python -m kks_motion_lab regress motions-local --all --prepare-only --out plan-all
python -m kks_motion_lab regress motions-local --game "$game" --card "$card" --take 1 --out first-run
```

The extractor reads installed v1 female motion bundles and matching ZIPMOD entries. Use `--native-only` to skip mods. Live runs require Windows KKS, BepInEx 5, the card's dependencies and a C# compiler. The launcher compiles the bundled source against your game, runs the main executable in batch mode, checks receipts and removes its unchanged temporary driver after exit.

Start with `first-run/renderers.tsv`, select two active surfaces using `--pair`, and compare identical selections with `--baseline`. Recheck existing evidence with `review-run`. See the [walkthrough](docs/runtime.md) and [28 troubleshooting cases](BUGS.md). The driver has been compiled against game references and tested with synthetic data and a simulated player. Validation in a Windows KKS installation is pending. Review flagged frames visually in the main game.

## Try a regression in 30 seconds

Clone or download this repository. From its root, run these commands with Python 3.11 or newer. The core uses only the standard library.

```sh
python -m kks_motion_lab pack examples/qc --deep
python -m kks_motion_lab compare examples/before.json examples/after.json
```

| Source frame | Before | After | What to inspect |
| ---: | ---: | ---: | --- |
| 7 | 2 | 0 | The initial fold clears |
| 15 | 12 | 0 | The previous peak clears |
| 28 | 0 | 1 | A new crossing appears during recovery |

The comparison checks each sampled frame separately. A lower total can hide a new defect. The five sampled frames in this example are synthetic.

## Tools

| Task | Entry point |
| --- | --- |
| Inspect a model or two variants | [GLB rig, geometry and morph differences](kks_motion_lab/model.py) |
| Check a local motion library | [KCP1 index, reference pose, bindings and shard validation](kks_motion_lab/pack.py) |
| Align a runtime capture | [Bone paths, original times and quaternion sign handling](kks_motion_lab/pose.py) |
| Export two deformed surfaces | [Blender adapter](adapters/blender_export.py) |
| Locate crossings | [Refitted triangle trees](kks_motion_lab/geometry.py) and [frame comparisons](kks_motion_lab/scan.py) |
| Review results | [Offline HTML report](kks_motion_lab/report.py) · [Examples](examples/README.md) |
| Check the player download | [glm integrity checker](adapters/verify_glm.py) |

```sh
python -m kks_motion_lab scan examples/before.json --json
python -m kks_motion_lab align examples/clip.json examples/capture.json --out aligned.json
python -m kks_motion_lab sample examples/qc squat --frames 0 15 30 45 60 --out focus.json
python -m unittest discover -s tests
```

The `pack` command reads a local KCP1 directory. Game and mod motions are not bundled. See [examples](examples/README.md) for the formats and Blender command.

## Interpretation

Use the main game for visual acceptance. Studio is an additional view. Test the character's own outfits, reloads and recovery poses. A scan counts proper triangle crossings at sampled frames. Occlusion, physics between samples, tangency, coplanar overlap and full containment require separate checks.

The [MIT license](LICENSE) covers repository tools, documentation and synthetic examples. The separately distributed character package and third-party dependencies are outside that grant.
