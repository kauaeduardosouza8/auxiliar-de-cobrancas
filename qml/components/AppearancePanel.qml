import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Popup {
    id: popup
    signal reordenarAbas()
    readonly property bool temaPadrao: backend.temaVisual === "padrao"
    implicitWidth: 380
    width: Math.min(implicitWidth, Math.max(280, (Overlay.overlay ? Overlay.overlay.width : 400) - 24))
    height: Math.min(temaPadrao ? 550 : 400, Math.max(260, (Overlay.overlay ? Overlay.overlay.height : 550) - 24))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    anchors.centerIn: Overlay.overlay
    padding: 14
    background: Rectangle {
        radius: Math.round(18 * backend.escalaCantos)
        color: backend.cores.surface
        border.color: backend.cores.border
    }

    contentItem: ColumnLayout {
        spacing: 12
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: popup.availableWidth
                spacing: 12
                Text {
                    Layout.fillWidth: true
                    text: "Personalizar interface"
                    color: backend.cores.title
                    font.family: backend.fonteTitulos
                    font.pixelSize: 20
                    font.weight: Font.Bold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: "As preferências visuais são salvas para os próximos usos do programa."
                    color: backend.cores.muted
                    wrapMode: Text.WordWrap
                    font.pixelSize: 12
                }
                Text { text: "TEMA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                ComboBox {
                    id: seletorTema
                    objectName: "seletorTemaVisual"
                    Layout.fillWidth: true
                    model: backend.temasVisuais
                    textRole: "nome"
                    valueRole: "id"
                    currentIndex: indexOfValue(backend.temaVisual)
                    onActivated: backend.definirTemaVisual(currentValue)
                    Accessible.name: "Tema da interface"
                    contentItem: Text {
                        leftPadding: 10
                        rightPadding: 28
                        text: seletorTema.displayText
                        color: backend.cores.text
                        font: seletorTema.font
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }
                    indicator: Text {
                        x: seletorTema.width - width - 12
                        anchors.verticalCenter: parent.verticalCenter
                        text: "▾"
                        color: backend.cores.muted
                    }
                    background: Rectangle {
                        radius: Math.round(8 * backend.escalaCantos)
                        color: backend.cores.field
                        border.color: seletorTema.activeFocus ? backend.cores.accent : backend.cores.border
                    }
                    popup.background: Rectangle {
                        radius: Math.round(8 * backend.escalaCantos)
                        color: backend.cores.surface
                        border.color: backend.cores.border
                    }
                    delegate: ItemDelegate {
                        id: opcao
                        required property int index
                        required property var modelData
                        width: ListView.view.width
                        text: modelData.nome
                        highlighted: seletorTema.highlightedIndex === index
                        contentItem: Text {
                            text: opcao.text
                            color: backend.cores.text
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            color: opcao.highlighted || opcao.hovered ? backend.cores.selected : backend.cores.surface
                        }
                    }
                }
                ModernButton {
                    objectName: "alternarModoPadrao"
                    visible: popup.temaPadrao
                    Layout.fillWidth: true
                    text: backend.temaEscuro ? "Usar modo claro" : "Usar modo escuro"
                    onClicked: backend.alternarTema()
                }
                Text {
                    visible: !popup.temaPadrao
                    Layout.fillWidth: true
                    text: backend.temaEscuro ? "Carvão e lima elétrica · modo escuro" : "Pergaminho e vinho · modo claro"
                    color: backend.cores.muted
                    wrapMode: Text.WordWrap
                    font.pixelSize: 12
                }
                ModernButton {
                    objectName: "abrirOrdemAbas"
                    Layout.fillWidth: true
                    text: "Reordenar abas"
                    onClicked: popup.reordenarAbas()
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
                Text {
                    visible: popup.temaPadrao
                    text: "COR DE DESTAQUE"
                    color: backend.cores.muted
                    font.pixelSize: 10
                    font.weight: Font.Bold
                }
                GridLayout {
                    visible: popup.temaPadrao
                    columns: 6
                    columnSpacing: 10
                    Repeater {
                        model: ["#74c7b2", "#70a8ff", "#b898f5", "#e8b15c", "#e97982", "#9ca8ba"]
                        Rectangle {
                            required property string modelData
                            width: 38; height: 38; radius: 12; color: modelData
                            border.width: backend.corDestaque.toLowerCase() === modelData ? 3 : 1
                            border.color: backend.cores.text
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: backend.definirCorDestaque(modelData)
                            }
                        }
                    }
                }
                ModernButton {
                    visible: popup.temaPadrao
                    Layout.fillWidth: true
                    text: "Escolher qualquer cor..."
                    onClicked: seletorCor.open()
                }
                Text { text: "DENSIDADE DAS LISTAGENS"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                RowLayout {
                    spacing: 7
                    Repeater {
                        model: [{key:"compacta",label:"Compacta"}, {key:"padrao",label:"Padrão"}, {key:"ampla",label:"Ampla"}]
                        ModernButton {
                            required property var modelData
                            text: modelData.label
                            fillColor: backend.densidade === modelData.key ? backend.cores.accentSoft : "transparent"
                            borderColor: backend.densidade === modelData.key ? backend.cores.accent : backend.cores.border
                            onClicked: backend.definirDensidade(modelData.key)
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
                Text { text: "DDD PADRÃO (TELEFONES SEM DDD)"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TextField {
                        id: campoDddPadrao
                        objectName: "campoDddPadrao"
                        Layout.fillWidth: true
                        text: backend.dddPadrao
                        placeholderText: "Ex.: 11 (opcional)"
                        maximumLength: 2
                        color: backend.cores.text
                        placeholderTextColor: backend.cores.muted
                        Accessible.name: "DDD padrão para telefones sem código de área"
                        onAccepted: backend.definirDddPadrao(text)
                        background: Rectangle {
                            radius: Math.round(8 * backend.escalaCantos)
                            color: backend.cores.field
                            border.color: campoDddPadrao.activeFocus ? backend.cores.accent : backend.cores.border
                        }
                    }
                    ModernButton {
                        objectName: "salvarDddPadraoButton"
                        text: "Aplicar"
                        onClicked: backend.definirDddPadrao(campoDddPadrao.text)
                    }
                }
                Connections {
                    target: backend
                    function onDddPadraoAlterado() {
                        campoDddPadrao.text = backend.dddPadrao
                    }
                }
            }
        }
        ModernButton {
            Layout.alignment: Qt.AlignRight
            text: "Concluir"
            fillColor: backend.cores.accent
            textColor: backend.cores.onAccent
            borderColor: backend.cores.accent
            onClicked: popup.close()
        }
    }

    ColorDialog {
        id: seletorCor
        title: "Escolher cor de destaque"
        selectedColor: backend.corDestaque
        onAccepted: backend.definirCorDestaque(selectedColor.toString())
    }
}
