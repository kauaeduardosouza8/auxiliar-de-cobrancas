import QtQuick
import QtQuick.Controls
import QtQuick.Window

Dialog {
    id: control

    property real preferredWidth: 500
    property real preferredHeight: 0
    property real viewportMargin: 20
    readonly property real viewportWidth: Overlay.overlay && Overlay.overlay.width > 0
        ? Overlay.overlay.width : Screen.desktopAvailableWidth
    readonly property real viewportHeight: Overlay.overlay && Overlay.overlay.height > 0
        ? Overlay.overlay.height : Screen.desktopAvailableHeight

    width: Math.min(preferredWidth, Math.max(260, viewportWidth - viewportMargin * 2))
    height: preferredHeight > 0
        ? Math.min(preferredHeight, Math.max(180, viewportHeight - viewportMargin * 2))
        : Math.min(Math.max(implicitHeight, 140), Math.max(180, viewportHeight - viewportMargin * 2))
    anchors.centerIn: Overlay.overlay
    modal: true
    closePolicy: Popup.CloseOnEscape
}
