"""Write THIRD-PARTY-NOTICES.txt: the licences of everything bundled in PalScribe.exe.

Run from backend/ after changing dependencies:  uv run --group desktop python scripts/build_notices.py
It reads the licence files that each installed package ships, so the text is exact.
"""

from __future__ import annotations

import json
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "THIRD-PARTY-NOTICES.txt"

# Python distributions packed into the exe (see build/palscribe/PYZ-00.toc and PKG-00.toc).
PYTHON = [
    "annotated-doc", "annotated-types", "anyio", "bottle", "cffi", "click", "clr_loader", "cryptography",
    "fastapi", "h11", "httptools", "idna", "numpy", "opentelemetry-api", "packaging", "palworld-save-tools",
    "proxy_tools", "pycparser", "pydantic", "pydantic_core", "pyinstaller", "pyooz", "python-dotenv",
    "pythonnet", "pywebview", "PyYAML", "starlette", "truststore", "typing_extensions", "typing-inspection",
    "uvicorn", "watchfiles", "websockets",
]  # fmt: skip
# The built UI (frontend/dist) includes these npm packages.
NPM = ["react", "react-dom", "react-router", "react-router-dom", "@tanstack/react-query", "@tanstack/query-core",
       "scheduler", "cookie", "set-cookie-parser"]  # fmt: skip
LICENCE_NAMES = ("license", "licence", "copying", "notice", "authors")

HEADER = """PalScribe third-party notices
=============================

PalScribe is licensed under the GNU General Public License v3.0 (see LICENSE).
Its source code is at https://github.com/Envoy1810/PalScribe.

PalScribe.exe bundles the software below. Each part keeps its own licence;
their full texts follow.

Also bundled, under their own terms:
- The Python 3.12 runtime and the libraries it ships (OpenSSL, libffi, SQLite,
  zlib, ...): Python Software Foundation License; see "Python" below.
- PyInstaller's bootloader: GPL-2.0-or-later with the PyInstaller exception.
- Microsoft WebView2 (WebView2Loader.dll, Microsoft.Web.WebView2.*.dll) and the
  Visual C++ runtime (VCRUNTIME140*.dll): redistributable components licensed
  by Microsoft Corporation.
- Game data from Pal Calc (MIT, PALCALC-LICENSE.txt) and the Palworld Wiki
  (CC BY-SA 4.0, WIKI-LICENSE.txt), in palscribe/gamedata/data.

Palworld is a trademark of Pocketpair, Inc. PalScribe is a fan-made tool and
is not affiliated with or endorsed by Pocketpair.
"""


def section(title: str, licence: str, texts: list[str]) -> str:
    bar = "-" * 78
    body = "\n\n".join(t.strip() for t in texts)
    if not body and "GPLv3" in licence:
        body = "The package ships no licence file. The GNU GPL v3 text is in PalScribe's LICENSE file."
    elif not body:
        body = f"The package ships no licence file; its metadata declares: {licence}."
    return f"\n{bar}\n{title}  [{licence}]\n{bar}\n\n{body}\n"


def python_parts() -> list[str]:
    parts = []
    for name in PYTHON:
        dist = metadata.distribution(name)
        meta = dist.metadata
        licence = meta.get("License-Expression") or meta.get("License") or ""
        if not licence or len(licence) > 80:
            licence = next((c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")), "see text")
        texts = []
        for f in dist.files or []:
            if any(n in f.name.lower() for n in LICENCE_NAMES) and ".dist-info" in str(f.parent):
                try:
                    texts.append(Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
        if not texts and meta.get("License") and len(meta["License"]) > 80:
            texts.append(meta["License"])
        parts.append(section(f"{meta['Name']} {dist.version}", licence, texts))
    return parts


def npm_parts() -> list[str]:
    modules = ROOT / "frontend" / "node_modules"
    parts = []
    for name in NPM:
        pkg_dir = modules / name
        pkg = json.loads((pkg_dir / "package.json").read_text(encoding="utf-8"))
        texts = [p.read_text(encoding="utf-8", errors="replace") for p in sorted(pkg_dir.iterdir())
                 if p.is_file() and p.name.lower().startswith(LICENCE_NAMES)]  # fmt: skip
        parts.append(section(f"{name} {pkg['version']} (npm)", pkg.get("license", "see text"), texts))
    return parts


def python_runtime() -> str:
    text = (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8", errors="replace")
    return section(f"Python {sys.version.split()[0]}", "PSF-2.0", [text])


def main() -> None:
    parts = [HEADER, python_runtime(), *python_parts(), *npm_parts()]
    OUT.write_text("".join(parts).replace("\r\n", "\n"), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, {len(PYTHON) + len(NPM) + 1} components)")


if __name__ == "__main__":
    main()
