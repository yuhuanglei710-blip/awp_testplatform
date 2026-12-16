"""Build the Windows x64 release from the project's populated Python venv."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
ARCHIVE = "TestTools-Windows-x64"
PLATFORM_TOOLS = ROOT / "tools" / "platform-tools"
RELEASE_DIR = ROOT / "release"


def copy_runtime(destination):
    base = Path(sys.base_prefix)
    packages = Path(sysconfig.get_path("purelib"))
    skip_cache = shutil.ignore_patterns("__pycache__", "*.pyc", "test", "tests", "SelfTest", "*.key", "*.ppk")
    destination.mkdir(parents=True)
    for name in ("python.exe", "python3.dll", "LICENSE.txt"):
        shutil.copy2(base / name, destination)
    for pattern in ("python[0-9]*.dll", "vcruntime*.dll"):
        for file in base.glob(pattern):
            shutil.copy2(file, destination)
    shutil.copytree(base / "DLLs", destination / "DLLs", ignore=skip_cache)
    shutil.copytree(
        base / "Lib", destination / "Lib",
        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "test", "tests"),
    )
    shutil.copytree(packages, destination / "Lib" / "site-packages", ignore=skip_cache)
    (destination / "python._pth").write_text(
        ".\nDLLs\nLib\nLib\\site-packages\n..\\..\nimport site\n", encoding="ascii",
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32" or platform.machine().upper() != "AMD64" or sys.maxsize <= 2**32:
        raise SystemExit("Build with 64-bit x86 Python on Windows.")
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Run with .venv\\Scripts\\python.exe after installing requirements-ios.txt.")
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        raise SystemExit("Build the frontend before packaging.")
    required_adb_files = ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll", "NOTICE.txt")
    missing_adb_files = [name for name in required_adb_files if not (PLATFORM_TOOLS / name).is_file()]
    if missing_adb_files:
        raise SystemExit("Platform-Tools is incomplete: " + ", ".join(missing_adb_files))

    output = RELEASE_DIR
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="package-", dir=output) as staging:
        staging = Path(staging)
        package = staging / ARCHIVE
        python = package / "runtime" / "python"
        copy_runtime(python)
        for name in ("start.bat", "start_android_agent.bat", "server.py", "android_agent.py", "README.md"):
            shutil.copy2(ROOT / name, package)
        shutil.copytree(ROOT / "toolkit", package / "toolkit", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "frontend" / "dist", package / "frontend" / "dist")
        if args.cache is not None:
            shutil.copytree(args.cache, package / "distribution-cache")
        shutil.copytree(ROOT / "config", package / "config", ignore=shutil.ignore_patterns("local.json"))
        source = package / "source"
        source.mkdir()
        for name in ("requirements-ios.txt", "package_windows.py"):
            shutil.copy2(ROOT / name, source)
        shutil.copytree(ROOT / "tests", source / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        frontend_source = source / "frontend"
        frontend_source.mkdir()
        for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "vite.config.js", "index.html"):
            shutil.copy2(ROOT / "frontend" / name, frontend_source)
        shutil.copytree(ROOT / "frontend" / "src", frontend_source / "src")
        if (ROOT / "frontend" / "tests").is_dir():
            shutil.copytree(ROOT / "frontend" / "tests", frontend_source / "tests")
        shutil.copytree(PLATFORM_TOOLS, package / "tools" / "platform-tools")
        bundled_keys = [str(path.relative_to(package)) for path in package.rglob("*")
                        if path.is_file() and path.suffix.casefold() in {".key", ".ppk"}]
        if bundled_keys:
            raise SystemExit("Private-key files must not be bundled: " + ", ".join(bundled_keys))
        smoke_env = os.environ.copy()
        smoke_env.pop("ADB_PATH", None)
        subprocess.run(
            [str(python / "python.exe"), "-B", "-c",
             "import server, pkg_resources, tidevice.__main__, win32api, win32ui, win32cred, paramiko; "
             "from pymobiledevice3.services.webinspector import WebinspectorService; "
             "from toolkit.api import device_tool; "
             "assert device_tool('android')[0].endswith(r'tools\\platform-tools\\adb.exe')"],
            cwd=package, env=smoke_env, check=True,
        )
        archive = shutil.make_archive(str(staging / ARCHIVE), "zip", staging, ARCHIVE)
        suffix = "-Internal" if args.cache is not None else ""
        destination = output / f"{ARCHIVE}{suffix}.zip"
        os.replace(archive, destination)
        print(destination)


if __name__ == "__main__":
    main()
