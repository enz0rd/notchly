#!/usr/bin/env python3
"""Monta dist/notchly-windows-teste-<versão>.zip: o código e os .bat para testar numa máquina Windows."""

import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = "notchly-windows"


def build(version, output=None):
    output = Path(output or SRC.parent / "dist" / f"notchly-windows-teste-{version}.zip")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted((SRC / "notchly").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                archive.write(path, f"{ROOT}/app/{path.relative_to(SRC).as_posix()}")
        archive.write(SRC / "run.py", f"{ROOT}/app/run.py")
        archive.write(SRC / "notchly.svg", f"{ROOT}/app/notchly.svg")
        archive.write(SRC / "requirements.txt", f"{ROOT}/requirements.txt")
        for name in ("instalar.bat", "configurar.bat", "iniciar.bat", "parar.bat", "log.bat", "LEIAME.txt"):
            text = (HERE / name).read_text(encoding="utf-8")
            # O Bloco de Notas e o cmd esperam CRLF
            archive.writestr(f"{ROOT}/{name}", text.replace("\r\n", "\n").replace("\n", "\r\n"))
    return output


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "dev"))
