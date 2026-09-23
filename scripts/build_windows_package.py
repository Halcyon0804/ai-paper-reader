"""Build a portable Windows distribution of AI Paper Reader.

The result is a folder that runs without a Python installation: it contains the
packaged backend, which also serves the built web app, plus a launcher that
guides the first-run setup (DeepSeek key, Ollama check, model download) and opens
the browser.

Usage:
    .\\.venv\\python.exe .\\scripts\\build_windows_package.py
    .\\.venv\\python.exe .\\scripts\\build_windows_package.py --no-frontend-build
"""

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
BACKEND_DIR = PROJECT_ROOT / "backend"
PACKAGE_DIR = PROJECT_ROOT / "scripts" / "package"
DIST_DIR = PROJECT_ROOT / "dist"
BUILD_DIR = DIST_DIR / "build"
OUTPUT_DIR = DIST_DIR / "AI_Paper_Reader"
ZIP_PATH = DIST_DIR / "AI_Paper_Reader_Windows_x64.zip"

APP_NAME = "AI_Paper_Reader"

# uvicorn resolves its protocol and loop implementations dynamically, so they must
# be declared explicitly for the frozen build.
HIDDEN_IMPORTS = (
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.lifespan.on",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.pysqlite",
)


def collect_runtime_dlls() -> list[str]:
    """Locate the OpenSSL DLLs that PyInstaller sometimes fails to bundle.

    A venv keeps them outside the standard library directory, so the dependency
    scan can miss them and the frozen app fails on ``import ssl``.
    """
    dll_names = ("libssl-3-x64.dll", "libcrypto-3-x64.dll")
    roots = {
        Path(sys.base_prefix),
        Path(sys.prefix),
        Path(sysconfig.get_config_var("installed_base") or sys.base_prefix),
    }
    entries: list[str] = []
    seen: set[str] = set()
    for root in sorted(roots):
        for sub_path in ("Library/bin", "DLLs", ""):
            directory = root / sub_path if sub_path else root
            if not directory.is_dir():
                continue
            for name in dll_names:
                candidate = directory / name
                if candidate.is_file() and name.lower() not in seen:
                    seen.add(name.lower())
                    entries.append(f"{candidate}{os.pathsep}.")
    return entries


def run(command: list[str], cwd: Path | None = None) -> None:
    print(f"+ {' '.join(command)}")
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    subprocess.run(command, cwd=str(cwd) if cwd else None, check=True, env=environment)


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is not installed, installing it into the local venv…")
        run([sys.executable, "-m", "pip", "install", "pyinstaller"])


def build_frontend() -> None:
    npm = "npm.cmd" if os.name == "nt" else "npm"
    run([npm, "run", "build"], cwd=FRONTEND_DIR)


def build_backend() -> None:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--console",
        "--name",
        APP_NAME,
        "--paths",
        str(BACKEND_DIR),
        "--distpath",
        str(BUILD_DIR),
        "--workpath",
        str(BUILD_DIR / "work"),
        "--specpath",
        str(BUILD_DIR),
        "--add-data",
        f"{FRONTEND_DIR / 'dist'}{os.pathsep}web",
    ]
    for dll_entry in collect_runtime_dlls():
        command.extend(["--add-binary", dll_entry])
    for hidden in HIDDEN_IMPORTS:
        command.extend(["--hidden-import", hidden])
    command.append(str(BACKEND_DIR / "packaged_app.py"))
    run(command)


def copy_text(source: Path, target: Path, *, bom: bool = False) -> None:
    # `utf-8-sig` strips a BOM if the source already has one, so re-adding it
    # below never produces the doubled BOM that breaks PowerShell parsing.
    text = source.read_text(encoding="utf-8-sig")
    target.write_text(text, encoding="utf-8-sig" if bom else "utf-8")


def assemble() -> None:
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True)

    built = BUILD_DIR / APP_NAME
    if not built.is_dir():
        raise SystemExit(f"Packaged output not found: {built}")
    for item in built.iterdir():
        target = OUTPUT_DIR / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)

    shutil.copy2(PACKAGE_DIR / "Start.bat", OUTPUT_DIR / "启动.bat")
    shutil.copy2(PACKAGE_DIR / "Restart.bat", OUTPUT_DIR / "重启.bat")
    copy_text(PACKAGE_DIR / "start.ps1", OUTPUT_DIR / "start.ps1", bom=True)
    shutil.copy2(PACKAGE_DIR / "使用说明.txt", OUTPUT_DIR / "使用说明.txt")
    shutil.copy2(PROJECT_ROOT / ".env.example", OUTPUT_DIR / ".env.example")
    (OUTPUT_DIR / "data").mkdir(exist_ok=True)


def make_zip() -> Path:
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(
        ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for path in sorted(OUTPUT_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(DIST_DIR).as_posix())
    return ZIP_PATH


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-frontend-build",
        action="store_true",
        help="Reuse the existing frontend/dist directory.",
    )
    parser.add_argument(
        "--no-zip",
        action="store_true",
        help="Keep only the folder, do not create the zip archive.",
    )
    parser.add_argument(
        "--assemble-only",
        action="store_true",
        help="Reuse the frozen backend and only refresh the distribution folder.",
    )
    args = parser.parse_args()

    if not args.assemble_only:
        ensure_pyinstaller()
        if not args.no_frontend_build:
            build_frontend()
        build_backend()
    assemble()

    size = sum(path.stat().st_size for path in OUTPUT_DIR.rglob("*") if path.is_file())
    print(f"\nfolder: {OUTPUT_DIR} ({size / 1024 / 1024:.0f} MB)")

    if args.no_zip:
        return 0
    zip_path = make_zip()
    print(f"archive: {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
