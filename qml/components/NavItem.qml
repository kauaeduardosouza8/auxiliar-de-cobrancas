import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string label: ""
    property string shortLabel: ""
    property string iconKey: ""
    property bool selected: false
    property bool compact: false
    property bool keyboardCurrent: false
    readonly property real escalaOrganica: Math.max(0.94, Math.min(1.12, height / 50))
    readonly property real tamanhoIcone: Math.round(29 * escalaOrganica)
    signal activated()
    implicitHeight: 46
    activeFocusOnTab: true

    Keys.onReturnPressed: function(event) {
        root.activated()
        event.accepted = true
    }
    Keys.onEnterPressed: function(event) {
        root.activated()
        event.accepted = true
    }
    Keys.onSpacePressed: function(event) {
        root.activated()
        event.accepted = true
    }

    onSelectedChanged: iconCanvas.requestPaint()

    Rectangle {
        anchors.fill: parent
        radius: 11
        color: root.selected ? backend.cores.selected : mouse.containsMouse ? backend.cores.surface2 : "transparent"
        border.width: root.selected || root.activeFocus || root.keyboardCurrent ? 1 : 0
        border.color: backend.cores.accent
        Behavior on color { ColorAnimation { duration: 130 } }
    }
    Rectangle {
        visible: root.selected
        width: 3
        height: Math.round(22 * root.escalaOrganica)
        radius: 2
        color: backend.cores.accent
        anchors.left: parent.left
        anchors.leftMargin: 3
        anchors.verticalCenter: parent.verticalCenter
    }
    Rectangle {
        width: root.tamanhoIcone
        height: root.tamanhoIcone
        radius: Math.round(8 * root.escalaOrganica)
        anchors.left: parent.left
        anchors.leftMargin: root.compact ? (parent.width-width)/2 : 10
        anchors.verticalCenter: parent.verticalCenter
        color: root.selected ? backend.cores.accentSoft : "transparent"
        border.width: 1
        border.color: root.selected ? backend.cores.accent : backend.cores.border
        Canvas {
            id: iconCanvas
            anchors.centerIn: parent
            width: 18
            height: 18
            scale: Math.max(0.96, Math.min(1.10, root.escalaOrganica))
            onPaint: {
                var c = getContext("2d")
                c.reset()
                c.strokeStyle = root.selected ? backend.cores.accent : backend.cores.muted
                c.fillStyle = c.strokeStyle
                c.lineWidth = 1.7
                c.lineCap = "round"
                c.lineJoin = "round"
                var k = root.iconKey
                if (k === "inicio") {
                    [[2,2],[11,2],[2,11],[11,11]].forEach(function(p){ c.strokeRect(p[0],p[1],5,5) })
                } else if (k === "listagens") {
                    c.strokeRect(3,2,12,14); c.beginPath(); c.moveTo(6,6); c.lineTo(12,6); c.moveTo(6,9); c.lineTo(12,9); c.moveTo(6,12); c.lineTo(11,12); c.stroke()
                } else if (k === "pagamentos") {
                    c.beginPath(); c.arc(9,9,6.5,0,Math.PI*2); c.moveTo(5.5,9); c.lineTo(8,11.5); c.lineTo(12.8,6.5); c.stroke()
                } else if (k === "atualizacoes") {
                    c.beginPath(); c.arc(9,9,6.5,-0.3,Math.PI*1.65); c.moveTo(13.5,3.5); c.lineTo(15.5,3.8); c.lineTo(15.1,5.8); c.stroke()
                } else if (k === "cartas") {
                    c.strokeRect(2,4,14,10); c.beginPath(); c.moveTo(2,5); c.lineTo(9,10); c.lineTo(16,5); c.stroke()
                } else if (k === "negociacoes") {
                    c.beginPath(); c.moveTo(2,7); c.lineTo(6,4); c.lineTo(10,8); c.lineTo(13,5); c.lineTo(16,8); c.moveTo(5,11); c.lineTo(8,14); c.lineTo(14,8); c.stroke()
                } else if (k === "spc") {
                    c.beginPath(); c.moveTo(9,2); c.lineTo(15,4.5); c.lineTo(14,11); c.quadraticCurveTo(12,15,9,16); c.quadraticCurveTo(6,15,4,11); c.lineTo(3,4.5); c.closePath(); c.stroke()
                } else if (k === "clientes") {
                    c.beginPath(); c.arc(9,6,3,0,Math.PI*2); c.moveTo(3.5,16); c.quadraticCurveTo(4,10.5,9,10.5); c.quadraticCurveTo(14,10.5,14.5,16); c.stroke()
                } else if (k === "indicadores") {
                    c.strokeRect(2,10,3,6); c.strokeRect(7.5,6,3,10); c.strokeRect(13,2,3,14)
                } else if (k === "mensagens") {
                    c.beginPath(); c.moveTo(3,2); c.lineTo(15,2); c.lineTo(15,12); c.lineTo(8,12); c.lineTo(3,16); c.closePath(); c.moveTo(6,6); c.lineTo(12,6); c.moveTo(6,9); c.lineTo(10,9); c.stroke()
                } else {
                    c.font = "bold 8px Segoe UI"; c.fillText(root.shortLabel,3,12)
                }
            }
            Connections {
                target: backend
                function onPersonalizacaoAlterada() { iconCanvas.requestPaint() }
                function onTemaAlterado() { iconCanvas.requestPaint() }
            }
            onVisibleChanged: if (visible) requestPaint()
        }
    }
    Text {
        visible: !root.compact
        anchors.left: parent.left
        anchors.leftMargin: 10 + root.tamanhoIcone + Math.round(11 * root.escalaOrganica)
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        text: root.label
        color: root.selected ? backend.cores.text : backend.cores.muted
        font.family: "Segoe UI Variable"
        font.pixelSize: Math.round(13 * Math.max(1, Math.min(1.08, root.escalaOrganica)))
        font.weight: root.selected ? Font.DemiBold : Font.Medium
        elide: Text.ElideRight
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            root.forceActiveFocus()
            root.activated()
        }
    }
    ToolTip.visible: root.compact && mouse.containsMouse
    ToolTip.text: root.label
}
