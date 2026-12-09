#!/usr/bin/env python3
"""
Monta, no Linux, dist/Notchly-<versão>-macos-<intel|arm64>.pkg: o Notchly.app com o Python,
as bibliotecas, o whisper-cli e os modelos de ativação dentro. Voz, transcrição, IA
e o Ollama são baixados pelo instalador do Notchly na primeira execução.

Precisa de: cmake, git, g++, um python3.13 (para os .pyc) e o Python do sistema com
PySide6 (para o ícone). Baixa para cache/macos/: Python para macOS, bibliotecas, o
Zig (compila o whisper-cli para macOS) e o bomutils (a lista de arquivos do .pkg).

    python3 src/macos/montar_pkg.py [versão] [intel|arm64]
"""

import gzip
import hashlib
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
CACHE = ROOT / "cache" / "macos"
BUILD = ROOT / "build" / "macos"
sys.path[:0] = [str(SRC), str(SRC / "windows")]
import montar_msi as common  # noqa: E402  (downloads com soma e conferência de dependências)
from notchly import setup_extras  # noqa: E402

PYTHON_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261201/"
              "cpython-3.13.18%2B20261201-{}-apple-darwin-install_only_stripped.tar.gz")
# Python 3.13 e não 3.14: o onnxruntime parou no 1.23 para Mac Intel, sem pacote para o 3.14
PYTHON_VERSION = "3.13"
# O que muda entre os dois pacotes. O "cpu" é o nome nos programas e nas bibliotecas
ARCHS = {
    "intel": {
        "cpu": "x86_64", "python": "x86_64",
        "python_sha256": "da5273ffab2c8ea9dcade58c3f9fbf9df8cc43c7838b7d1e65b0a00b8c2e4e06",
        "overrides": {"onnxruntime": "onnxruntime==1.23.2", "PySide6": "PySide6_Essentials"},
        # As bibliotecas do PySide6 6.12 para Intel declaram o macOS 26 como mínimo
        "minimum": "26.0",
        # AVX2: todo Mac Intel que roda o macOS 26 tem
        "ggml": ["-DGGML_AVX=ON", "-DGGML_AVX2=ON", "-DGGML_FMA=ON", "-DGGML_F16C=ON"],
    },
    "arm64": {
        "cpu": "arm64", "python": "aarch64",
        "python_sha256": "268742d897c489ab565f7d6d00079ddf27cf5960abae4901dfb9abe51a774474",
        "overrides": {"PySide6": "PySide6_Essentials"},
        # O Qt pede o 14.4, mas as ligações do PySide6 6.12 declaram o macOS 26, como no Intel
        "minimum": "26.0",
        # nada a pedir: para o macOS arm64 o Zig já mira o M1 (com dotprod e fp16)
        "ggml": [],
    },
}
NO_DEPS = ["openwakeword==0.6.0", "vosk==0.3.44", "srt==3.5.3", "supertonic==1.3.1", "num2words==0.5.14"]
ZIG_PACKAGE = "ziglang==0.17.1"
BOMUTILS = ("https://github.com/hogliux/bomutils.git", "c247002e2f49878bab32dd0fcf805810ae0992cb")
BUNDLE_ID = "com.enz0rd.notchly"
ENVIRONMENT = {"sys_platform": "darwin", "platform_system": "Darwin", "os_name": "posix",
               "python_version": PYTHON_VERSION,
               "python_full_version": "3.13.18", "implementation_name": "cpython",
               "platform_python_implementation": "CPython", "platform_release": "25.0.0", "extra": ""}

LAUNCHER = """#!/bin/sh
res="$(cd "$(dirname "$0")/../Resources" && pwd)"
case "${1:-}" in ""|-psn_*) set -- open ;; esac
# -B: não grava nada dentro do app
exec "$res/python/bin/python3" -s -E -B "$res/app/run.py" "$@"
"""

# Abre o Notchly para quem está usando o Mac (o instalador roda como root)
POSTINSTALL = """#!/bin/sh
user="$(stat -f %Su /dev/console)"
if [ -n "$user" ] && [ "$user" != root ]; then
    launchctl asuser "$(id -u "$user")" sudo -u "$user" open /Applications/Notchly.app || true
fi
exit 0
"""


def run(*command, **options):
    subprocess.run([str(part) for part in command], check=True, **options)


# ---------- ferramentas ----------

def zig():
    program = CACHE / "zig" / "ziglang" / "zig"
    if not program.exists():
        run(sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
            "--target", CACHE / "zig", ZIG_PACKAGE)
    return program


