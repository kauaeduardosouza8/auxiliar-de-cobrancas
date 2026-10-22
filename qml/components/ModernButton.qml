import QtQuick
import QtQuick.Controls

Button {
    id: control
    property color fillColor: "transparent"
    property color hoverColor: backend.cores.selected
    property color textColor: backend.cores.text
    property color borderColor: backend.cores.border
    property int cornerRadius: 10
    implicitHeight: 38
    leftPadding: 14
    rightPadding: 14
    font.family: "Segoe UI Variable"
    font.pixelSize: 13
    font.weight: Font.DemiBold
    contentItem: Text {
        text: control.text
        color: control.textColor
        font: control.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: control.cornerRadius
        color: control.down ? Qt.darker(control.hoverColor, 1.08) : control.hovered ? control.hoverColor : control.fillColor
        border.width: 1
        border.color: control.activeFocus ? backend.cores.accent : control.borderColor
        Behavior on color { ColorAnimation { duration: 120 } }
    }
}
