"""Builds the plugin store's template download from tools/plugin-template/my-plugin.

    python3 tools/plugin-template/make.py

Writes assets/plugin-template/shelf-plugin-template.zip (unzips to a my-plugin/ folder) and
assets/plugin-template/icon.png (the card's image on plugins.html). The folder is a copy of Shelf's
plugins/template/my-plugin: when that changes, copy it here again and run this.
The zip is the same bytes every run, so it only shows up in git when the template changed.
"""
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "plugin-template" / "my-plugin"
OUT = ROOT / "assets" / "plugin-template"
JUNK_DIRS = {"__pycache__", ".pytest_cache", ".git"}


def files():
    for p in sorted(SRC.rglob("*")):
        rel = p.relative_to(SRC)
        if p.is_dir() or JUNK_DIRS & set(rel.parts) or p.name.startswith(".") or p.suffix in {".pyc", ".pyo"}:
            continue
        yield p, rel


def main():
    OUT.mkdir(exist_ok=True)
    zpath = OUT / "shelf-plugin-template.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files():
            info = zipfile.ZipInfo(f"my-plugin/{rel.as_posix()}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    shutil.copyfile(SRC / "icon.png", OUT / "icon.png")
    print(zpath.relative_to(ROOT), zpath.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
