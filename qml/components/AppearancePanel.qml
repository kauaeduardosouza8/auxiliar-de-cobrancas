import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Popup {
    id: popup
    signal reordenarAbas()
    width: Math.min(360, Math.max(280, (Overlay.overlay ? Overlay.overlay.width : 380) - 24))
    height: Math.min(430, Math.max(300, (Overlay.overlay ? Overlay.overlay.height : 450) - 24))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    anchors.centerIn: Overlay.overlay
    padding: 0
    background: Rectangle { radius: 18; color: backend.cores.surface; border.width: 1; border.color: backend.cores.border }

    contentItem: ScrollView {
        clip: true
        contentWidth: availableWidth
        ColumnLayout {
        width: popup.availableWidth
        spacing: 14
        Text { text: "Personalizar interface"; color: backend.cores.text; font.family: "Segoe UI Variable Display"; font.pixelSize: 20; font.weight: Font.Bold }
        Text { Layout.fillWidth: true; text: "As preferências visuais são salvas para os próximos usos do programa."; color: backend.cores.muted; wrapMode: Text.WordWrap; font.pixelSize: 12 }
        ModernButton {
            objectName: "abrirOrdemAbas"
            Layout.fillWidth: true
            text: "Reordenar abas"
            onClicked: popup.reordenarAbas()
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
        Text { text: "COR DE DESTAQUE"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
        GridLayout {
            columns: 6; columnSpacing: 10
            Repeater {
                model: ["#74c7b2","#70a8ff","#b898f5","#e8b15c","#e97982","#9ca8ba"]
                Rectangle {
                    required property string modelData
                    width: 38; height: 38; radius: 12; color: modelData
                    border.width: backend.corDestaque.toLowerCase() === modelData ? 3 : 1
                    border.color: backend.cores.text
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.definirCorDestaque(modelData) }
                }
            }
        }
        ModernButton { Layout.fillWidth: true; text: "Escolher qualquer cor..."; onClicked: seletorCor.open() }
        Text { text: "DENSIDADE DAS LISTAGENS"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
        RowLayout {
            spacing: 7
            Repeater {
                model: [{key:"compacta",label:"Compacta"},{key:"padrao",label:"Padrão"},{key:"ampla",label:"Ampla"}]
                ModernButton {
                    required property var modelData
                    text: modelData.label
                    fillColor: backend.densidade === modelData.key ? backend.cores.accentSoft : "transparent"
                    borderColor: backend.densidade === modelData.key ? backend.cores.accent : backend.cores.border
                    onClicked: backend.definirDensidade(modelData.key)
                }
            }
        }
        Text { text: "TEMA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
        ModernButton { Layout.fillWidth: true; text: backend.temaEscuro ? "Usar modo claro" : "Usar modo escuro"; onClicked: backend.alternarTema() }
        Item { Layout.fillHeight: true }
        ModernButton { Layout.alignment: Qt.AlignRight; text: "Concluir"; fillColor: backend.cores.accent; textColor: backend.temaEscuro ? "#10201d" : "#ffffff"; borderColor: backend.cores.accent; onClicked: popup.close() }
        }
    }

    ColorDialog {
        id: seletorCor
        title: "Escolher cor de destaque"
        selectedColor: backend.corDestaque
        onAccepted: backend.definirCorDestaque(selectedColor.toString())
    }
}
