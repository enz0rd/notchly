// Layout do painel abaixo do notch (lógica e desenho especial em panel_qt.py).
// Todo texto é PlainText: vem da IA e de páginas da web. Só os campos `rich`,
// já escapados em panel_core.rich_text(), são interpretados.
import QtQuick
import QtQuick.Layouts
import Notchly 1.0

Item {
    id: root

    property var panel: null
    property color accent: "#59ccff"
    property real openness: 0
    property real clock: 0
    property bool animate: true
    readonly property color ink: Qt.rgba(1, 1, 1, 0.92)
    readonly property real cardWidth: panel ? panel.width : 480
    readonly property color accentSoft: Qt.rgba(accent.r, accent.g, accent.b, 0.14)

    width: cardWidth + 2 * glow
    height: column.implicitHeight + 28 + 2 * glow
    focus: true
    Keys.onEscapePressed: bridge.dismiss()

    function toneColor(tone) {
        return tone === "success" ? "#73ffb3" : tone === "warning" ? "#ffbd4d"
             : tone === "danger" ? "#ff6b6b" : accent
    }

    component Label: Text {
        textFormat: Text.PlainText
        color: root.ink
        font.family: uiFont
        font.pixelSize: 13
        wrapMode: Text.NoWrap
    }
    component Muted: Label { color: Qt.rgba(1, 1, 1, 0.58); font.pixelSize: 12 }
    component Caption: Label { color: Qt.rgba(1, 1, 1, 0.45); font.pixelSize: 11 }
    component Value: Label { color: Qt.rgba(1, 1, 1, 0.78); font.pixelSize: 12 }
    component Separator: Rectangle { implicitHeight: 1; color: Qt.rgba(1, 1, 1, 0.07) }
    component Dot: Rectangle { implicitWidth: 6; implicitHeight: 6; radius: width / 2; color: root.accent }

    component Selectable: TextEdit {
        textFormat: TextEdit.PlainText
        readOnly: true
        selectByMouse: true
        color: root.ink
        selectionColor: root.accent
        selectedTextColor: "#04121a"
        font.family: uiFont
        font.pixelSize: 13
        wrapMode: TextEdit.Wrap
    }

    component Press: Rectangle {
        id: press
        property alias text: caption.text
        property string tone: ""          // "", "accent", "danger", "mini", "close"
        signal clicked()
        implicitWidth: caption.implicitWidth + (tone === "mini" || tone === "close" ? 16 : 28)
        implicitHeight: caption.implicitHeight + (tone === "mini" || tone === "close" ? 6 : 14)
        radius: 11
        color: tone === "accent" ? (area.containsMouse ? Qt.lighter(root.accent, 1.12) : root.accent)
             : tone === "danger" ? (area.containsMouse ? "#f2555a" : "#e5484d")
             : tone === "close" ? Qt.rgba(1, 1, 1, area.containsMouse ? 0.08 : 0)
             : Qt.rgba(1, 1, 1, area.containsMouse ? 0.14 : tone === "mini" ? 0.06 : 0.08)
        Behavior on color { ColorAnimation { duration: 180 } }
        Label {
            id: caption
            anchors.centerIn: parent
            font.pixelSize: press.tone === "mini" ? 11 : 13
            font.weight: press.tone === "accent" || press.tone === "danger" ? Font.Bold : Font.Normal
            color: press.tone === "accent" ? "#04121a"
                 : press.tone === "close" ? Qt.rgba(1, 1, 1, area.containsMouse ? 0.9 : 0.5) : root.ink
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: press.clicked()
        }
    }

    component CopyPress: Press {
        id: copier
        property string value: ""
        property string idle: root.panel ? root.panel.labels.copy : ""
        text: idle
        onClicked: {
            bridge.copy(value)
            text = root.panel.labels.copied
            back.restart()
        }
        Timer { id: back; interval: 1600; onTriggered: copier.text = Qt.binding(() => copier.idle) }
    }

    component Fill: Paint {
        id: bar
        property real fraction: 0
        property bool levels: true
        property int delay: 0
        kind: "bar"
        accent: root.accent
        spec: ({fraction: fraction, levels: levels})
        implicitHeight: 8
        Layout.fillWidth: true
        NumberAnimation on progress {
            id: grow
            running: false
            from: 0; to: 1; duration: 900; easing.type: Easing.OutCubic
        }
        Timer { running: true; interval: 150 + bar.delay; onTriggered: grow.start() }
    }

    // ---------------- blocos ----------------

    Component {
        id: textBlock
        Item {
            id: self
            readonly property var b: parent ? parent.block : ({})
            readonly property bool selectable: !!b.selectable
            implicitHeight: selectable ? selected.implicitHeight : formatted.implicitHeight
            Label {
                id: formatted
                visible: !self.selectable
                width: parent.width
                textFormat: Text.RichText
                text: self.b.rich || ""
                wrapMode: Text.Wrap
                color: self.b.style === "muted" ? Qt.rgba(1, 1, 1, 0.58)
                     : self.b.style === "caption" ? Qt.rgba(1, 1, 1, 0.45) : root.ink
                font.pixelSize: ({title: 14, large: 17, muted: 12, caption: 11})[self.b.style] || 13
                font.weight: self.b.style === "title" ? Font.Bold : self.b.style === "large" ? Font.DemiBold : Font.Normal
            }
            Selectable {
                id: selected
                visible: self.selectable
                width: parent.width
                text: self.selectable ? self.b.text : ""
            }
        }
    }

    Component {
        id: statsBlock
        RowLayout {
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 8
            Repeater {
                model: parent.b.items
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 1
                    implicitHeight: tile.implicitHeight + 20
                    radius: 14
                    color: Qt.rgba(1, 1, 1, 0.045)
                    border.color: Qt.rgba(1, 1, 1, 0.05)
                    ColumnLayout {
                        id: tile
                        x: 12; y: 10
                        width: parent.width - 24
                        spacing: 2
                        Muted { text: modelData.label || ""; elide: Text.ElideRight; Layout.fillWidth: true }
                        RowLayout {
                            spacing: 6
                            Label {
                                text: modelData.value || ""
                                font.pixelSize: 24
                                font.weight: Font.Bold
                                elide: Text.ElideRight
                                Layout.maximumWidth: tile.width - (modelData.trend ? 18 : 0)
                            }
                            Label {
                                visible: !!modelData.trend
                                text: modelData.trend === "up" ? "▲" : "▼"
                                color: modelData.trend === "up" ? "#6ff0b0" : "#ff8a8a"
                            }
                        }
                        Caption {
                            visible: !!modelData.hint
                            text: modelData.hint || ""
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }
    }

    Component {
        id: meterBlock
        ColumnLayout {
            readonly property var b: parent ? parent.block : ({})
            spacing: 6
            RowLayout {
                spacing: 8
                Label { text: parent.parent.b.label || ""; elide: Text.ElideRight; Layout.fillWidth: true }
                Value { text: parent.parent.b.display || "" }
            }
            Fill { fraction: parent.b.fraction || 0 }
        }
    }

    Component {
        id: barsBlock
        ColumnLayout {
            id: rows
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 9
            property real valueWidth: 0
            property real labelWidth: 110   // cresce até caber o maior nome (como o Grid do GTK)
            Repeater {
                model: rows.b.items
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    spacing: 10
                    Label {
                        text: modelData.label
                        elide: Text.ElideRight
                        Layout.preferredWidth: rows.labelWidth
                        Layout.maximumWidth: rows.labelWidth
                        Component.onCompleted: rows.labelWidth = Math.min(rows.width * 0.55 || 240,
                                                                          Math.max(rows.labelWidth, implicitWidth))
                    }
                    Fill {
                        implicitHeight: 10
                        fraction: modelData.fraction
                        levels: false
                        delay: index * 60
                    }
                    Value {
                        text: modelData.display
                        horizontalAlignment: Text.AlignRight
                        Layout.preferredWidth: rows.valueWidth
                        onImplicitWidthChanged: rows.valueWidth = Math.max(rows.valueWidth, implicitWidth)
                        Component.onCompleted: rows.valueWidth = Math.max(rows.valueWidth, implicitWidth)
                    }
                }
            }
        }
    }

    Component {
        id: chartBlock
        ColumnLayout {
            id: chartColumn
            readonly property var b: parent ? parent.block : ({legend: [], series: []})
            spacing: 6
            Paint {
                id: chart
                kind: "chart"
                accent: root.accent
                spec: chartColumn.b
                implicitHeight: 160
                Layout.fillWidth: true
                NumberAnimation on progress {
                    id: reveal
                    running: false
                    from: 0; to: 1; duration: 1000; easing.type: Easing.OutCubic
                }
                Timer { running: true; interval: 200; onTriggered: reveal.start() }
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.NoButton
                    onExited: chart.hover = -1
                    onPositionChanged: (mouse) => {
                        const n = Math.max(...chartColumn.b.series.map(s => s.values.length))
                        const w = width - 44
                        const i = chartColumn.b.kind === "bar" ? Math.floor((mouse.x - 38) / (w / n))
                                                               : Math.round((mouse.x - 38) / (w / Math.max(n - 1, 1)))
                        chart.hover = i >= 0 && i < n ? i : -1
                    }
                }
            }
            Row {
                visible: chartColumn.b.legend.length > 0
                spacing: 12
                Repeater {
                    model: chartColumn.b.legend
                    delegate: Row {
                        required property string modelData
                        required property int index
                        spacing: 5
                        Rectangle {
                            width: 8; height: 8; radius: 4
                            anchors.verticalCenter: parent.verticalCenter
                            // mesmas variações de matiz de panel_core.palette()
                            color: Qt.hsla((root.accent.hslHue + [0, 0.13, 0.89, 0.26][index % 4]) % 1,
                                           root.accent.hslSaturation,
                                           Math.min(0.72, root.accent.hslLightness + 0.04 * index), 1)
                        }
                        Caption { text: parent.modelData }
                    }
                }
            }
        }
    }

    Component {
        id: listBlock
        ColumnLayout {
            id: list
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 8
            Repeater {
                model: list.b.items
                delegate: RowLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    spacing: 10
                    Label {
                        visible: !!list.b.ordered
                        text: index + 1
                        color: root.accent
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignRight
                        Layout.preferredWidth: 16
                        Layout.alignment: Qt.AlignTop
                    }
                    Dot { visible: !list.b.ordered; Layout.alignment: Qt.AlignTop; Layout.topMargin: 6 }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Label { textFormat: Text.RichText; text: modelData.rich; wrapMode: Text.Wrap; Layout.fillWidth: true }
                        Muted {
                            visible: !!modelData.subtitle
                            text: modelData.subtitle || ""
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                    Value { visible: !!modelData.value; text: modelData.value || ""; Layout.alignment: Qt.AlignTop }
                }
            }
        }
    }

    Component {
        id: stepsBlock
        Column {
            id: steps
            readonly property var b: parent ? parent.block : ({items: []})
            Repeater {
                model: steps.b.items
                delegate: Item {
                    required property var modelData
                    required property int index
                    readonly property bool last: index === steps.b.items.length - 1
                    width: steps.width
                    height: Math.max(22, stepText.implicitHeight) + (last ? 0 : 12)
                    Paint {
                        kind: "step"
                        accent: root.accent
                        spec: ({done: !!modelData.done, last: parent.last})
                        width: 22
                        height: parent.height
                    }
                    ColumnLayout {
                        id: stepText
                        x: 32
                        width: parent.width - 32
                        spacing: 1
                        Label {
                            text: modelData.title
                            color: modelData.done ? Qt.rgba(1, 1, 1, 0.58) : root.ink
                            font.pixelSize: modelData.done ? 12 : 13
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Caption {
                            visible: !!modelData.subtitle
                            text: modelData.subtitle || ""
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }
    }

    Component {
        id: tableBlock
        GridLayout {
            id: table
            readonly property var b: parent ? parent.block : ({columns: [], cells: [], width: 1})
            columns: b.width
            columnSpacing: 14
            rowSpacing: 7
            Repeater {
                model: table.b.columns
                delegate: Caption {
                    required property string modelData
                    required property int index
                    Layout.row: 0
                    Layout.column: index
                    Layout.fillWidth: index === 0
                    Layout.alignment: index === 0 ? Qt.AlignLeft : Qt.AlignRight
                    text: modelData
                }
            }
            Separator {
                visible: table.b.columns.length > 0
                Layout.row: 1
                Layout.column: 0
                Layout.columnSpan: table.b.width
                Layout.fillWidth: true
            }
            Repeater {
                model: table.b.cells
                delegate: Label {
                    required property var modelData
                    required property int index
                    readonly property int cell: index % table.b.width
                    Layout.row: 2 + Math.floor(index / table.b.width)
                    Layout.column: cell
                    Layout.fillWidth: cell === 0
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: cell === 0 ? 100000 : table.width / Math.max(table.b.width - 1, 1)
                    Layout.alignment: cell === 0 ? Qt.AlignLeft : Qt.AlignRight
                    text: modelData
                    color: cell === 0 ? root.ink : Qt.rgba(1, 1, 1, 0.78)
                    font.pixelSize: cell === 0 ? 13 : 12
                    elide: Text.ElideRight
                }
            }
        }
    }

    Component {
        id: kvBlock
        GridLayout {
            id: kv
            readonly property var b: parent ? parent.block : ({items: []})
            columns: 2
            columnSpacing: 14
            rowSpacing: 7
            Repeater {
                model: kv.b.items
                delegate: Muted {
                    required property var modelData
                    required property int index
                    Layout.row: index
                    Layout.column: 0
                    text: modelData.label
                }
            }
            Repeater {
                model: kv.b.items
                delegate: Selectable {
                    required property var modelData
                    required property int index
                    Layout.row: index
                    Layout.column: 1
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    horizontalAlignment: TextEdit.AlignRight
                    text: modelData.value
                }
            }
        }
    }

    Component {
        id: chipsBlock
        Flow {
            id: chips
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 6
            Repeater {
                model: chips.b.items
                delegate: Rectangle {
                    required property string modelData
                    width: Math.min(chip.implicitWidth + 20, chips.width)
                    height: chip.implicitHeight + 6
                    radius: height / 2
                    color: root.accentSoft
                    Label {
                        id: chip
                        anchors.centerIn: parent
                        text: parent.modelData
                        color: root.accent
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                    }
                }
            }
        }
    }

    Component {
        id: codeBlock
        Rectangle {
            readonly property var b: parent ? parent.block : ({})
            readonly property bool copyable: b.copy !== false
            implicitHeight: code.implicitHeight + 20
            radius: 12
            color: Qt.rgba(1, 1, 1, 0.05)
            border.color: Qt.rgba(1, 1, 1, 0.06)
            ColumnLayout {
                id: code
                x: 12; y: 10
                width: parent.width - 24
                spacing: 6
                RowLayout {
                    visible: !!code.parent.b.language || code.parent.copyable
                    Caption { text: code.parent.b.language || ""; Layout.fillWidth: true }
                    CopyPress { visible: code.parent.copyable; tone: "mini"; value: code.parent.b.text || "" }
                }
                Selectable {
                    text: code.parent.b.text || ""
                    font.family: monoFont
                    font.pixelSize: 12
                    Layout.fillWidth: true
                }
            }
        }
    }

    Component {
        id: calloutBlock
        Rectangle {
            readonly property var b: parent ? parent.block : ({})
            readonly property color tone: root.toneColor(b.tone)
            implicitHeight: note.implicitHeight + 20
            radius: 12
            color: Qt.rgba(tone.r, tone.g, tone.b, 0.09)
            Rectangle { x: 10; y: 10; width: 3; height: parent.height - 20; radius: 1.5; color: parent.tone }
            Label {
                id: note
                x: 23; y: 10
                width: parent.width - 35
                textFormat: Text.RichText
                text: parent.b.rich || ""
                wrapMode: Text.Wrap
            }
        }
    }

    Component {
        id: quoteBlock
        Item {
            readonly property var b: parent ? parent.block : ({})
            implicitHeight: quote.implicitHeight
            Rectangle { width: 3; height: parent.height; radius: 1.5; color: root.accent }
            ColumnLayout {
                id: quote
                x: 15
                width: parent.width - 15
                spacing: 4
                Label {
                    text: "“" + (quote.parent.b.text || "") + "”"
                    font.pixelSize: 17
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                Muted { visible: !!quote.parent.b.author; text: "— " + (quote.parent.b.author || "") }
            }
        }
    }

    Component {
        id: imageBlock
        ColumnLayout {
            id: figure
            readonly property var b: parent ? parent.block : ({})
            spacing: 6
            Image {   // só para saber a proporção; quem desenha é o Paint
                id: probe
                visible: false
                asynchronous: false
                source: figure.b.source || ""
            }
            Paint {
                visible: probe.status === Image.Ready
                kind: "picture"
                spec: ({path: figure.b.image || ""})
                Layout.fillWidth: true
                implicitHeight: probe.status === Image.Ready
                    ? Math.min(260, Math.max(80, Math.round(probe.implicitHeight * width / probe.implicitWidth))) : 0
            }
            Caption { visible: !!figure.b.caption; text: figure.b.caption || ""; wrapMode: Text.Wrap; Layout.fillWidth: true }
        }
    }

    Component {
        id: linksBlock
        ColumnLayout {
            id: links
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 8
            Repeater {
                model: links.b.items
                delegate: Rectangle {
                    id: card
                    required property var modelData
                    readonly property bool photo: !!modelData.image
                    Layout.fillWidth: true
                    implicitHeight: Math.max(linkText.implicitHeight, photo ? 70 : 0) + 16
                    radius: 14
                    color: hit.containsMouse ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.10)
                                             : Qt.rgba(1, 1, 1, 0.04)
                    border.color: hit.containsMouse ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.30)
                                                    : Qt.rgba(1, 1, 1, 0.05)
                    Paint {
                        visible: card.photo
                        kind: "picture"
                        spec: ({path: card.modelData.image || ""})
                        x: 8; y: 8; width: 92; height: 70
                    }
                    ColumnLayout {
                        id: linkText
                        x: card.photo ? 112 : 8
                        y: 8
                        width: card.width - x - 8
                        spacing: 2
                        Label {
                            text: card.modelData.host
                            color: root.accent
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Label {
                            text: card.modelData.title || ""
                            font.pixelSize: 14
                            font.weight: Font.Bold
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Muted {
                            visible: !!card.modelData.snippet
                            text: card.modelData.snippet || ""
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                    MouseArea {
                        id: hit
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: bridge.openLink(card.modelData.url)
                    }
                }
            }
        }
    }

    Component {
        id: buttonsBlock
        RowLayout {
            id: actions
            readonly property var b: parent ? parent.block : ({items: []})
            spacing: 8
            Item { Layout.fillWidth: true }
            Repeater {
                model: actions.b.items
                delegate: Loader {
                    id: slot
                    required property var modelData
                    required property int index
                    sourceComponent: modelData.action === "copy" ? copyAction : openAction
                    Component {
                        id: copyAction
                        CopyPress {
                            tone: slot.index === 0 ? "accent" : ""
                            value: slot.modelData.value
                            idle: slot.modelData.label || root.panel.labels.copy
                        }
                    }
                    Component {
                        id: openAction
                        Press {
                            tone: slot.index === 0 ? "accent" : ""
                            text: slot.modelData.label || "↗"
                            onClicked: bridge.openLink(slot.modelData.value)
                        }
                    }
                }
            }
        }
    }

    Component { id: dividerBlock; Separator {} }

    readonly property var blockTypes: ({
        text: textBlock, stats: statsBlock, meter: meterBlock, bars: barsBlock, chart: chartBlock,
        list: listBlock, steps: stepsBlock, table: tableBlock, kv: kvBlock, chips: chipsBlock,
        code: codeBlock, callout: calloutBlock, quote: quoteBlock, image: imageBlock,
        links: linksBlock, buttons: buttonsBlock, divider: dividerBlock
    })

    // ---------------- card ----------------

    Item {
        id: shell
        anchors.fill: parent
        visible: root.openness > 0.003
        opacity: Math.min(Math.max(root.openness, 0), 1)
        // Sai do notch: desce alguns pixels e cresce a partir do topo, com o "pulo" da mola
        transform: [
            Scale {
                origin.x: root.width / 2
                origin.y: glow
                xScale: 0.92 + 0.08 * root.openness
                yScale: xScale
            },
            Translate { y: (1 - root.openness) * -18 }
        ]

        HoverHandler { onHoveredChanged: bridge.hover(hovered) }
        TapHandler { onPressedChanged: if (pressed) bridge.focusPanel() }

        Paint { kind: "card"; accent: root.accent; anchors.fill: parent }

        ColumnLayout {
            id: column
            x: glow + 16
            y: glow + 14
            width: root.cardWidth - 32
            spacing: 12

            RowLayout {
                spacing: 10
                Paint { kind: "orb"; accent: root.accent; progress: root.clock; implicitWidth: 14; implicitHeight: 14 }
                Label {
                    text: root.panel ? root.panel.title : ""
                    font.pixelSize: 15
                    font.weight: Font.Bold
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                Press { tone: "close"; text: "✕"; onClicked: bridge.dismiss() }
            }

            Flickable {
                id: scroll
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(content.implicitHeight, maxScroll)
                contentWidth: width
                contentHeight: content.implicitHeight
                clip: contentHeight > height
                interactive: contentHeight > height
                boundsBehavior: Flickable.StopAtBounds

                ColumnLayout {
                    id: content
                    width: scroll.width
                    spacing: 14
                    Repeater {
                        model: root.panel ? root.panel.blocks : []
                        delegate: Loader {
                            id: entry
                            required property var modelData
                            required property int index
                            property var block: modelData
                            property real shown: root.animate ? 0 : 1
                            Layout.fillWidth: true
                            sourceComponent: root.blockTypes[modelData.type] || null
                            opacity: shown
                            transform: Translate { y: (1 - entry.shown) * 10 }
                            SequentialAnimation {
                                running: root.animate
                                PauseAnimation { duration: 80 + entry.index * 45 }
                                NumberAnimation {
                                    target: entry; property: "shown"
                                    to: 1; duration: 420; easing.type: Easing.OutCubic
                                }
                            }
                        }
                    }
                }
            }

            RowLayout {   // confirmação fica fora da rolagem
                readonly property var b: root.panel && root.panel.footer ? root.panel.footer : null
                visible: !!b
                spacing: 8
                Caption {
                    text: parent.b && parent.b.hint ? parent.b.hint : ""
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                Press { text: parent.b ? parent.b.deny : ""; onClicked: bridge.answer("deny") }
                Press {
                    text: parent.b ? parent.b.approve : ""
                    tone: parent.b && parent.b.danger ? "danger" : "accent"
                    onClicked: bridge.answer("approve")
                }
            }
        }

        Rectangle {   // barra de rolagem (fora do Flickable, que corta o que sai dele)
            visible: scroll.interactive
            x: glow + root.cardWidth - 9
            width: 4
            radius: 2
            color: Qt.rgba(1, 1, 1, 0.18)
            height: Math.max(24, scroll.height * scroll.visibleArea.heightRatio)
            y: column.y + scroll.y + scroll.visibleArea.yPosition * scroll.height
        }
    }
}
