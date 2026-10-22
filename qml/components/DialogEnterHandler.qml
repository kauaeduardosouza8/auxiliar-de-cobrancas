import QtQuick
import QtQuick.Controls

Item {
    id: root
    width: 0
    height: 0
    property var dialogs: []
    property var actions: []
    property var pendingDialog: null
    property int pendingIndex: -1

    Shortcut {
        sequence: "Return"
        context: Qt.ApplicationShortcut
        enabled: root.hasActiveDialog()
        onActivated: root.acceptActiveDialog()
    }
    Shortcut {
        sequence: "Enter"
        context: Qt.ApplicationShortcut
        enabled: root.hasActiveDialog()
        onActivated: root.acceptActiveDialog()
    }

    function activeDialog() {
        for (var index = dialogs.length - 1; index >= 0; --index) {
            var dialog = dialogs[index]
            // O foco costuma ficar em um campo ou botão interno, não no Dialog.
            // A visibilidade identifica corretamente a confirmação que está no topo.
            if (dialog && dialog.visible && dialog.enabled) return dialog
        }
        return null
    }
    function activeDialogIndex() {
        for (var index = dialogs.length - 1; index >= 0; --index) {
            var dialog = dialogs[index]
            if (dialog && dialog.visible && dialog.enabled) return index
        }
        return -1
    }
    function hasActiveDialog() {
        return pendingDialog === null && activeDialog() !== null
    }
    function acceptActiveDialog() {
        var index = activeDialogIndex()
        var dialog = index >= 0 ? dialogs[index] : null
        if (!dialog || pendingDialog !== null) return
        pendingDialog = dialog
        pendingIndex = index
        // Aguarda o término do evento de teclado. Isso impede que o mesmo Enter
        // feche o diálogo e acione a linha que recupera o foco logo abaixo.
        Qt.callLater(function() {
            var target = pendingDialog
            var actionIndex = pendingIndex
            pendingDialog = null
            pendingIndex = -1
            if (!target || !target.visible || !target.enabled) return
            var action = actionIndex < actions.length ? actions[actionIndex] : null
            if (typeof action === "function") action()
            else target.accept()
        })
    }
}
