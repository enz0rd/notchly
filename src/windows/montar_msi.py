#!/usr/bin/env python3
"""
Monta, no Linux, dist/Notchly-<versão>-x64.msi com o Python, as bibliotecas, o
whisper-cli e os modelos de ativação dentro. Os modelos de voz, transcrição e IA
continuam sendo baixados pelo instalador do Notchly na primeira execução.

Precisa de: wixl (msitools), do pip, e de um Python na mesma versão do embutido
(para gerar os .pyc). Baixa para cache/windows/, com versão e soma fixas.

    python3 src/windows/montar_msi.py [versão]
"""

import compileall
import hashlib
import os
import py_compile
import shutil
import subprocess
import sys
import tarfile
import uuid
import zipfile
from email.parser import Parser
from pathlib import Path
from urllib.request import Request, urlopen
from xml.sax.saxutils import quoteattr

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
CACHE = ROOT / "cache" / "windows"
STAGE = ROOT / "build" / "windows" / "Notchly"

sys.path.insert(0, str(SRC))
from notchly import setup_extras  # noqa: E402  (mesmos endereços e somas da instalação)
sys.path.insert(0, str(HERE))
import instalador_arte  # noqa: E402

PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261201/"
              "cpython-3.14.10%2B20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
PYTHON_SHA256 = "9da2532eff1a9e6615487c342e62dfc023ade01e7c1d55e87ad68b2a034599d3"
PYTHON_VERSION = "3.14"
UPGRADE_CODE = "6d1f4a53-9f0e-4c55-9a2b-2d8f3b7c1e40"   # nunca mude: é o que permite atualizar
NO_DEPS = ["openwakeword==0.6.0", "vosk==0.3.45", "srt==3.5.3", "supertonic==1.3.1", "num2words==0.5.14"]
# Dependências declaradas que o Notchly não usa (as mesmas que o build.sh deixa de fora)
UNUSED = {"tflite-runtime", "websockets", "soundfile", "huggingface-hub", "docopt", "pyside6"}
WINDOWS_ENV = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
               "platform_machine": "AMD64", "python_version": PYTHON_VERSION,
               "python_full_version": "3.14.10", "implementation_name": "cpython",
               "platform_python_implementation": "CPython", "extra": ""}


def fetch(url, dest, sha256):
    if not dest.exists():
        print("    baixando", dest.name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        with urlopen(Request(url, headers={"User-Agent": "notchly-build"}), timeout=120) as response, \
                open(part, "wb") as out:
            shutil.copyfileobj(response, out)
        part.replace(dest)
    if hashlib.sha256(dest.read_bytes()).hexdigest() != sha256:
        dest.unlink()
        raise SystemExit(f"Soma inválida: {dest.name}")
    return dest


def pip_install(target, *args):
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "--cache-dir", str(CACHE / "pip"), "--target", str(target), "--upgrade",
                    "--no-compile", "--platform", "win_amd64", "--python-version", PYTHON_VERSION,
                    "--implementation", "cp", *args], check=True)


def requirements():
    """O requirements.txt para Windows. Os marcadores saem: o pip os avaliaria como Linux."""
    names = []
    for line in (SRC / "requirements.txt").read_text().splitlines():
        name = line.split(";")[0].strip()
        if name:
            # só os módulos Essentials: os Addons do PySide6 dobrariam o tamanho
            names.append("PySide6_Essentials" if name == "PySide6" else name)
    return names + ["colorama"]     # o tqdm só o pede no Windows


def missing_dependencies(site, environment=None):
    """Dependências que valem no sistema de destino (Windows, se não dito) e não estão instaladas."""
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.utils import canonicalize_name
    installed, wanted = set(), set()
    for metadata in site.glob("*.dist-info/METADATA"):
        data = Parser().parsestr(metadata.read_text(encoding="utf-8"))
        installed.add(canonicalize_name(data["Name"]))
        for text in data.get_all("Requires-Dist") or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate(environment or WINDOWS_ENV):
                wanted.add(canonicalize_name(requirement.name))
    return sorted(wanted - installed - UNUSED)