def mkbom():
    source = CACHE / "bomutils"
    program = source / "build" / "bin" / "mkbom-hidden"
    if not program.exists():
        if not source.exists():
            run("git", "clone", "--quiet", BOMUTILS[0], source)
        run("git", "-C", source, "checkout", "--quiet", BOMUTILS[1])
        # O original ignora tudo o que começa com ponto, e o scipy guarda bibliotecas em .dylibs
        printnode = source / "src" / "printnode.cpp"
        text = printnode.read_text()
        skip = "dir->d_name[0] != '.'"
        fixed = 'std::string(dir->d_name) != "." && std::string(dir->d_name) != ".."'
        if skip in text:
            printnode.write_text(text.replace(skip, fixed))
        elif fixed not in text:
            raise SystemExit("O bomutils mudou: revise a correção dos arquivos ocultos.")
        program.parent.mkdir(parents=True, exist_ok=True)
        run("g++", "-O2", "-std=gnu++11", "-w", "-o", program,
            *[source / "src" / name for name in ("mkbom.cpp", "printnode.cpp", "crc32.cpp")])
    return program


def whisper_cli(arch):
    """Compila o whisper.cpp (o mesmo commit do build.sh) para o Mac, num programa só."""
    cpu = ARCHS[arch]["cpu"]
    work = BUILD / arch
    program = work / "whisper" / "bin" / "whisper-cli"
    if program.exists():
        return program
    source = ROOT / "cache" / "whisper.cpp"
    if not source.exists():
        text = (ROOT / "build.sh").read_text()
        commit = text.split('WHISPER_COMMIT="')[1].split('"')[0]
        run("git", "clone", "--quiet", "https://github.com/ggml-org/whisper.cpp.git", source)
        run("git", "-C", source, "checkout", "--quiet", commit)
    tools = work / "toolchain"
    tools.mkdir(parents=True, exist_ok=True)
    compiler = zig()
    target = f"{ARCHS[arch]['python']}-macos.13.0"    # o Zig chama o arm64 de aarch64
    for name, command in (("cc", f"cc -target {target}"), ("c++", f"c++ -target {target}"),
                          ("ar", "ar"), ("ranlib", "ranlib")):
        script = tools / name
        script.write_text(f'#!/bin/sh\nexec "{compiler}" {command} "$@"\n')
        script.chmod(0o755)
    # Sem Metal nem Accelerate: exigiriam o SDK da Apple
    flags = ["-DCMAKE_SYSTEM_NAME=Darwin", f"-DCMAKE_SYSTEM_PROCESSOR={cpu}", "-DCMAKE_BUILD_TYPE=Release",
             f"-DCMAKE_C_COMPILER={tools / 'cc'}", f"-DCMAKE_CXX_COMPILER={tools / 'c++'}",
             f"-DCMAKE_AR={tools / 'ar'}", f"-DCMAKE_RANLIB={tools / 'ranlib'}",
             "-DCMAKE_OSX_SYSROOT=/", "-DCMAKE_OSX_ARCHITECTURES=", "-DBUILD_SHARED_LIBS=OFF",
             # o cmake 4 exige o install_name_tool da Apple para o macOS; o build estático nunca o chama
             f"-DCMAKE_INSTALL_NAME_TOOL={shutil.which('true') or '/bin/true'}",
             "-DGGML_NATIVE=OFF", *ARCHS[arch]["ggml"],
             "-DGGML_METAL=OFF", "-DGGML_ACCELERATE=OFF", "-DGGML_BLAS=OFF", "-DGGML_OPENMP=OFF",
             "-DGGML_CCACHE=OFF", "-DWHISPER_BUILD_TESTS=OFF", "-DWHISPER_BUILD_SERVER=OFF",
             "-DWHISPER_SDL2=OFF", "-DWHISPER_CURL=OFF"]
    run("cmake", "-S", source, "-B", work / "whisper", *flags, stdout=subprocess.DEVNULL)
    run("cmake", "--build", work / "whisper", "-j", "8", "--target", "whisper-cli", stdout=subprocess.DEVNULL)
    return program


# ---------- o app ----------

def pip_install(arch, target, *args):
    run(sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
        "--cache-dir", CACHE / "pip", "--target", target, "--upgrade", "--no-compile",
        "--platform", f"macosx_14_0_{ARCHS[arch]['cpu']}", "--python-version", PYTHON_VERSION,
        "--implementation", "cp", *args)


def requirements(arch):
    names = []
    for line in (SRC / "requirements.txt").read_text().splitlines():
        name = line.split(";")[0].strip()
        if name:
            names.append(ARCHS[arch]["overrides"].get(name.split("==")[0], name))
    return names


