"""Read-only integrity check for the glm 1.2.10 player package. Requires Python 3.11+."""

import argparse
import hashlib
import os
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile

SIZE = 35_180_093
SHA256 = "63f20a9f6caf0d44e16270561f87f11e7dcf5dbc491ccdc2f61bb733fdb5c22e"
PAYLOAD = {"UserData/chara/female/KKS_F_glm.png"} | {
    f"BepInEx/plugins/KKS_glm{name}.dll"
    for name in ("Wardrobe", "Phase1", "Phase2", "Phase6", "LayerFit")
}


def verify(path):
    """Check the exact release and its six payload hashes without extracting files."""
    with Path(path).open("rb") as stream:
        if stream.seek(0, 2) != SIZE:
            raise ValueError("unexpected length, expected 35,180,093 bytes")
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError("ZIP differs from the published glm 1.2.10 build")
        stream.seek(0)
        with ZipFile(stream) as archive:
            expected = PAYLOAD | {"glm-安装说明.txt", "glm-SHA256.txt"}
            if len(archive.namelist()) != len(expected) or set(archive.namelist()) != expected:
                raise ValueError("unexpected archive layout")
            if archive.testzip() is not None:
                raise ValueError("archive CRC check failed")
            lines = archive.read("glm-SHA256.txt").decode("utf-8-sig").splitlines()
            hashes = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
            if set(hashes) != PAYLOAD or len(lines) != len(PAYLOAD):
                raise ValueError("unexpected manifest")
            for name, digest in hashes.items():
                with archive.open(name) as member:
                    if hashlib.file_digest(member, "sha256").hexdigest() != digest.lower():
                        raise ValueError(f"hash mismatch for {name}")
            return {k: v.lower() for k, v in hashes.items()}


def compare_installation(root, hashes):
    """Compare a local installation with the exact contents of a verified ZIP."""
    root = Path(root).resolve(strict=True)
    folder = root / "BepInEx" / "plugins"
    if not folder.is_dir() or not folder.resolve().is_relative_to(root):
        raise ValueError("expected a KKS root with a local BepInEx/plugins directory")
    counts = {Path(k).name.casefold(): 0 for k in hashes if k.endswith(".dll")}

    def failed(error):
        raise error

    for _, _, files in os.walk(folder, onerror=failed, followlinks=False):
        for name in files:
            key = name.casefold()
            if key in counts:
                counts[key] += 1
    failures = []
    for name, digest in sorted(hashes.items()):
        path = root / name
        if not path.is_file():
            failures.append(f"missing: {name}")
        elif not path.resolve().is_relative_to(root):
            failures.append(f"external file: {name}")
        else:
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    failures.append(f"changed: {name}")
        if counts.get(path.name.casefold(), 0) > 1:
            failures.append(f"multiple copies: {path.name}")
    if failures:
        raise ValueError(" / ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--game", type=Path, metavar="KKS_ROOT",
                        help="also compare installed files and flag duplicate plugin names")
    args = parser.parse_args()
    try:
        hashes = verify(args.zip)
        if args.game:
            compare_installation(args.game, hashes)
    except (OSError, ValueError, BadZipFile) as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    print("OK | glm 1.2.10 | ZIP, card and five plugins verified")
    if args.game:
        print("Installed files match the ZIP. Check the loaded body and outfits in KKS separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
