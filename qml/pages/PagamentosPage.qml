import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"

Item {
    id: root
    implicitWidth: 0; implicitHeight: 0
    property int aba: 0
    property int pagamentoConfirmacao: 0
    property string nomeConfirmacao: ""
    property string classificacaoConfirmacao: ""
    property bool corrigindoClassificacao: false
    property var retiradaSpcPendente: ({})
    property var liberacaoPendente: ({})
    property int importacaoSelecionada: 0
    property string arquivoSelecionado: ""
    readonly property bool dialogoAberto: selecionarPeriodo.visible || confirmarPagamento.visible || confirmarExclusao.visible || confirmarImportacao.visible || confirmarRetiradaSpc.visible || confirmarLiberacao.visible
    readonly property int larguraDataHistorico: width < 760 ? 135 : 165
    readonly property int larguraRegistrosHistorico: width < 760 ? 80 : 120
    readonly property int larguraFalhasHistorico: width < 760 ? 130 : 210
    onAbaChanged: Qt.callLater(root.focarConteudoAtual)
    onVisibleChanged: if (visible) { backend.atualizarPagamentos(); Qt.callLater(root.focarConteudoAtual) }
    Component.onCompleted: if (visible) Qt.callLater(root.focarConteudoAtual)
    Timer {
        interval: 300000
        repeat: true
        running: root.visible && (root.aba === 2 || root.aba === 4)
        onTriggered: backend.atualizarPagamentos()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Rectangle {
                Layout.fillWidth: true; Layout.minimumWidth: 0; implicitHeight: 42; radius: 11
                color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
                Text { anchors.fill: parent; anchors.margins: 12; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; text: backend.pagamentosPendentes.length + " aguardando  ·  " + backend.pagamentosEspeciais.length + " especiais  ·  " + backend.pagamentosClassificados.length + " classificados  ·  " + backend.importacoesPagamentos.length + " arquivos"; color: backend.cores.muted; font.pixelSize: 12 }
            }
            ModernButton {
                objectName: "importarPagamentosPorPeriodoButton"
                text: "Importar por período"
                onClicked: selecionarPeriodo.open()
            }
            ModernButton {
                text: "Importar"; fillColor: backend.cores.accent; borderColor: backend.cores.accent; textColor: backend.cores.onAccent
                onClicked: { seletorArquivo.inicio = ""; seletorArquivo.fim = ""; seletorArquivo.open() }
                ToolTip.visible: hovered; ToolTip.text: "Importar planilha com a data no nome do arquivo"
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: root.width < 900 ? 3 : 5
            rowSpacing: 6; columnSpacing: 6
            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: (root.width < 720 ? "Conferir" : "Para conferir") + "  (" + backend.pagamentosPendentes.length + ")"; fillColor: root.aba===0?backend.cores.selected:"transparent"; borderColor: root.aba===0?backend.cores.accent:backend.cores.border; onClicked: root.aba=0 }
            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: (root.width < 720 ? "Especiais" : "Situações especiais") + "  (" + backend.pagamentosEspeciais.length + ")"; fillColor: root.aba===1?backend.cores.selected:"transparent"; borderColor: root.aba===1?backend.cores.accent:backend.cores.border; onClicked: root.aba=1 }
            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Classificados  (" + backend.pagamentosClassificados.length + ")"; fillColor: root.aba===2?backend.cores.selected:"transparent"; borderColor: root.aba===2?backend.cores.accent:backend.cores.border; onClicked: root.aba=2 }
            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: root.width < 720 ? "Importações" : "Histórico de importações"; fillColor: root.aba===3?backend.cores.selected:"transparent"; borderColor: root.aba===3?backend.cores.accent:backend.cores.border; onClicked: root.aba=3 }
            ModernButton {
                objectName: "abaPagamentosTotais"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: "Pagamentos totais"
                fillColor: root.aba===4?backend.cores.selected:"transparent"
                borderColor: root.aba===4?backend.cores.accent:backend.cores.border
                onClicked: { backend.atualizarPagamentos(); root.aba=4 }
                ToolTip.visible: hovered
                ToolTip.text: "Clientes com pagamento total confirmado em todas as listagens (" + backend.pagamentosTotais.length + ")"
            }
        }

        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: childrenRect.height
            Layout.leftMargin: 4
            Layout.rightMargin: 4
            spacing: 14
            visible: root.aba < 3
            Text { text: "Antiguidade da listagem:"; color: backend.cores.muted; font.pixelSize: 11; font.weight: Font.DemiBold }
            Row {
                spacing: 6
                Rectangle {
                    width: 96; height: 12; radius: 6
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: backend.temaEscuro ? "#1D3D35" : "#DFF3EC" }
                        GradientStop { position: 0.5; color: backend.temaEscuro ? "#493522" : "#FCE4C8" }
                        GradientStop { position: 1.0; color: backend.temaEscuro ? "#612A32" : "#F7CBC7" }
                    }
                }
                Text { anchors.verticalCenter: parent.verticalCenter; text: "Recente  →  antiga"; color: backend.cores.muted; font.pixelSize: 11 }
            }
            Text {
                visible: root.aba === 2
                text: "Classificações ficam disponíveis para ajuste manual por 2 dias corridos; depois permanecem apenas no histórico do cliente."
                color: backend.cores.muted
                font.pixelSize: 11
            }
        }

        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            radius: Math.round(15 * backend.escalaCantos); color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
            StackLayout {
                anchors.fill: parent; anchors.margins: 12; currentIndex: root.aba
                PaymentTable { id: pendentes; objectName: "pagamentosPendentesTable"; rows: backend.pagamentosPendentes; shortcutsEnabled: !root.dialogoAberto; onOpenClient: vinculoId => backend.abrirCentralAcoes(vinculoId); onClassify: (id,nome,tipo) => root.confirmarClassificacao(id,nome,tipo) }
                PaymentTable { id: especiais; objectName: "pagamentosEspeciaisTable"; rows: backend.pagamentosEspeciais; shortcutsEnabled: !root.dialogoAberto; onOpenClient: vinculoId => backend.abrirCentralAcoes(vinculoId); onClassify: (id,nome,tipo) => root.confirmarClassificacao(id,nome,tipo) }
                PaymentTable { id: classificados; objectName: "pagamentosClassificadosTable"; rows: backend.pagamentosClassificados; correctionMode: true; groupByListing: true; showOpenListings: true; shortcutsEnabled: !root.dialogoAberto; onOpenClient: vinculoId => backend.abrirCentralAcoes(vinculoId); onClassify: (id,nome,tipo) => root.confirmarCorrecao(id,nome,tipo) }
                Item {
                    ColumnLayout {
                        anchors.fill: parent; spacing: 8
                        Row {
                            Layout.fillWidth: true; Layout.leftMargin: 12; height: 34; spacing: 8
                            Text { width: root.larguraDataHistorico; text: "DATA OU PERÍODO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                            Text { width: Math.max(120,historico.width-root.larguraDataHistorico-root.larguraRegistrosHistorico-root.larguraFalhasHistorico-36); text: "ARQUIVO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                            Text { width: root.larguraRegistrosHistorico; text: "REGISTROS"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                            Text { width: root.larguraFalhasHistorico; text: "SEM CORRESPONDÊNCIA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                        }
                        ListView {
                            id: historico
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 3
                            model: backend.importacoesPagamentos
                            focus: visible
                            keyNavigationEnabled: true
                            onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                            onCurrentIndexChanged: root.selecionarImportacao(currentIndex)
                            onVisibleChanged: if (visible) Qt.callLater(function() { historico.forceActiveFocus() })
                            delegate: Rectangle {
                                required property var modelData; required property int index
                                width: historico.width; height: backend.alturaLinha; radius: Math.round(9 * backend.escalaCantos)
                                color: historico.currentIndex===index ? backend.cores.selected : hover.containsMouse ? backend.cores.surface2 : "transparent"
                                border.width: historico.currentIndex===index ? 1 : 0; border.color: backend.cores.accent
                                Row { anchors.fill: parent; anchors.leftMargin: 12; spacing: 8
                                    Text { width: root.larguraDataHistorico; anchors.verticalCenter: parent.verticalCenter; text: modelData.data; color: backend.cores.text; font.pixelSize: 11 }
                                    Text { width: Math.max(120,historico.width-root.larguraDataHistorico-root.larguraRegistrosHistorico-root.larguraFalhasHistorico-36); anchors.verticalCenter: parent.verticalCenter; text: modelData.arquivo; color: backend.cores.text; font.pixelSize: 11; elide: Text.ElideMiddle }
                                    Text { width: root.larguraRegistrosHistorico; anchors.verticalCenter: parent.verticalCenter; text: modelData.quantidade; color: backend.cores.text; font.pixelSize: 11 }
                                    Text { width: root.larguraFalhasHistorico; anchors.verticalCenter: parent.verticalCenter; text: modelData.semCorrespondencia; color: modelData.semCorrespondencia ? backend.cores.danger : backend.cores.success; font.pixelSize: 11; font.weight: Font.DemiBold }
                                }
                                MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; onClicked: historico.currentIndex=index }
                            }
                            ScrollBar.vertical: ScrollBar { }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Item { Layout.fillWidth: true }
                            ModernButton { text: "Excluir importação"; enabled: root.importacaoSelecionada>0; textColor: backend.cores.danger; onClicked: confirmarExclusao.open() }
                        }
                    }
                }
                TotalPaymentsTable {
                    id: totais; objectName: "pagamentosTotaisTable"
                    rows: backend.pagamentosTotais; shortcutsEnabled: !root.dialogoAberto
                    onOpenClient: vinculoId => backend.abrirCentralAcoes(vinculoId)
                    onRequestRelease: cliente => { root.liberacaoPendente = cliente; confirmarLiberacao.open() }
                }
            }
        }
    }

    function confirmarClassificacao(id,nome,tipo) {
        corrigindoClassificacao=false; pagamentoConfirmacao=id; nomeConfirmacao=nome; classificacaoConfirmacao=tipo; confirmarPagamento.open()
    }

    function confirmarCorrecao(id,nome,tipo) {
        corrigindoClassificacao=true; pagamentoConfirmacao=id; nomeConfirmacao=nome; classificacaoConfirmacao=tipo; confirmarPagamento.open()
    }

    function selecionarImportacao(index) {
        if (index < 0 || index >= backend.importacoesPagamentos.length) {
            importacaoSelecionada = 0
            arquivoSelecionado = ""
            return
        }
        var item = backend.importacoesPagamentos[index]
        importacaoSelecionada = item.id
        arquivoSelecionado = item.arquivo
    }

    function focarConteudoAtual() {
        if (!visible) return
        if (aba === 0) pendentes.forceTableFocus()
        else if (aba === 1) especiais.forceTableFocus()
        else if (aba === 2) classificados.forceTableFocus()
        else if (aba === 4) totais.forceTableFocus()
        else {
            if (historico.count > 0 && historico.currentIndex < 0) historico.currentIndex = 0
            selecionarImportacao(historico.currentIndex)
            historico.forceActiveFocus()
        }
    }

    FileDialog {
        id: seletorArquivo
        objectName: "seletorArquivoPagamentos"
        property string inicio: ""
        property string fim: ""
        title: "Selecionar lista de pagamentos"
        nameFilters: ["Planilhas Excel (*.xlsx)"]
        onAccepted: {
            if (inicio) backend.prepararImportacaoPagamento(selectedFile.toString(), inicio, fim)
            else backend.prepararImportacaoPagamento(selectedFile.toString())
        }
    }

    ResponsiveDialog {
        id: selecionarPeriodo
        objectName: "periodoImportacaoPagamentoDialog"
        title: "Importar pagamentos por período"
        preferredWidth: 450
        onOpened: {
            inicioPeriodo.clear()
            fimPeriodo.clear()
            erroPeriodo.text = ""
            inicioPeriodo.forceActiveFocus()
        }
        contentItem: ColumnLayout {
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: "Informe as datas inicial e final do relatório de pagamentos."
                wrapMode: Text.WordWrap; color: backend.cores.text; font.pixelSize: 12
            }
            Text { text: "Data inicial"; color: backend.cores.text; font.pixelSize: 12 }
            TextField {
                id: inicioPeriodo
                objectName: "inicioPeriodoImportacaoPagamento"
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                onTextChanged: erroPeriodo.text = ""
            }
            Text { text: "Data final"; color: backend.cores.text; font.pixelSize: 12 }
            TextField {
                id: fimPeriodo
                objectName: "fimPeriodoImportacaoPagamento"
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                onTextChanged: erroPeriodo.text = ""
            }
            Text {
                id: erroPeriodo
                objectName: "erroPeriodoImportacaoPagamento"
                Layout.fillWidth: true
                visible: text.length > 0
                wrapMode: Text.WordWrap; color: backend.cores.danger; font.pixelSize: 12
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ModernButton { text: "Cancelar"; onClicked: selecionarPeriodo.reject() }
                ModernButton {
                    objectName: "escolherPlanilhaPorPeriodoButton"
                    text: "Escolher planilha"
                    fillColor: backend.cores.accent; borderColor: backend.cores.accent
                    textColor: backend.cores.onAccent
                    onClicked: selecionarPeriodo.escolherArquivo()
                }
            }
        }

        function escolherArquivo() {
            erroPeriodo.text = backend.erroPeriodoImportacaoPagamento(inicioPeriodo.text, fimPeriodo.text)
            if (erroPeriodo.text) return
            seletorArquivo.inicio = inicioPeriodo.text
            seletorArquivo.fim = fimPeriodo.text
            selecionarPeriodo.accept()
            Qt.callLater(function() { seletorArquivo.open() })
        }
    }

    ResponsiveDialog {
        id: confirmarPagamento; objectName: "paymentClassificationDialog"; preferredWidth: 460
        title: root.corrigindoClassificacao ? "Corrigir classificação" : "Confirmar classificação"
        contentItem: Text { text: (root.corrigindoClassificacao ? "Alterar para " : "Confirmar ") + ({nao_realizado:"não realizado",parcial:"pagamento parcial",total:"pagamento total"})[root.classificacaoConfirmacao] + " para " + root.nomeConfirmacao + "?\n" + (root.classificacaoConfirmacao==="total" ? "A listagem mensal irá para Pagos. SPC, Negociação e parcelas serão mantidos." : root.corrigindoClassificacao ? "A listagem excluída por este pagamento será restaurada para Em aberto." : "O cliente continuará em aberto."); color: backend.cores.text; wrapMode: Text.WordWrap; font.pixelSize: 12 }
        standardButtons: Dialog.Yes | Dialog.No
        onAccepted: {
            var sugestaoSpc = root.classificacaoConfirmacao === "total"
                ? backend.prepararRetiradaSpcPagamento(root.pagamentoConfirmacao) : ({})
            var sucesso = root.corrigindoClassificacao
                ? backend.reclassificarPagamento(root.pagamentoConfirmacao,root.classificacaoConfirmacao)
                : backend.classificarPagamento(root.pagamentoConfirmacao,root.classificacaoConfirmacao)
            if (sucesso && sugestaoSpc.devePerguntar) {
                root.retiradaSpcPendente = sugestaoSpc
                Qt.callLater(function() { confirmarRetiradaSpc.open() })
            }
        }
    }

    ResponsiveDialog {
        id: confirmarLiberacao
        objectName: "confirmarCreditoLiberadoDialog"
        preferredWidth: 500
        title: "Confirmar cliente liberado"
        padding: 20
        background: Rectangle { radius: Math.round(12 * backend.escalaCantos); color: backend.cores.fieldPanel; border.width: 1; border.color: backend.cores.border }
        header: Text {
            text: confirmarLiberacao.title
            padding: 20; bottomPadding: 0
            color: backend.cores.text; font.pixelSize: 18; font.weight: Font.DemiBold
            wrapMode: Text.WordWrap
        }
        footer: Item {
            implicitHeight: 64
            RowLayout {
                anchors.fill: parent; anchors.margins: 14
                Item { Layout.fillWidth: true }
                ModernButton { text: "Cancelar"; onClicked: confirmarLiberacao.reject() }
                ModernButton {
                    text: "Confirmar liberação"
                    fillColor: backend.cores.accent; borderColor: backend.cores.accent
                    textColor: backend.cores.onAccent
                    onClicked: confirmarLiberacao.accept()
                }
            }
        }
        contentItem: Text {
            text: "Confirma que o crédito de " + (root.liberacaoPendente.nome || "")
                + " (código " + (root.liberacaoPendente.codigo || "") + ") já foi liberado no sistema?\n\n"
                + "O cliente sairá de Pagamentos totais. A data, a hora e as listagens conferidas ficarão no histórico do cliente."
            color: backend.cores.text; wrapMode: Text.WordWrap; font.pixelSize: 12
        }
        onAccepted: backend.marcarCreditoLiberado(root.liberacaoPendente.clienteId, root.liberacaoPendente.estadoPagamentos)
        onClosed: { root.liberacaoPendente = ({}); Qt.callLater(totais.forceTableFocus) }
    }

    ResponsiveDialog {
        id: confirmarRetiradaSpc
        objectName: "confirmRemoveFromSpcAfterPayment"
        preferredWidth: 550
        title: "Retirar também do SPC / Advocacia?"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: root.textoConfirmacaoRetiradaSpc()
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: backend.retirarClienteSpc(
            root.retiradaSpcPendente.vinculoOrigem,
            "Pagamento total confirmado na listagem " + root.retiradaSpcPendente.listagemOrigem,
            true)
    }

    ResponsiveDialog {
        id: confirmarExclusao; preferredWidth: 450; title: "Excluir importação"
        contentItem: Text { text: "Excluir a importação “" + root.arquivoSelecionado + "”?\nAs sinalizações desse lote também serão removidas."; color: backend.cores.text; wrapMode: Text.WordWrap; font.pixelSize: 12 }
        standardButtons: Dialog.Yes | Dialog.No
        onAccepted: backend.excluirImportacaoPagamento(root.importacaoSelecionada)
    }

    ResponsiveDialog {
        id: confirmarImportacao; objectName: "confirmarImportacaoPagamentoDialog"; preferredWidth: 510; title: "Prévia da importação"
        contentItem: Column { spacing: 10
            Text {
                width: parent.width
                text: "Arquivo: " + (backend.previewImportacao.arquivo || "")
                    + (backend.previewImportacao.periodo ? "\nPeríodo informado: " + backend.previewImportacao.periodo
                        : "\nData identificada: " + (backend.previewImportacao.data || ""))
                    + "\nRegistros: " + (backend.previewImportacao.quantidade || 0)
                color: backend.cores.text; wrapMode: Text.WordWrap; font.pixelSize: 12
            }
            Rectangle { width: parent.width; height: Math.min(150,amostra.implicitHeight+20); radius: Math.round(9 * backend.escalaCantos); color: backend.cores.surface2; border.width: 1; border.color: backend.cores.border
                Text { id: amostra; anchors.fill: parent; anchors.margins: 10; text: backend.previewImportacao.amostra || ""; color: backend.cores.muted; wrapMode: Text.WordWrap; font.pixelSize: 11 }
            }
        }
        standardButtons: Dialog.Yes | Dialog.No
        onAccepted: backend.confirmarImportacaoPagamento()
        onRejected: backend.cancelarImportacaoPagamento()
    }

    Connections {
        target: backend
        function onImportacaoPreparadaAlterada() { if (Object.keys(backend.previewImportacao).length) confirmarImportacao.open() }
    }
    DialogEnterHandler {
        dialogs: [selecionarPeriodo, confirmarPagamento, confirmarExclusao, confirmarImportacao, confirmarRetiradaSpc, confirmarLiberacao]
        actions: [function() { selecionarPeriodo.escolherArquivo() }]
    }
    Shortcut { sequence: "Alt+Left"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto; onActivated: root.aba = (root.aba + 4) % 5 }
    Shortcut { sequence: "Alt+Right"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto; onActivated: root.aba = (root.aba + 1) % 5 }

    function textoConfirmacaoRetiradaSpc() {
        var dados = root.retiradaSpcPendente || {}
        var quantidade = Number(dados.quantidadeSpc || 0)
        return (dados.nome || "Este cliente") + " está no SPC / Advocacia e teve um pagamento total confirmado em uma listagem atrasada.\n\n"
            + "Deseja retirá-lo também da aba SPC / Advocacia?"
            + (quantidade > 1 ? "\nTodos os " + quantidade + " registros de SPC serão retirados." : "")
    }
}