def write_icns(svg, target):
    """Ícone do app: PNGs dentro de um .icns."""
    code = (
        "import struct, sys\n"
        "from PySide6.QtCore import QBuffer, Qt\n"
        "from PySide6.QtGui import QGuiApplication, QImage, QPainter\n"
        "from PySide6.QtSvg import QSvgRenderer\n"
        "app = QGuiApplication([]); body = b''\n"
        "for kind, size in ((b'ic07', 128), (b'ic08', 256), (b'ic09', 512)):\n"
        "    image = QImage(size, size, QImage.Format.Format_ARGB32); image.fill(Qt.GlobalColor.transparent)\n"
        "    painter = QPainter(image); QSvgRenderer(sys.argv[1]).render(painter); painter.end()\n"
        "    buffer = QBuffer(); buffer.open(QBuffer.OpenModeFlag.WriteOnly); image.save(buffer, 'PNG')\n"
        "    data = bytes(buffer.data()); body += kind + struct.pack('>I', len(data) + 8) + data\n"
        "open(sys.argv[2], 'wb').write(b'icns' + struct.pack('>I', len(body) + 8) + body)\n"
    )
    run(sys.executable, "-c", code, svg, target, env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})


def stage_app(version, arch):
    target = ARCHS[arch]
    payload = BUILD / arch / "payload"
    shutil.rmtree(payload, ignore_errors=True)
    contents = payload / "Notchly.app" / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    (contents / "MacOS").mkdir()

    print("==> Python para macOS")
    archive = common.fetch(PYTHON_URL.format(target["python"]), CACHE / f"python-macos-{arch}.tar.gz",
                           target["python_sha256"])
    with tarfile.open(archive) as tar:
        tar.extractall(resources, filter="data")
    library = resources / "python" / "lib" / f"python{PYTHON_VERSION}"
    site = library / "site-packages"

    print("==> Bibliotecas")
    pip_install(arch, site, "--only-binary=:all:", *requirements(arch))
    pip_install(arch, site, "--no-deps", *NO_DEPS)
    missing = common.missing_dependencies(site, {**ENVIRONMENT, "platform_machine": target["cpu"]})
    if missing:
        raise SystemExit(f"Faltam dependências no macOS: {', '.join(missing)}")
    for folder in (site / "bin", site / "pip", library / "test", library / "idlelib", library / "tkinter"):
        shutil.rmtree(folder, ignore_errors=True)

    print("==> Modelos de ativação")
    models = site / "openwakeword" / "resources" / "models"
    models.mkdir(parents=True, exist_ok=True)
    for name, sha256 in setup_extras.OWW_SHA256.items():
        local = ROOT / "cache" / "openwakeword" / name
        source = local if local.exists() else CACHE / name
        shutil.copy2(common.fetch(f"{setup_extras.OWW_URL}/{name}", source, sha256), models / name)

    print("==> whisper-cli")
    (resources / "whisper").mkdir()
    shutil.copy2(whisper_cli(arch), resources / "whisper" / "whisper-cli")
    (resources / "whisper" / "whisper-cli").chmod(0o755)

    print("==> Notchly")
    app = resources / "app"
    shutil.copytree(SRC / "notchly", app / "notchly", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(SRC / "run.py", app / "run.py")
    shutil.copy2(SRC / "notchly.svg", app / "notchly.svg")
    (app / "notchly" / "VERSION").write_text(version + "\n")
    write_icns(SRC / "notchly.svg", resources / "notchly.icns")
    executable = contents / "MacOS" / "Notchly"
    executable.write_text(LAUNCHER)
    executable.chmod(0o755)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Notchly", "CFBundleDisplayName": "Notchly", "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleVersion": version, "CFBundleShortVersionString": version, "CFBundlePackageType": "APPL",
        "CFBundleExecutable": "Notchly", "CFBundleIconFile": "notchly",
        "LSMinimumSystemVersion": target["minimum"], "LSUIElement": True, "NSHighResolutionCapable": True,
        "NSAppleEventsUsageDescription": "O Notchly controla o Spotify e o app Música quando você pede por voz.",
        "NSMicrophoneUsageDescription": "O Notchly ouve a frase de ativação e os seus pedidos.",
    }))

    # Instalado como root, o app não deixa o usuário gravar: os .pyc precisam ir prontos
    for folder in list(payload.rglob("__pycache__")):
        shutil.rmtree(folder)
    python = shutil.which(f"python{PYTHON_VERSION}")
    if not python:
        raise SystemExit(f"Instale um python{PYTHON_VERSION} para gerar os .pyc.")
    subprocess.run([python, "-I", "-m", "compileall", "-q", "-q", "-j", "0",
                    "--invalidation-mode", "unchecked-hash", "-s", str(payload), "-p", "/Applications",
                    str(payload)], check=False)     # arquivos de exemplo com sintaxe antiga falham
    return payload


