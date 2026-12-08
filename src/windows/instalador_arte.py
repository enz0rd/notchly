"""
A aparência do .msi: as duas imagens do assistente de instalação, com a identidade
do Notchly, e os textos em português. Os diálogos são os do wixl; aqui trocamos as
imagens e os textos numa cópia deles feita na hora da montagem.

    python3 src/windows/instalador_arte.py <svg> <pasta>     desenha dlgbmp.bmp e bannrbmp.bmp
"""

import shutil
import sys
from pathlib import Path

NAVY, NAVY_DEEP, CYAN, INK, MUTED = "#0e1424", "#070a13", "#48c6ff", "#eef2f8", "#9ea9bf"
# O texto preto do instalador é escrito por cima: à direita da coluna escura (e no
# cabeçalho, à esquerda do selo) o fundo precisa ser claro
SIDE = 164

TEXTS = {
    "Are you sure you want to cancel [ProductName] installation?": "Cancelar a instalação do [ProductName]?",
    "Back": "Voltar", "Cancel": "Cancelar", "Change": "Alterar", "Finish": "Concluir", "Install": "Instalar",
    "Next": "Avançar", "No": "Não", "Yes": "Sim", "Remove": "Remover", "Repair": "Reparar", "Update": "Atualizar",
    "Status:": "Andamento:", "Progress": "Progresso",
    "I accept the terms in the License Agreement": "Aceito os termos da licença",
    "[ProductName] Setup": "Instalação do [ProductName]",
    r"{\WixUI_Font_Title}Please read the [ProductName] License Agreement": r"{\WixUI_Font_Title}Licença do [ProductName]",
    r"{\WixUI_Font_Bigger}Welcome to the [ProductName] Setup Wizard": r"{\WixUI_Font_Bigger}Bem-vindo ao [ProductName]",
    "The Setup Wizard will install [ProductName] on your computer. Click Next to continue or Cancel to exit the "
    "Setup Wizard.": "O [ProductName] será instalado neste computador. Clique em Avançar para continuar.",
    r"{\WixUI_Font_Bigger}Completed the [ProductName] Setup Wizard": r"{\WixUI_Font_Bigger}[ProductName] instalado",
    "Click the Finish button to exit the Setup Wizard.":
        "Clique em Concluir. A configuração do [ProductName] abre em seguida, para escolher voz e modelos.",
    r"{\WixUI_Font_Title}Installing [ProductName]": r"{\WixUI_Font_Title}Instalando o [ProductName]",
    r"{\WixUI_Font_Title}Removing [ProductName]": r"{\WixUI_Font_Title}Removendo o [ProductName]",
    r"{\WixUI_Font_Title}Repairing [ProductName]": r"{\WixUI_Font_Title}Reparando o [ProductName]",
    r"{\WixUI_Font_Title}Updating [ProductName]": r"{\WixUI_Font_Title}Atualizando o [ProductName]",
    r"{\WixUI_Font_Title}Changing [ProductName]": r"{\WixUI_Font_Title}Alterando o [ProductName]",
    "Please wait while the Setup Wizard installs [ProductName].": "Aguarde enquanto o [ProductName] é instalado.",
    "Please wait while the Setup Wizard removes [ProductName].": "Aguarde enquanto o [ProductName] é removido.",
    "Please wait while the Setup Wizard repairs [ProductName].": "Aguarde enquanto o [ProductName] é reparado.",
    "Please wait while the Setup Wizard updates [ProductName].": "Aguarde enquanto o [ProductName] é atualizado.",
    "Please wait while the Setup Wizard changes [ProductName].": "Aguarde enquanto o [ProductName] é alterado.",
    "Please wait while the Setup Wizard prepares to guide you through the installation.": "Preparando a instalação…",
    r"{\WixUI_Font_Title}Change, repair, or remove installation": r"{\WixUI_Font_Title}Reparar ou remover",
    "Select the operation you wish to perform.": "Escolha o que fazer.",
    "The Setup Wizard allows you to change the way [ProductName] features are installed on your computer or to "
    "remove it from your computer. Click Next to continue or Cancel to exit the Setup Wizard.":
        "Aqui você pode reparar ou remover o [ProductName]. Clique em Avançar para continuar.",
    "Lets you change the way features are installed.": "Altera o que está instalado.",
    "Removes [ProductName] from your computer.": "Remove o [ProductName] deste computador.",
    "Repairs errors in the most recent installation by fixing missing and corrupt files, shortcuts, and registry "
    "entries.": "Corrige arquivos ausentes ou corrompidos, atalhos e registros.",
    "[ProductName] cannot be removed.": "O [ProductName] não pode ser removido.",
    "[ProductName] cannot be repaired.": "O [ProductName] não pode ser reparado.",
    "[ProductName] has no independently selectable features.": "O [ProductName] não tem partes opcionais.",
    r"{\WixUI_Font_Title}Ready to install [ProductName]": r"{\WixUI_Font_Title}Pronto para instalar",
    r"{\WixUI_Font_Title}Ready to remove [ProductName]": r"{\WixUI_Font_Title}Pronto para remover",
    r"{\WixUI_Font_Title}Ready to repair [ProductName]": r"{\WixUI_Font_Title}Pronto para reparar",
    r"{\WixUI_Font_Title}Ready to update [ProductName]": r"{\WixUI_Font_Title}Pronto para atualizar",
    r"{\WixUI_Font_Title}Ready to change [ProductName]": r"{\WixUI_Font_Title}Pronto para alterar",
    "Click Install to begin the installation. Click Back to review or change any of your installation settings. "
    "Click Cancel to exit the wizard.": "Clique em Instalar para começar.",
    "Click Remove to remove [ProductName] from your computer. Click Back to review or change any of your "
    "installation settings. Click Cancel to exit the wizard.": "Clique em Remover para tirar o [ProductName].",
    "Click Repair to repair the installation of [ProductName]. Click Back to review or change any of your "
    "installation settings. Click Cancel to exit the wizard.": "Clique em Reparar para começar.",
    "Click Update to update [ProductName] from your computer. Click Back to review or change any of your "
    "installation settings. Click Cancel to exit the wizard.": "Clique em Atualizar para começar.",
    "Click Change to begin the installation. Click Back to review or change any of your installation settings. "
    "Click Cancel to exit the wizard.": "Clique em Alterar para começar.",
    r"{\WixUI_Font_Bigger}[ProductName] Setup Wizard ended prematurely": r"{\WixUI_Font_Bigger}A instalação falhou",
    "[ProductName] Setup Wizard ended prematurely because of an error. Your system has not been modified. To "
    "install this program at a later time, run Setup Wizard again. Click the Finish button to exit the Setup "
    "Wizard.": "Um erro interrompeu a instalação e nada foi alterado. Tente de novo.",
    r"{\WixUI_Font_Bigger}[ProductName] Setup Wizard was interrupted": r"{\WixUI_Font_Bigger}Instalação interrompida",
    "[ProductName] setup was interrupted. Your system has not been modified. To install this program at a later "
    "time, please run the installation again. Click the Finish button to exit the Setup Wizard.":
        "Nada foi alterado. Rode o instalador de novo quando quiser.",
    r"{\WixUI_Font_Bigger}Resuming the [ProductName] Setup Wizard": r"{\WixUI_Font_Bigger}Retomando a instalação",
}


