"""Compile the bundled driver against a user's KKS installation and start one isolated run."""

import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

from .plan import digest, prepare
from .results import check_baseline, review
from .validation import dump, number, require, save_new

EXE = "KoikatsuSunshine.exe"
PLUGIN = "KksMotionLab.Replay.dll"
SOURCE = Path(__file__).with_name("runtime")
REQUIRED = ("mscorlib", "System", "System.Core", "Assembly-CSharp", "UnityEngine",
            "UnityEngine.CoreModule", "UnityEngine.AnimationModule")
REFERENCES = (*REQUIRED, "System.IO.Compression", "System.Xml", "System.Runtime.Serialization",
              "netstandard", "Assembly-CSharp-firstpass", "UniRx", "UniTask", "Unity.TextMeshPro",
              "Sirenix.Serialization", "UnityEngine.AssetBundleModule", "UnityEngine.AudioModule",
              "UnityEngine.PhysicsModule", "UnityEngine.IMGUIModule", "UnityEngine.UI",
              "UnityEngine.UIModule", "UnityEngine.ImageConversionModule", "UnityEngine.TextRenderingModule")


def _compiler(explicit):
    if explicit:
        path = Path(explicit).resolve(strict=True)
        require(path.is_file() and path.suffix.lower() in (".exe", ".dll"), "expected csc.exe or csc.dll")
        if path.suffix.lower() == ".exe":
            return [str(path)]
        runtime = shutil.which("dotnet")
        require(runtime, "dotnet is required for csc.dll")
        return [runtime, str(path)]
    for name in ("Framework64", "Framework"):
        candidate = Path(os.environ["SystemRoot"]) / "Microsoft.NET" / name / "v4.0.30319" / "csc.exe"
        if candidate.is_file():
            return [str(candidate)]
    runtime = shutil.which("dotnet")
    if runtime:
        result = subprocess.run([runtime, "--list-sdks"], capture_output=True, text=True, errors="replace")
        for row in reversed(result.stdout.splitlines()):
            version, separator, folder = row.partition(" [")
            if separator and folder.endswith("]"):
                candidate = Path(folder[:-1]) / version / "Roslyn" / "bincore" / "csc.dll"
                if candidate.is_file():
                    return [runtime, str(candidate)]
    raise ValueError("C# compiler not found, specify --compiler PATH or install a .NET SDK")


def _references(game):
    managed = game / "KoikatsuSunshine_Data" / "Managed"
    bep = game / "BepInEx" / "core" / "BepInEx.dll"
    require(bep.is_file(), "BepInEx 5 is required in the game folder")
    refs = [bep]
    for name in REFERENCES:
        path = managed / (name + ".dll")
        if not path.exists():
            path = managed / "Facades" / (name + ".dll")
        if path.is_file():
            refs.append(path)
        elif name in REQUIRED:
            raise ValueError(f"missing game reference {name}.dll")
    return refs


def _sources():
    files = sorted(SOURCE.glob("*.cs"))
    require(files and (SOURCE / "Plugin.cs") in files, "missing packaged replay driver source")
    return files


def _fingerprint(game, card, output):
    sha = hashlib.sha256()
    for path in _sources():
        sha.update(path.name.encode("utf-8") + b"\0" + path.read_bytes())
    binary = game / "KoikatsuSunshine_Data" / "Managed" / "Assembly-CSharp.dll"
    game_build = hashlib.sha256((digest(game / EXE) + digest(binary)).encode("ascii")).hexdigest()
    return {"game": game_build, "card": digest(card), "driver": sha.hexdigest(),
            **{name: digest(output / name) for name in ("plan.json", "jobs.tsv", "bones.tsv")}}


def compile_plugin(game, output, compiler=None):
    build = output / "build"
    build.mkdir()
    target = build / PLUGIN
    command = [*_compiler(compiler), "-nologo", "-noconfig", "-nostdlib", "-target:library",
               "-platform:anycpu", "-langversion:5", "-codepage:65001", "-optimize+", "-debug-",
               "-out:" + str(target), *("-r:" + str(p) for p in _references(game)),
               *(str(p) for p in _sources())]
    with (output / "compiler.log").open("xb") as log:
        process = subprocess.run(command, cwd=build, stdout=log, stderr=subprocess.STDOUT)
    require(process.returncode == 0 and target.is_file(), f"compile failed, see {output / 'compiler.log'}")
    return target


def _ensure_idle():
    tasks = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
    result = subprocess.run([str(tasks), "/FI", f"IMAGENAME eq {EXE}", "/FO", "CSV", "/NH"],
                            capture_output=True)
    require(result.returncode == 0, "cannot check for an existing KKS process")
    require(EXE.lower().encode("ascii") not in result.stdout.lower(),
            "KKS is already running, the launcher leaves existing sessions untouched")


