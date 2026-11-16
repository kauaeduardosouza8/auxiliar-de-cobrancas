import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

ScrollView {
    id: root
    implicitWidth: 0
    implicitHeight: 0
    clip: true
    contentWidth: availableWidth
    contentHeight: Math.max(availableHeight, painel.implicitHeight)
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    property real maiorValor: Math.max(1, ...backend.indicadoresSerie.map(function(item) { return item.valor }))
    readonly property int larguraMes: width < 760 ? 80 : 120
    readonly property int larguraQuantidade: width < 760 ? 100 : 150
    onVisibleChanged: if (visible) {
        backend.carregarIndicadores()
        Qt.callLater(root.focarTabela)
    }
    Component.onCompleted: if (visible) {
        backend.carregarIndicadores()
        Qt.callLater(root.focarTabela)
    }

    ColumnLayout {
        id: painel
        width: root.contentWidth
        height: root.contentHeight
        spacing: 10
        GridLayout {
            Layout.fillWidth: true
            columns: root.width >= 900 ? 4 : 2
            columnSpacing: 8
            rowSpacing: 8
            MetricCard { Layout.fillWidth: true; compact: root.width < 900 || root.height < 620; value: String(backend.indicadoresCompletos.clientesAbertos || 0); label: "Clientes em aberto"; helper: "Carteiras ativas" }
            MetricCard { Layout.fillWidth: true; compact: root.width < 900 || root.height < 620; value: String(backend.indicadoresCompletos.clientesQuitados || 0); label: "Pagamentos totais"; helper: "Histórico confirmado"; markerColor: backend.cores.success }
            MetricCard { Layout.fillWidth: true; compact: root.width < 900 || root.height < 620; value: String(backend.indicadoresCompletos.pagamentosParciais || 0); label: "Pagamentos parciais"; helper: "Classificados" }
            MetricCard { Layout.fillWidth: true; compact: root.width < 900 || root.height < 620; value: backend.indicadoresCompletos.valorPagoMes || "R$ 0,00"; label: "Pago no mês"; helper: "Parcelas confirmadas"; markerColor: backend.cores.success }
        }
        MetricCard {
            objectName: "pagamentosAposWhatsAppCard"
            Layout.fillWidth: true
            compact: true
            label: "Pagamentos após cobrança por WhatsApp"
            helper: "Histórico · 1º ao 3º dia corrido após o envio"
            value: {
                const dados = backend.indicadoresCompletos
                const cobrados = dados.clientesCobradosWhatsApp || 0
                const comPagamento = dados.clientesComPagamentoAposWhatsApp || 0
                const percentual = cobrados > 0
                    ? Number(dados.percentualPagamentoAposWhatsApp).toLocaleString(Qt.locale("pt_BR"), 'f', 1) + "%"
                    : "—"
                return comPagamento + " de " + cobrados + " clientes · " + percentual
            }
            ToolTip.visible: detalhesWhatsApp.hovered
            ToolTip.delay: 500
            ToolTip.text: "Cada cliente é contado uma vez entre os envios confirmados com três dias completos de acompanhamento. "
                + "A data do pagamento diário, ou todo o intervalo de um relatório consolidado, deve cair do 1º ao 3º dia após algum desses envios. "
                + "Detecções classificadas como pagamento não realizado são desconsideradas."
            HoverHandler { id: detalhesWhatsApp }
        }
        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            rowSpacing: 10
            columnSpacing: 10
            columns: root.width >= 680 ? 2 : 1
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 620
                Layout.minimumWidth: 0
                Layout.minimumHeight: 150
                radius: 15; color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 12
                    Text { text: "Clientes em aberto por listagem mensal"; color: backend.cores.text; font.pixelSize: 17; font.weight: Font.Bold }
                    Row { Layout.fillWidth: true; height: 30; spacing: 8
                        Text { width: root.larguraMes; text: "MÊS"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                        Text { width: Math.max(40, lista.width - root.larguraMes - root.larguraQuantidade - 24); text: "LISTAGEM"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                        Text { width: root.larguraQuantidade; text: "EM ABERTO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    }
                    ListView {
                        id: lista
                        Layout.fillWidth: true; Layout.fillHeight: true; model: backend.indicadoresListagens; clip: true; spacing: 3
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
                            width: lista.width; height: backend.alturaLinha; radius: 8
                            color: lista.currentIndex === index ? backend.cores.selected : hover.containsMouse ? backend.cores.surface2 : "transparent"
                            border.width: lista.currentIndex === index ? 1 : 0; border.color: backend.cores.accent
                            Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                                Text { width: root.larguraMes; anchors.verticalCenter: parent.verticalCenter; text: modelData.mes; color: backend.cores.muted }
                                Text { width: Math.max(40, lista.width - root.larguraMes - root.larguraQuantidade - 24); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: backend.cores.text; elide: Text.ElideRight }
                                Text { width: root.larguraQuantidade; anchors.verticalCenter: parent.verticalCenter; text: modelData.clientes; color: backend.cores.accent; font.weight: Font.Bold }
                            }
                            MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; onClicked: lista.currentIndex=index; onDoubleClicked: root.abrirListagemAtual() }
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 500
                Layout.minimumWidth: 0
                Layout.minimumHeight: 150
                radius: 15; color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 12
                    Text { text: "Valores pagos por mês"; color: backend.cores.text; font.pixelSize: 17; font.weight: Font.Bold }
                    Text { text: "Somente parcelas confirmadas como pagas"; color: backend.cores.muted; font.pixelSize: 11 }
                    Item {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        Row {
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: 5
                            Repeater {
                                model: backend.indicadoresSerie
                                Item {
                                    required property var modelData
                                    width: Math.max(18, (parent.width - parent.spacing * Math.max(0, backend.indicadoresSerie.length - 1)) / Math.max(1, backend.indicadoresSerie.length))
                                    height: parent.height
                                    Rectangle { anchors.bottom: rotulo.top; anchors.horizontalCenter: parent.horizontalCenter; width: Math.max(8, parent.width * 0.58); height: Math.max(2, (parent.height - 45) * modelData.valor / root.maiorValor); radius: 4; color: backend.cores.success; ToolTip.visible: mouseBarra.containsMouse; ToolTip.text: modelData.valorTexto }
                                    Text { id: rotulo; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; text: modelData.mes.slice(0,5); color: backend.cores.muted; font.pixelSize: 9 }
                                    MouseArea { id: mouseBarra; anchors.fill: parent; hoverEnabled: true }
                                }
                            }
                        }
                    }
                    Text { text: "Cobranças no mês: " + (backend.indicadoresCompletos.cobrancasMes || 0) + "  ·  Contatos: " + (backend.indicadoresCompletos.contatosMes || 0) + "  ·  Negociações: " + (backend.indicadoresCompletos.negociacoes || 0); color: backend.cores.muted; wrapMode: Text.WordWrap }
                }
            }
        }
    }
    function focarTabela() {
        if (!visible) return
        if (lista.count > 0 && lista.currentIndex < 0) lista.currentIndex = 0
        lista.forceActiveFocus()
    }
    function abrirListagemAtual() {
        if (!lista.currentItem) return
        backend.selecionarPaginaPorChave("listagens")
        backend.abrirListagem(lista.currentItem.listagemId)
    }
}
