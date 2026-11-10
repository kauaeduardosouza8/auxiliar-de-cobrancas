import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string label: ""
    property string settingsKey: ""
    property real columnWidth: 120
    property real minimumWidth: 70
    property bool sortable: true
    property bool sorted: false
    property bool ascending: true
    signal resized(real value)
    signal sortRequested()
    width: columnWidth
    height: 32

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: 3
        anchors.bottomMargin: 3
        radius: Math.round(4 * backend.escalaCantos)
        color: backend.cores.header
    }
    Text {
        anchors.left: parent.left
        anchors.leftMargin: backend.temaVisual === "padrao" ? 0 : 5
        anchors.right: resizeHandle.left
        anchors.verticalCenter: parent.verticalCenter
        text: root.label + (root.sorted ? (root.ascending ? "  ▲" : "  ▼") : "")
        color: root.sorted ? backend.cores.headerSorted : backend.cores.headerText
        font.pixelSize: 10
        font.weight: Font.Bold
        elide: Text.ElideRight
    }
    MouseArea {
        anchors.left: parent.left
        anchors.right: resizeHandle.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        enabled: root.sortable
        cursorShape: Qt.PointingHandCursor
        onClicked: root.sortRequested()
    }
    Rectangle {
        id: resizeHandle
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: 7
        height: 22
        color: drag.containsMouse || drag.drag.active ? backend.cores.accent : "transparent"
        opacity: 0.65
        radius: 2
        MouseArea {
            id: drag
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.SizeHorCursor
            property real inicial: 0
            onPressed: inicial = mouseX
            onPositionChanged: {
                if (!pressed) return
                var novo = Math.max(root.minimumWidth, root.columnWidth + mouseX - inicial)
                root.resized(novo)
                if (root.settingsKey) backend.definirLarguraColuna(root.settingsKey, Math.round(novo))
            }
        }
    }
}
