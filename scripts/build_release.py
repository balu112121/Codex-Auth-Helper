#!/usr/bin/env python3
"""构建 Codex-Auth-Helper 各平台发布包。

用法:
    python scripts/build_release.py --out dist --targets extension,windows,macos,linux

目标:
    extension  Chrome 插件 zip（全平台通用）
    windows    Windows 桥接器 zip + 一键安装 exe（exe 仅在 Windows 上编译，需要 .NET Framework csc.exe）
    macos      macOS 桥接器 zip
    linux      Linux 桥接器 zip
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BRIDGE = REPO / "bridge"
EXT = REPO / "extension"
ZIP_TIME = (2026, 12, 16, 0, 0, 0)

EXT_ZIP = "codex-auth-helper-extension-v1.2.0.zip"
WIN_ZIP = "codex-cloud-bridge-v1.0.0.zip"
MAC_ZIP = "codex-cloud-bridge-macos-v1.0.0.zip"
LIN_ZIP = "codex-cloud-bridge-linux-v1.0.0.zip"
SETUP_EXE = "codex-cloud-bridge-setup-v1.0.0.exe"


def add_file(zf, src, arcname, mode):
    zi = zipfile.ZipInfo(arcname, date_time=ZIP_TIME)
    zi.create_system = 3
    zi.external_attr = (0o100000 | mode) << 16
    zi.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(zi, Path(src).read_bytes())


def add_dir(zf, arcname):
    zi = zipfile.ZipInfo(arcname.rstrip("/") + "/", date_time=ZIP_TIME)
    zi.create_system = 3
    zi.external_attr = (0o040000 | 0o755) << 16
    zf.writestr(zi, b"")


def build_extension(out_dir):
    out = out_dir / EXT_ZIP
    with zipfile.ZipFile(out, "w") as zf:
        add_dir(zf, "extension")
        for root, dirs, files in os.walk(EXT):
            dirs.sort()
            rel = Path(root).relative_to(EXT)
            for d in dirs:
                add_dir(zf, str(Path("extension") / rel / d).replace("\\", "/"))
            for f in sorted(files):
                p = Path(root) / f
                arc = str(Path("extension") / rel / f).replace("\\", "/")
                add_file(zf, p, arc, 0o644)
        add_file(zf, REPO / "LICENSE", "LICENSE", 0o644)
        add_file(zf, REPO / "TUTORIAL.md", "TUTORIAL.md", 0o644)
    return out


def build_bridge_zip(out_dir, out_name, files, appserver_exe=None):
    out = out_dir / out_name
    with zipfile.ZipFile(out, "w") as zf:
        for name, mode in files:
            src = BRIDGE / name
            if name == "codex-cloud-appserver.exe" and appserver_exe is not None:
                src = appserver_exe
            add_file(zf, src, name, mode)
        add_file(zf, REPO / "LICENSE", "LICENSE", 0o644)
        add_file(zf, REPO / "TUTORIAL.md", "TUTORIAL.md", 0o644)
    return out


def find_csc():
    if os.name != "nt":
        return None
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for fw in ("Framework64", "Framework"):
        c = Path(windir) / "Microsoft.NET" / fw / "v4.0.30319" / "csc.exe"
        if c.is_file():
            return str(c)
    return shutil.which("csc")


def compile_launcher(csc, work_dir):
    """在 Windows 上用 csc 重新编译 codex-cloud-appserver.exe（launcher.cs）。"""
    out = Path(work_dir) / "codex-cloud-appserver.exe"
    r = subprocess.run([csc, "/nologo", "/target:exe", "/out:" + str(out), str(BRIDGE / "launcher.cs")],
                       capture_output=True, text=True)
    if r.returncode != 0 or not out.is_file():
        print("warning: launcher compile failed, falling back to prebuilt exe", file=sys.stderr)
        if r.stderr:
            print(r.stderr, file=sys.stderr)
        return None
    return out


def build_windows(out_dir):
    results = []
    csc = find_csc()
    appserver_exe = None
    work_dir = tempfile.mkdtemp(prefix="cah-build-")
    try:
        if csc:
            appserver_exe = compile_launcher(csc, work_dir)
        results.append(build_bridge_zip(out_dir, WIN_ZIP, [
            ("codex-cloud-appserver.exe", 0o755),
            ("codex-cloud-appserver.py", 0o644),
            ("codex-cloud.py", 0o644),
            ("codex-cloud.cmd", 0o644),
            ("launcher.cs", 0o644),
            ("requirements.txt", 0o644),
            ("install-bridge.bat", 0o644),
        ], appserver_exe=appserver_exe))
        if csc:
            out = out_dir / SETUP_EXE
            files = [
                "codex-cloud-appserver.exe",
                "codex-cloud-appserver.py",
                "codex-cloud.py",
                "codex-cloud.cmd",
                "launcher.cs",
                "requirements.txt",
                "install-bridge.bat",
            ]
            cmd = [csc, "/nologo", "/target:exe", "/out:" + str(out), str(BRIDGE / "setup.cs")]
            for f in files:
                src = appserver_exe if (f == "codex-cloud-appserver.exe" and appserver_exe is not None) else (BRIDGE / f)
                cmd.append("/resource:%s,bridge.%s" % (src, f))
            cmd.append("/resource:%s,bridge.LICENSE" % (REPO / "LICENSE"))
            cmd.append("/resource:%s,bridge.TUTORIAL.md" % (REPO / "TUTORIAL.md"))
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0 or not out.is_file():
                raise SystemExit("setup exe compile failed:\n%s\n%s" % (r.stdout, r.stderr))
            results.append(out)
        else:
            print("skip %s (requires Windows + .NET Framework csc.exe)" % SETUP_EXE, file=sys.stderr)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    return results


def build_macos(out_dir):
    return [build_bridge_zip(out_dir, MAC_ZIP, [
        ("codex-cloud-appserver.sh", 0o755),
        ("codex-cloud-appserver.py", 0o644),
        ("codex-cloud.sh", 0o755),
        ("codex-cloud.py", 0o644),
        ("install-macos.command", 0o755),
        ("requirements.txt", 0o644),
    ])]


def build_linux(out_dir):
    return [build_bridge_zip(out_dir, LIN_ZIP, [
        ("codex-cloud-appserver.sh", 0o755),
        ("codex-cloud-appserver.py", 0o644),
        ("codex-cloud.sh", 0o755),
        ("codex-cloud.py", 0o644),
        ("install-linux.sh", 0o755),
        ("requirements.txt", 0o644),
    ])]


def main():
    ap = argparse.ArgumentParser(description="Build Codex-Auth-Helper release artifacts")
    ap.add_argument("--out", default=str(REPO / "dist"), help="output directory (default: <repo>/dist)")
    ap.add_argument("--targets", default="extension,windows,macos,linux",
                    help="comma-separated: extension,windows,macos,linux")
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = [t.strip().lower() for t in args.targets.split(",") if t.strip()]
    builders = {
        "extension": lambda: [build_extension(out_dir)],
        "windows": lambda: build_windows(out_dir),
        "macos": lambda: build_macos(out_dir),
        "linux": lambda: build_linux(out_dir),
    }
    for t in targets:
        if t not in builders:
            raise SystemExit("unknown target: %s" % t)
        for p in builders[t]():
            print("%s  %d bytes" % (p.name, p.stat().st_size))


if __name__ == "__main__":
    main()