# ---------- o .pkg ----------

def bom_entries(bom):
    """Quantos caminhos o BOM lista (o macOS só instala o que está nele)."""
    data = bom.read_bytes()
    index, variables = struct.unpack(">I", data[16:20])[0], struct.unpack(">I", data[24:28])[0]
    position = variables + 4
    for _ in range(struct.unpack(">I", data[variables:variables + 4])[0]):
        block, length = struct.unpack(">IB", data[position:position + 5])
        if data[position + 5:position + 5 + length] == b"Paths":
            address = struct.unpack(">I", data[index + 4 + 8 * block:index + 8 + 8 * block])[0]
            return struct.unpack(">I", data[address + 16:address + 20])[0]
        position += 5 + length
    raise SystemExit("BOM sem a lista de caminhos.")


def cpio_gz(root, target):
    """cpio (formato odc) comprimido, com tudo pertencendo a root:admin. Devolve (arquivos, KB)."""
    count, size = 0, 0

    def entry(out, name, mode, data, ino):
        encoded = name.encode() + b"\0"
        out.write(("070707" + "".join(f"{value:06o}" for value in (0, ino, mode, 0, 80, 1, 0))
                   + f"{0:011o}{len(encoded):06o}{len(data):011o}").encode())
        out.write(encoded)
        out.write(data)

    with open(target, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=6) as out:
        paths = [root] + sorted(root.rglob("*"))
        for ino, path in enumerate(paths, 1):
            info = path.lstat()
            name = "." if path == root else "./" + path.relative_to(root).as_posix()
            if stat.S_ISLNK(info.st_mode):
                mode, data = stat.S_IFLNK | 0o755, str(path.readlink()).encode()
            elif stat.S_ISDIR(info.st_mode):
                mode, data = stat.S_IFDIR | 0o755, b""
            else:
                mode = stat.S_IFREG | (0o755 if info.st_mode & 0o111 else 0o644)
                data = path.read_bytes()
            entry(out, name, mode, data, ino % 0o777777)
            count += 1
            size += len(data)
        entry(out, "TRAILER!!!", 0, b"", 0)
    return count, size // 1024


def write_xar(target, files):
    """O contêiner do .pkg. `files`: {caminho dentro do pacote: arquivo no disco}."""
    tree = {}
    for name, path in files.items():
        *folders, leaf = name.split("/")
        node = tree
        for folder in folders:
            node = node.setdefault(folder, {})
        node[leaf] = Path(path)

    heap, offset, ident = [], 20, 0      # os 20 primeiros bytes são a soma do índice

    def toc(node):
        nonlocal offset, ident
        out = ""
        for name, value in node.items():
            ident += 1
            out += f'<file id="{ident}"><name>{escape(name)}</name>'
            if isinstance(value, dict):
                out += "<type>directory</type><mode>0755</mode>" + toc(value)
            else:
                data = value.read_bytes()
                digest = hashlib.sha1(data).hexdigest()
                out += (f"<type>file</type><mode>0644</mode><data><offset>{offset}</offset>"
                        f"<size>{len(data)}</size><length>{len(data)}</length>"
                        '<encoding style="application/octet-stream"/>'
                        f'<archived-checksum style="sha1">{digest}</archived-checksum>'
                        f'<extracted-checksum style="sha1">{digest}</extracted-checksum></data>')
                heap.append(data)
                offset += len(data)
            out += "</file>"
        return out

    body = toc(tree)
    index = ('<?xml version="1.0" encoding="UTF-8"?><xar><toc><checksum style="sha1">'
             f"<offset>0</offset><size>20</size></checksum>{body}</toc></xar>").encode()
    packed = zlib.compress(index)
    with open(target, "wb") as out:
        out.write(struct.pack(">IHHQQI", 0x78617221, 28, 1, len(packed), len(index), 1))
        out.write(packed)
        out.write(hashlib.sha1(packed).digest())
        for data in heap:
            out.write(data)


