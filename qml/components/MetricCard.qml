import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card
    property string value: "0"
    property string label: "Indicador"
    property string helper: ""
    property color markerColor: backend.cores.accent
    property bool compact: false
    radius: Math.round(14 * backend.escalaCantos)
    color: backend.cores.surface
    border.width: 1
    border.color: backend.cores.border
    implicitHeight: compact ? 84 : 112

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: card.compact ? 10 : 16
        spacing: card.compact ? 3 : 5
        RowLayout {
            Layout.fillWidth: true
            Rectangle { width: 8; height: 8; radius: 4; color: card.markerColor }
            Text {
                Layout.fillWidth: true
                text: card.label.toUpperCase()
                color: backend.cores.muted
                font.family: backend.fonteTexto
                font.pixelSize: 11
                font.weight: Font.DemiBold
            }
        }
        Text {
            text: card.value
            color: backend.cores.text
            font.family: backend.fonteTitulos
            font.pixelSize: card.compact ? 22 : 27
            font.weight: Font.Bold
        }
        Text {
            Layout.fillWidth: true
            text: card.helper
            color: backend.cores.muted
            font.family: backend.fonteTexto
            font.pixelSize: 11
            elide: Text.ElideRight
        }
    }
}