def _settings(token, game, pack, card, plan, timeout, hashes):
    controller = plan["controller"] or {}
    fields = [token, str(game), str(pack), str(card), ",".join(map(str, plan["outfits"])),
              ",".join(map(str, plan["frames"] or [])), str(timeout), *(plan["pair"] or ("", "")),
              *(controller.get(k, "") for k in ("asset", "name", "state", "clip")),
              "1" if controller.get("ik") else "0",
              *(hashes[k] for k in ("plan.json", "jobs.tsv", "bones.tsv", "card"))]
    require(len(fields) == 18 and all(len(v.splitlines()) <= 1 and v == v.rstrip("\r\n")
                                     and "\x00" not in v for v in fields), "invalid driver argument")
    return "\n".join(fields) + "\n"


def _stop(process, output):
    flag = output / "stop"
    if not flag.exists():
        save_new(flag, "stop\n")
    try:
        process.wait(timeout=45)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"KKS PID {process.pid} did not exit, keep its driver until it closes") from exc


def _execute(game, output, driver, token, timeout):
    plugins = game / "BepInEx" / "plugins"
    require(plugins.is_dir() and plugins.resolve().is_relative_to(game), "expected BepInEx/plugins inside game")
    target = plugins / PLUGIN
    require(not any(plugins.rglob(PLUGIN)), f"an existing {PLUGIN} is installed, leaving it unchanged")
    _ensure_idle()
    data = driver.read_bytes()
    process = None
    installed = False
    try:
        with target.open("xb") as plugin:
            installed = True
            plugin.write(data)
        command = [str(game / EXE), "-batchmode", "-noaudio", "-logFile", str(output / "unity.log"),
                   "-kksMotionLab", str(output), token]
        process = subprocess.Popen(command, cwd=game)
        try:
            code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            _stop(process, output)
            raise ValueError(f"replay interrupted or timed out, evidence retained in {output}") from exc
        if (output / "failure.txt").exists():
            raise ValueError(f"KKS driver failed, see {output / 'failure.txt'}")
        require(code == 0 and (output / "receipt.txt").is_file(),
                f"KKS exit {code} without a successful run, see {output / 'unity.log'}")
    finally:
        if installed and target.exists():
            if process is not None and process.poll() is None:
                raise ValueError(f"PID {process.pid} still running, temporary driver retained at {target}")
            require(not target.is_symlink() and target.read_bytes() == data,
                    f"plugin changed during the run, retained at {target}")
            target.unlink()


def regress(pack, output, *, game=None, card=None, prepare_only=False, timeout=3600, compiler=None,
            baseline=None, tolerance=0.001, **selection):
    pack = Path(pack).resolve(strict=True)
    require(not Path(output).is_symlink(), "choose a new output directory")
    output = Path(output).resolve()
    require(type(timeout) is int and 1 <= timeout <= 604800, "timeout must be 1 to 604800 seconds")
    require(number(tolerance, "delta tolerance") >= 0, "negative delta tolerance")
    if prepare_only:
        require(not (baseline or compiler or game or card), "--prepare-only uses just a pack and selection")
        plan = prepare(pack, output, **selection)
        return {"schema": "kks-preparation-1", "status": "prepared", "launched": False,
                **plan["summary"], "incomplete": bool(plan["summary"]["sourceIncomplete"])}
    require(game and card, "live replay needs --game and --card, or use --prepare-only")
    require(sys.platform == "win32", "live mode requires Windows KKS, --prepare-only works offline")
    game = Path(game).resolve(strict=True)
    card = Path(card).resolve(strict=True)
    require((game / EXE).is_file() and (game / EXE).resolve().parent == game, f"expected {EXE} in game root")
    require(card.is_file() and card.suffix.lower() == ".png", "expected a KKS PNG character card")
    with card.open("rb") as stream:
        require(stream.read(8) == b"\x89PNG\r\n\x1a\n", "invalid character card PNG header")
    require(not output.is_relative_to(game), "keep output outside the game folder")
    _references(game)
    _ensure_idle()
    plan = prepare(pack, output, live=True, **selection)
    hashes = _fingerprint(game, card, output)
    if baseline:
        check_baseline(baseline, plan, hashes)
    driver = compile_plugin(game, output, compiler)
    token = secrets.token_hex(16)
    save_new(output / "run.json", dump({"schema": "kks-run-1", "token": token, "hashes": hashes}))
    save_new(output / "driver.txt", _settings(token, game, pack, card, plan, timeout, hashes))
    _execute(game, output, driver, token, timeout)
    return review(output, baseline=baseline, tolerance=tolerance, output=output)