def macho_slices(data):
    """{cpu: (assinado, macOS mínimo)} de um programa ou biblioteca do macOS; {} se não for."""
    if data[:4] == b"\xca\xfe\xba\xbe":      # universal: vários programas num arquivo
        count = struct.unpack_from(">I", data, 4)[0]
        slices = {}
        for index in range(min(count, 8) if count < 20 else 0):    # classes Java têm o mesmo começo
            offset, size = struct.unpack_from(">II", data, 8 + 20 * index + 8)
            slices.update(macho_slices(data[offset:offset + size]))
        return slices
    if data[:4] != b"\xcf\xfa\xed\xfe":
        return {}
    cpu = {0x01000007: "x86_64", 0x0100000C: "arm64"}.get(struct.unpack_from("<I", data, 4)[0])
    signed, minimum, offset = False, "", 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        command, size = struct.unpack_from("<II", data, offset)
        if command == 0x1D:                         # LC_CODE_SIGNATURE
            signed = True
        elif command in (0x32, 0x24):               # LC_BUILD_VERSION / LC_VERSION_MIN_MACOSX
            packed = struct.unpack_from("<I", data, offset + (12 if command == 0x32 else 8))[0]
            minimum = f"{packed >> 16}.{(packed >> 8) & 0xFF}"
        offset += size
    return {cpu: (signed, minimum)}


def arm64_problems(root, minimum):
    """O que impediria de rodar no Apple Silicon: biblioteca só de Intel, sem assinatura (nem
    a "ad hoc") ou que pede um macOS mais novo que o mínimo do pacote."""
    wanted = tuple(int(n) for n in minimum.split("."))
    problems = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        with open(path, "rb") as file:
            if file.read(4) not in (b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe"):
                continue
        slices = macho_slices(path.read_bytes())
        if not slices:
            continue
        name = path.relative_to(root)
        signed, needs = slices.get("arm64", (None, ""))
        if signed is None:
            problems.append(f"{name}: sem versão arm64")
        elif not signed:
            problems.append(f"{name}: sem assinatura")
        elif needs and tuple(int(n) for n in needs.split(".")) > wanted:
            problems.append(f"{name}: exige o macOS {needs}")
    return problems


def build(version, arch="intel"):
    target = ARCHS[arch]
    payload = stage_app(version, arch)
    if arch == "arm64":
        problems = arm64_problems(payload, target["minimum"])
        if problems:
            raise SystemExit(f"{len(problems)} problemas para arm64:\n" + "\n".join(problems[:30]))
    print("==> .pkg")
    parts = BUILD / arch / "parts"
    shutil.rmtree(parts, ignore_errors=True)
    scripts = parts / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "postinstall").write_text(POSTINSTALL)
    (scripts / "postinstall").chmod(0o755)
    count, kilobytes = cpio_gz(payload, parts / "Payload")
    cpio_gz(scripts, parts / "Scripts")
    run(mkbom(), "-u", "0", "-g", "80", payload, parts / "Bom")
    if bom_entries(parts / "Bom") != count:
        raise SystemExit(f"O BOM lista {bom_entries(parts / 'Bom')} itens e o pacote tem {count}.")
    (parts / "PackageInfo").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<pkg-info format-version="2" identifier="{BUNDLE_ID}" version="{version}" '
        'install-location="/Applications" auth="root">\n'
        f'  <payload installKBytes="{kilobytes}" numberOfFiles="{count}"/>\n'
        '  <scripts><postinstall file="./postinstall"/></scripts>\n'
        "</pkg-info>\n")
    (parts / "Distribution").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<installer-gui-script minSpecVersion="2">\n'
        "  <title>Notchly</title>\n"
        '  <license file="license.txt"/>\n'
        '  <options customize="never" require-scripts="false" '
        f'hostArchitectures="{"arm64" if arch == "arm64" else "x86_64,arm64"}"/>\n'
        f'  <volume-check><allowed-os-versions><os-version min="{target['minimum']}"/></allowed-os-versions>'
        "</volume-check>\n"
        '  <choices-outline><line choice="notchly"/></choices-outline>\n'
        f'  <choice id="notchly" title="Notchly"><pkg-ref id="{BUNDLE_ID}"/></choice>\n'
        f'  <pkg-ref id="{BUNDLE_ID}" version="{version}" installKBytes="{kilobytes}">#notchly.pkg</pkg-ref>\n'
        "</installer-gui-script>\n")
    output = ROOT / "dist" / f"Notchly-{version}-macos-{arch}.pkg"
    output.parent.mkdir(exist_ok=True)
    write_xar(output, {
        "Distribution": parts / "Distribution",
        "Resources/license.txt": ROOT / "LICENSE",
        "notchly.pkg/Bom": parts / "Bom",
        "notchly.pkg/PackageInfo": parts / "PackageInfo",
        "notchly.pkg/Payload": parts / "Payload",
        "notchly.pkg/Scripts": parts / "Scripts",
    })
    print(f"{output} ({output.stat().st_size / 1e6:.0f} MB, {count} itens)")
    return output


if __name__ == "__main__":
    build(*sys.argv[1:3] or ["0.4.0"])