def translated_extension(source, art, target):
    """Copia a extensão "ui" do wixl para `target`, com os textos e as imagens do Notchly."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source / "ui", target / "ui")
    used = set()
    for path in (target / "ui").glob("*.wxs"):
        text = path.read_text(encoding="utf-8")
        for original, portuguese in TEXTS.items():
            for attribute in ("Text", "Title"):
                old = f'{attribute}="{original}"'
                if old in text:
                    text = text.replace(old, f'{attribute}="{portuguese}"')
                    used.add(original)
        path.write_text(text, encoding="utf-8")
    for name in ("dlgbmp.bmp", "bannrbmp.bmp"):
        shutil.copy2(art / name, target / "ui" / "bitmaps" / name)
    return used


def draw(svg, folder):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                               QRadialGradient)
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication([])    # noqa: F841 (as fontes precisam dele)
    icon = QSvgRenderer(str(svg))

    def canvas(width, height):
        image = QImage(width, height, QImage.Format.Format_RGB888)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        return image, painter

    def backdrop(painter, rect, glow):
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0, QColor(NAVY))
        gradient.setColorAt(1, QColor(NAVY_DEEP))
        painter.fillRect(rect, gradient)
        light = QRadialGradient(glow, rect.height() * 0.55)
        color = QColor(CYAN)
        color.setAlpha(70)
        light.setColorAt(0, color)
        color.setAlpha(0)
        light.setColorAt(1, color)
        painter.fillRect(rect, light)

    def text(painter, rect, value, size, color, bold=False):
        font = QFont()
        font.setFamilies(["Inter", "Segoe UI", "Noto Sans", "sans-serif"])
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, value)

    # Tela de boas-vindas e fim: coluna escura com o notch, o ícone e o nome
    image, painter = canvas(493, 312)
    column = QRectF(0, 0, SIDE, 312)
    painter.setClipRect(column)
    backdrop(painter, column, QPointF(SIDE / 2, 20))
    notch = QPainterPath()
    notch.addRoundedRect(QRectF(32, -14, 100, 40), 14, 14)
    painter.fillPath(notch, QColor("#000000"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(CYAN))
    for index, height in enumerate((4, 8, 13, 9, 15, 10, 6, 11, 4)):
        painter.drawRoundedRect(QRectF(55 + index * 6.2, 13 - height / 2, 3, height), 1.5, 1.5)
    icon.render(painter, QRectF(SIDE / 2 - 36, 96, 72, 72))
    text(painter, QRectF(0, 184, SIDE, 36), "Notchly", 25, INK, bold=True)
    text(painter, QRectF(0, 218, SIDE, 40), "Assistente de voz\nno seu computador", 12, MUTED)
    text(painter, QRectF(0, 284, SIDE, 20), "roda na sua máquina", 10, CYAN)
    painter.end()
    image.save(str(folder / "dlgbmp.bmp"), "BMP")

    # Cabeçalho das outras telas: claro, com o selo à direita e um filete embaixo
    image, painter = canvas(493, 58)
    seal = QPainterPath()
    seal.addRoundedRect(QRectF(436, 6, 46, 46), 11, 11)
    painter.fillPath(seal, QColor(NAVY))
    icon.render(painter, QRectF(443, 13, 32, 32))
    painter.fillRect(QRectF(0, 56, 493, 2), QColor(CYAN))
    painter.end()
    image.save(str(folder / "bannrbmp.bmp"), "BMP")


if __name__ == "__main__":
    draw(Path(sys.argv[1]), Path(sys.argv[2]))
