"""Read-only integrity check for the glm 1.2.10 player package. Requires Python 3.11+."""

import argparse
import hashlib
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    args = parser.parse_args()
    try:
        verify(args.zip)
    except (OSError, ValueError, BadZipFile) as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    print("OK | glm 1.2.10 | ZIP, card and five plugins verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