def stage(version):
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)

    print("==> Python para Windows")
    archive = fetch(PYTHON_URL, CACHE / "python-windows.tar.gz", PYTHON_SHA256)
    with tarfile.open(archive) as tar:
        tar.extractall(STAGE, filter="data")
    python = STAGE / "python"
    site = python / "Lib" / "site-packages"

    print("==> Bibliotecas")
    pip_install(site, "--only-binary=:all:", *requirements())
    pip_install(site, "--no-deps", *NO_DEPS)
    missing = missing_dependencies(site)
    if missing:
        raise SystemExit(f"Faltam dependências no Windows: {', '.join(missing)}")
    for folder in (site / "bin", python / "Lib" / "test", python / "Lib" / "idlelib",
                   python / "Lib" / "tkinter", python / "tcl", site / "pip"):
        shutil.rmtree(folder, ignore_errors=True)

    print("==> Modelos de ativação")
    models = site / "openwakeword" / "resources" / "models"
    for name, sha256 in setup_extras.OWW_SHA256.items():
        local = ROOT / "cache" / "openwakeword" / name       # o build.sh já pode ter baixado
        source = local if local.exists() else CACHE / name
        models.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fetch(f"{setup_extras.OWW_URL}/{name}", source, sha256), models / name)

    print("==> whisper-cli")
    archive = fetch(setup_extras.WHISPER_URL, CACHE / "whisper-bin-x64.zip", setup_extras.WHISPER_SHA256)
    unpacked = CACHE / "whisper-unpack"
    shutil.rmtree(unpacked, ignore_errors=True)
    with zipfile.ZipFile(archive) as data:
        data.extractall(unpacked)
    source = next(unpacked.rglob("whisper-cli.exe")).parent
    whisper = STAGE / "whisper"
    whisper.mkdir()
    for path in source.iterdir():
        if path.name == "whisper-cli.exe" or path.suffix == ".dll":
            shutil.copy2(path, whisper / path.name)
    shutil.rmtree(unpacked)

    print("==> Bibliotecas do Visual C++")
    # Ficam ao lado dos programas, para não exigir o Redistributable instalado
    for dll in sorted((site / "PySide6").glob("*140*.dll")):
        for folder in (python, whisper):
            if not (folder / dll.name).exists():
                shutil.copy2(dll, folder / dll.name)

    print("==> Notchly")
    app = STAGE / "app"
    shutil.copytree(SRC / "notchly", app / "notchly",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(SRC / "run.py", app / "run.py")
    shutil.copy2(SRC / "notchly.svg", app / "notchly.svg")
    (app / "notchly" / "VERSION").write_text(version + "\n")
    shutil.copy2(ROOT / "LICENSE", STAGE / "LICENSE.txt")
    write_icon(SRC / "notchly.svg", STAGE / "notchly.ico")
    # o nome e a pasta que o diálogo de licença do wixl procura
    write_license(ROOT / "LICENSE", STAGE.parent / "License.rtf")

    # Arquivos de Programas não é gravável: sem os .pyc prontos, o Python compilaria a cada início
    if f"{sys.version_info.major}.{sys.version_info.minor}" != PYTHON_VERSION:
        raise SystemExit(f"Rode com o Python {PYTHON_VERSION}, o mesmo que vai embutido.")
    for folder in list(STAGE.rglob("__pycache__")):
        shutil.rmtree(folder)
    compileall.compile_dir(STAGE, quiet=2, workers=0, stripdir=str(STAGE),
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)


def write_icon(svg, target):
    """.ico com PNGs dentro, desenhados pelo Qt."""
    code = (
        "import struct, sys\n"
        "from PySide6.QtCore import QBuffer, Qt\n"
        "from PySide6.QtGui import QGuiApplication, QImage, QPainter\n"
        "from PySide6.QtSvg import QSvgRenderer\n"
        "app = QGuiApplication([])\n"
        "sizes, images = (16, 32, 48, 256), []\n"
        "for size in sizes:\n"
        "    image = QImage(size, size, QImage.Format.Format_ARGB32); image.fill(Qt.GlobalColor.transparent)\n"
        "    painter = QPainter(image); QSvgRenderer(sys.argv[1]).render(painter); painter.end()\n"
        "    buffer = QBuffer(); buffer.open(QBuffer.OpenModeFlag.WriteOnly); image.save(buffer, 'PNG')\n"
        "    images.append(bytes(buffer.data()))\n"
        "offset = 6 + 16 * len(sizes); entries = b''\n"
        "for size, data in zip(sizes, images):\n"
        "    entries += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset)\n"
        "    offset += len(data)\n"
        "open(sys.argv[2], 'wb').write(struct.pack('<HHH', 0, 1, len(sizes)) + entries + b''.join(images))\n"
    )
    subprocess.run([sys.executable, "-c", code, str(svg), str(target)], check=True,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


def write_license(source, target):
    """A licença em RTF, para a tela do assistente de instalação."""
    text = source.read_text(encoding="utf-8").replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    text = "".join(c if ord(c) < 128 else f"\\u{ord(c)}?" for c in text)
    body = text.replace("\n", "\\par\n")
    target.write_text("{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Arial;}}\\fs16\n" + body + "}", encoding="ascii")


def installer_look():
    """Cópia dos diálogos do wixl com as imagens e os textos do Notchly."""
    wixl = Path(shutil.which("wixl")).resolve()
    source = next(iter(sorted(wixl.parent.parent.glob("share/wixl-*/ext"))), None)
    if source is None:
        raise SystemExit("Não achei a extensão de interface do wixl.")
    art = STAGE.parent / "arte"
    art.mkdir(exist_ok=True)
    subprocess.run([sys.executable, str(HERE / "instalador_arte.py"), str(SRC / "notchly.svg"), str(art)],
                   check=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    target = STAGE.parent / "wixl-ext"
    missing = set(instalador_arte.TEXTS) - instalador_arte.translated_extension(source, art, target)
    if missing:     # o wixl mudou os textos: melhor saber do que sair metade em inglês
        raise SystemExit(f"Textos do instalador que não existem mais: {sorted(missing)}")
    return target


def wxs(version):
    """O arquivo do WiX: cada arquivo num componente, atalhos e ações."""
    refs, count = [], 0

    def ident(prefix, path):
        return prefix + hashlib.sha1(str(path).encode()).hexdigest()[:24]

    def tree(folder, depth):
        nonlocal count
        out, pad = [], "  " * depth
        for path in sorted(folder.iterdir()):
            relative = path.relative_to(STAGE).as_posix()
            if path.is_dir():
                out.append(f'{pad}<Directory Id="{ident("d", relative)}" Name={quoteattr(path.name)}>')
                out += tree(path, depth + 1)
                out.append(f"{pad}</Directory>")
            else:
                component = ident("c", relative)
                refs.append(component)
                count += 1
                guid = uuid.uuid5(uuid.UUID(UPGRADE_CODE), relative)
                out.append(f'{pad}<Component Id="{component}" Guid="{guid}" Win64="yes">'
                           f'<File Id="{ident("f", relative)}" Name={quoteattr(path.name)} '
                           f'Source={quoteattr(str(path))} KeyPath="yes"/></Component>')
        return out

    files = "\n".join(tree(STAGE, 5))
    components = "\n".join(f'      <ComponentRef Id="{ref}"/>' for ref in refs)

    def arguments(command):
        return quoteattr(f'-s -E "[INSTALLDIR]app\\run.py" {command}')

    # o wixl só roda um programa instalado pela chave do arquivo (FileKey)
    pythonw = ident("f", "python/pythonw.exe")

    def shortcut(ident_, name, command):
        return (f'<Shortcut Id="{ident_}" Name="{name}" Target="[INSTALLDIR]python\\pythonw.exe" '
                f'Arguments={arguments(command)} WorkingDirectory="INSTALLDIR" Icon="notchly.ico"/>')

    return f"""<?xml version="1.0" encoding="utf-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="*" Name="Notchly" Version="{version}" Manufacturer="Notchly" Language="1046"
           Codepage="1252" UpgradeCode="{UPGRADE_CODE}">
    <Package InstallerVersion="500" Compressed="yes" InstallScope="perMachine"
             Description="Notchly {version}"/>
    <MajorUpgrade AllowSameVersionUpgrades="yes"
                  DowngradeErrorMessage="Uma versão mais nova do Notchly já está instalada."/>
    <Media Id="1" Cabinet="notchly.cab" EmbedCab="yes"/>
    <Icon Id="notchly.ico" SourceFile={quoteattr(str(STAGE / "notchly.ico"))}/>
    <Property Id="ARPPRODUCTICON" Value="notchly.ico"/>
    <Property Id="ARPURLINFOABOUT" Value="https://github.com/enz0rd/notchly"/>
    <UIRef Id="WixUI_Minimal"/>

    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="ProgramFiles64Folder">
        <Directory Id="INSTALLDIR" Name="Notchly">
{files}
        </Directory>
      </Directory>
      <Directory Id="ProgramMenuFolder">
        <Directory Id="MenuFolder" Name="Notchly">
          <Component Id="Shortcuts" Guid="{uuid.uuid5(uuid.UUID(UPGRADE_CODE), "shortcuts")}" Win64="yes">
            {shortcut("ScOpen", "Notchly", "open")}
            {shortcut("ScSetup", "Configurar o Notchly", "setup")}
            {shortcut("ScStop", "Parar o Notchly", "stop")}
            <RemoveFolder Id="RemoveMenuFolder" On="uninstall"/>
            <RegistryValue Root="HKLM" Key="Software\\Notchly" Name="installed" Type="integer"
                           Value="1" KeyPath="yes"/>
          </Component>
        </Directory>
      </Directory>
    </Directory>

    <Feature Id="Main" Title="Notchly" Level="1">
      <ComponentRef Id="Shortcuts"/>
{components}
    </Feature>

    <CustomAction Id="OpenNotchly" FileKey="{pythonw}" Return="asyncNoWait" ExeCommand={arguments("open")}/>
    <CustomAction Id="StopNotchly" FileKey="{pythonw}" Return="ignore" ExeCommand={arguments("stop")}/>
    <CustomAction Id="ForgetNotchly" FileKey="{pythonw}" Return="ignore" ExeCommand={arguments("uninstall")}/>
    <InstallExecuteSequence>
      <!-- números fixos, logo antes do InstallValidate (1400): com Before/After o wixl os punha no
           começo da fila, antes de o instalador saber onde está o pythonw, e a remoção falhava -->
      <Custom Action="StopNotchly" Sequence="1398">Installed</Custom>
      <Custom Action="ForgetNotchly" Sequence="1399">REMOVE="ALL" AND NOT UPGRADINGPRODUCTCODE</Custom>
      <Custom Action="OpenNotchly" After="InstallFinalize">NOT Installed AND UILevel &gt; 3</Custom>
    </InstallExecuteSequence>
  </Product>
</Wix>
""", count


def build(version):
    stage(version)
    print("==> .msi")
    text, count = wxs(version)
    source = STAGE.parent / "notchly.wxs"
    source.write_text(text, encoding="utf-8")
    output = ROOT / "dist" / f"Notchly-{version}-x64.msi"
    output.parent.mkdir(exist_ok=True)
    # relativo de propósito: o wixl falha com acento no caminho do --extdir
    extensions = installer_look().relative_to(STAGE.parent)
    subprocess.run(["wixl", "--arch", "x64", "--ext", "ui", "--extdir", str(extensions),
                    "-o", str(output), str(source)], check=True, cwd=STAGE.parent)
    print(f"{output} ({output.stat().st_size / 1e6:.0f} MB, {count} arquivos)")
    return output


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "0.4.0")
