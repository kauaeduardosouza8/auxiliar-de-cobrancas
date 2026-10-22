import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
    Component.onCompleted: if (visible) Qt.callLater(root.focarTabela)
    ColumnLayout {
        anchors.fill: parent
        spacing: 14
        GridLayout {
            Layout.fillWidth: true
            columns: width > 820 ? 4 : 2
            columnSpacing: 12
            rowSpacing: 12
            MetricCard { Layout.fillWidth: true; compact: root.height < 620; value: String(backend.metricas.clientesAbertos || 0); label: "Clientes em aberto"; helper: "Em todas as listagens" }
            MetricCard { Layout.fillWidth: true; compact: root.height < 620; value: String(backend.metricas.pagamentosDetectados || 0); label: "Pagamentos detectados"; helper: "Aguardando conferência"; markerColor: "#e8b15c" }
            MetricCard { Layout.fillWidth: true; compact: root.height < 620; value: String(backend.metricas.negociacoesAtivas || 0); label: "Negociações ativas"; helper: "Acordos em acompanhamento"; markerColor: "#8faee8" }
            MetricCard { Layout.fillWidth: true; compact: root.height < 620; value: String(backend.metricas.cobrancasHoje || 0); label: "Cobranças hoje"; helper: "Atualizado às " + (backend.metricas.atualizadoEm || "—"); markerColor: backend.cores.success }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 15
            color: backend.cores.surface
            border.width: 1
            border.color: backend.cores.border
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        spacing: 2
                        Text { text: "Listagens recentes"; color: backend.cores.text; font.family: "Segoe UI Variable Display"; font.pixelSize: 18; font.weight: Font.Bold }
                        Text { text: "Acesse rapidamente as carteiras mais atuais"; color: backend.cores.muted; font.family: "Segoe UI Variable"; font.pixelSize: 12 }
                    }
                    Item { Layout.fillWidth: true }
                    ModernButton { text: "Atualizar"; onClicked: backend.atualizar() }
                    ModernButton { text: "Ver todas"; fillColor: backend.cores.accent; hoverColor: Qt.lighter(backend.cores.accent, 1.08); textColor: backend.temaEscuro ? "#10201d" : "#ffffff"; borderColor: backend.cores.accent; onClicked: backend.selecionarPagina(1) }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
                ListView {
                    id: recentes
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6
                    model: backend.listagens.slice(0, 6)
                    focus: visible
                    keyNavigationEnabled: true
                    onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
                    Keys.onReturnPressed: if (currentItem) root.abrirListagemAtual()
                    Keys.onEnterPressed: if (currentItem) root.abrirListagemAtual()
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        property int listagemId: modelData.id
                        width: recentes.width
                        height: 52
                        radius: 10
                        color: recentes.currentIndex === index ? backend.cores.selected : hover.containsMouse ? backend.cores.surface2 : "transparent"
                        border.width: recentes.currentIndex === index ? 1 : 0
                        border.color: backend.cores.accent
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            spacing: 12
                            Rectangle { width: 7; height: 7; radius: 4; color: backend.cores.accent }
                            Text { Layout.fillWidth: true; text: modelData.nome; color: backend.cores.text; font.family: "Segoe UI Variable"; font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight }
                            Text { text: modelData.referencia; color: backend.cores.muted; font.family: "Segoe UI Variable"; font.pixelSize: 12 }
                            Text { text: modelData.abertos + " abertos"; color: backend.cores.accent; font.family: "Segoe UI Variable"; font.pixelSize: 12; font.weight: Font.DemiBold }
                        }
                        MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: recentes.currentIndex=index; onDoubleClicked: root.abrirListagemAtual() }
                    }
                    ScrollBar.vertical: ScrollBar { }
                }
            }
        }
    }
    function focarTabela() {
        if (!visible) return
        if (recentes.count > 0 && recentes.currentIndex < 0) recentes.currentIndex = 0
        recentes.forceActiveFocus()
    }
    function abrirListagemAtual() {
        if (!recentes.currentItem) return
        backend.selecionarPagina(1)
        backend.abrirListagem(recentes.currentItem.listagemId)
    }
}
