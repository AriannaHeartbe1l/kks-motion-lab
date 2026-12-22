"""Command line interface for offline motion review."""

import argparse
from pathlib import Path
import sys
import zlib

from . import __version__
from .library import build, sample
from .model import inspect_model
from .motions import ACTIONS, clip as synthetic_clip
from .pack import check_pack
from .pose import align
from .report import html_report, text_report
from .samples import meshes
from .scan import compare, scan
from .validation import dump, load, save_new


def parser():
    root = argparse.ArgumentParser(prog="kks-motion-lab", description=__doc__)
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    model = commands.add_parser("model", help="inspect a GLB or compare two outfit variants")
    model.add_argument("baseline", type=Path)
    model.add_argument("candidate", type=Path, nargs="?")
    demo = commands.add_parser("demo", help="compare two built-in synthetic samples")
    single = commands.add_parser("scan", help="check two animated surfaces")
    single.add_argument("sequence", type=Path)
    diff = commands.add_parser("compare", help="compare two kks-mesh-1 sequences")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("candidate", type=Path)
    for cmd in (demo, single, diff):
        cmd.add_argument("--html", type=Path, metavar="NEW_FILE", help="write an offline report")
        cmd.add_argument("--json", action="store_true", help="emit JSON on stdout")
        cmd.add_argument("--fail-on-hit", action="store_true", help="exit 1 on any candidate hits")
    for cmd in (demo, diff):
        cmd.add_argument("--fail-on-regression", action="store_true",
                         help="exit 1 if any frame has more crossings")
    pose = commands.add_parser("align", help="match captured transforms to reference bone paths")
    pose.add_argument("clip", type=Path)
    pose.add_argument("capture", type=Path)
    pose.add_argument("--out", type=Path, metavar="NEW_FILE", help="write aligned local poses")
    library = commands.add_parser("pack", help="check a local KCP1 directory")
    library.add_argument("folder", type=Path)
    library.add_argument("--deep", action="store_true", help="read and validate each shard")
    fixtures = commands.add_parser("fixtures", help="create eight original synthetic motion clips")
    fixtures.add_argument("--out", required=True, type=Path, metavar="NEW_DIRECTORY")
    create = commands.add_parser("build", help="build a KCP1 library from dense pose clips")
    create.add_argument("clips", nargs="+", type=Path)
    create.add_argument("--out", required=True, type=Path, metavar="NEW_DIRECTORY")
    read = commands.add_parser("sample", help="sample a KCP1 clip by full ID")
    read.add_argument("folder", type=Path)
    read.add_argument("clip_id")
    read.add_argument("--frames", nargs="+", type=int, help="increasing frame IDs")
    read.add_argument("--out", type=Path, required=True, metavar="NEW_FILE")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "model":
            report = inspect_model(args.baseline, args.candidate)
        elif args.command == "align":
            aligned, report = align(load(args.clip), load(args.capture))
            if args.out:
                save_new(args.out, dump(aligned))
        elif args.command == "fixtures":
            report = build((synthetic_clip(k) for k in ACTIONS), args.out)
        elif args.command == "build":
            report = build((load(p) for p in args.clips), args.out)
        elif args.command == "sample":
            clip = sample(args.folder, args.clip_id, args.frames)
            save_new(args.out, dump(clip))
            report = {"schema": "kks-sample-1", "clip": args.clip_id,
                      "samples": len(clip["frames"]), **clip["notes"]}
        elif args.command == "pack":
            report = check_pack(args.folder, deep=args.deep)
        elif args.command == "demo":
            report = compare(meshes(), meshes(revised=True))
        elif args.command == "compare":
            report = compare(load(args.baseline), load(args.candidate))
        else:
            report = scan(load(args.sequence))
        if getattr(args, "html", None):
            save_new(args.html, html_report(report))
        print(dump(report).rstrip() if getattr(args, "json", False) else text_report(report))
    except (ValueError, OSError, EOFError, zlib.error, RecursionError) as exc:
        print(f"kks-motion-lab: {exc}", file=sys.stderr)
        return 2
    if report.get("incomplete"):
        return 3
    if getattr(args, "fail_on_hit", False) and report["affected"]:
        return 1
    if getattr(args, "fail_on_regression", False) and report["regressed"]:
        return 1
    return 0
