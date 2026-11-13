import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    objectName: "operationalPage_" + moduleKey
    implicitWidth: 0
    implicitHeight: 0
    property string moduleKey: "cartas"
    property string filtro: ""
    property int selecionado: 0
    property string selecionadoNome: ""
    property string selecionadoObservacao: ""
    property string selecionadoStatus: "em_aberto"
    property string selecionadoNegociacaoStatus: ""
    property string selecionadoListagem: ""
    property int selecionadoNegociacaoId: 0
    property int filtroNegociacao: 0
    property var retiradaSpcPendente: ({})
    readonly property bool temSugestoes: moduleKey === "cartas" || moduleKey === "spc"
    property bool mostrandoSugestoes: false
    property double relogioAcompanhamento: Date.now()
    onMostrandoSugestoesChanged: if (mostrandoSugestoes) relogioAcompanhamento = Date.now()
    readonly property bool dialogoAberto: excluir.visible || arquivar.visible || retirarCarta.visible
        || retirarSpc.visible || confirmarRetiradaSpc.visible || novaNegociacao.visible || resolverSugestao.visible
    property int larguraIndicadores: backend.larguraColuna("operacional_indicadores", 150)
    property int larguraNome: backend.larguraColuna("operacional_nome", 300)
    property int larguraCodigo: backend.larguraColuna("operacional_codigo", 100)
    property int larguraCidade: backend.larguraColuna("operacional_cidade", 140)
    property int larguraReferencia: backend.larguraColuna("operacional_referencia", 120)
    property int larguraDetalhe1: backend.larguraColuna("operacional_detalhe1", 150)
    property int larguraDetalhe2: backend.larguraColuna("operacional_detalhe2", 150)
    property int larguraObservacao: backend.larguraColuna("operacional_observacao", 240)
    property int larguraParcelaEsperada: backend.larguraColuna("negociacoes_parcela_esperada", 170)
    readonly property bool exibirIndicadoresEReferencia: moduleKey !== "negociacoes"
    readonly property int espacamentoColunas: exibirIndicadoresEReferencia ? 56 : 48
    readonly property int larguraMinimaCodigo: 52
    readonly property int larguraFlexivelCodigo: Math.max(0, larguraCodigo - larguraMinimaCodigo)
    readonly property real larguraTabelaBase: larguraNome + larguraCidade + larguraDetalhe1 + larguraDetalhe2 + larguraObservacao
        + (exibirIndicadoresEReferencia ? larguraIndicadores + larguraReferencia : larguraParcelaEsperada) + espacamentoColunas
        + larguraMinimaCodigo + larguraFlexivelCodigo
    readonly property real escalaTabela: Math.min(1, Math.max(0.1,
        (width - 28 - espacamentoColunas - larguraMinimaCodigo) / Math.max(1, larguraTabelaBase - espacamentoColunas - larguraMinimaCodigo)))
    readonly property int larguraExibidaCodigo: larguraMinimaCodigo + Math.round(larguraFlexivelCodigo * escalaTabela)
    property string ordem: "nome"
    property bool ascendente: true
    property var linhas: {
        if (backend.operacionalChave !== moduleKey) return []
        var t = root.filtro.toLocaleLowerCase()
        var dados = (root.mostrandoSugestoes ? backend.operacionalSugestoes : backend.operacionalRegistros).filter(function(item) {
            if (root.moduleKey === "negociacoes") {
                if (root.filtroNegociacao === 0 && item.negociacaoStatus === "arquivada") return false
                if (root.filtroNegociacao === 1 && item.negociacaoStatus !== "arquivada") return false
                if (root.filtroNegociacao === 2 && (!item.possivelDuplicidade || item.negociacaoStatus === "arquivada")) return false
            }
            return !t || (item.nome + " " + item.codigo + " " + item.cpf + " " + item.cidade + " " + item.detalhe3 + " " + item.observacao + " " + item.listagem).toLocaleLowerCase().indexOf(t) >= 0
        })
        dados = dados.slice()
        dados.sort(function(a,b) { var av=a[root.ordem],bv=b[root.ordem]; if(typeof av==="string"){av=av.toLocaleLowerCase();bv=String(bv||"").toLocaleLowerCase()} return av===bv?0:(av<bv?(root.ascendente?-1:1):(root.ascendente?1:-1)) })
        return dados
    }
    onLinhasChanged: Qt.callLater(root.sincronizarSelecao)

    function tituloDetalhe1() {
        if (mostrandoSugestoes) return moduleKey === "cartas" ? "LISTAGEM" : "CARTA ENVIADA"
        return moduleKey === "cartas" ? "CARTA ENVIADA" : moduleKey === "negociacoes" ? "DATA DA NEGOCIAÇÃO" : moduleKey === "spc" ? "ATRASO" : "AGENDAMENTO"
    }
    function tituloDetalhe2() {
        if (mostrandoSugestoes) return moduleKey === "cartas" ? "ELEGÍVEL DESDE" : "PRAZO PARA SPC"
        return moduleKey === "cartas" ? "PRAZO PARA SPC" : moduleKey === "negociacoes" ? "VALOR TOTAL" : moduleKey === "spc" ? "INCLUSÃO NO SPC" : "ETAPA"
    }

    onVisibleChanged: if (visible) {
        root.relogioAcompanhamento = Date.now()
        backend.carregarEtapaOperacional(moduleKey)
        Qt.callLater(root.focarTabela)
    }
    Component.onCompleted: if (visible) {
        backend.carregarEtapaOperacional(moduleKey)
        Qt.callLater(root.focarTabela)
    }
    Timer {
        interval: 60000
        repeat: true
        running: root.visible && root.mostrandoSugestoes
        onTriggered: root.relogioAcompanhamento = Date.now()
    }
    Timer {
        interval: 300000
        repeat: true
        running: root.visible && root.moduleKey === "negociacoes"
        onTriggered: backend.carregarEtapaOperacional(root.moduleKey)
    }

    NewNegotiationDialog {
        id: novaNegociacao
        objectName: "newNegotiationDialog_" + root.moduleKey
        onCriada: function(vinculo) {
            busca.clear()
            filtroStatusNegociacao.currentIndex = 0
            root.selecionado = vinculo
            Qt.callLater(root.sincronizarSelecao)
        }
    }
    Shortcut {
        sequence: "Insert"
        enabled: root.visible && root.moduleKey === "negociacoes" && !root.dialogoAberto && !backend.centralAberta
        onActivated: novaNegociacao.open()
    }

    component ToolbarButton: ModernButton {
        implicitHeight: 34
        implicitWidth: contentItem.implicitWidth + leftPadding + rightPadding
        leftPadding: 10
        rightPadding: 10
        font.pixelSize: 12
        cornerRadius: 8
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            visible: root.temSugestoes
            ToolbarButton {
                objectName: "registeredRecordsTab_" + root.moduleKey
                Layout.fillWidth: true
                text: (root.moduleKey === "cartas" ? "Cartas registradas" : "Encaminhamentos registrados")
                    + " (" + (backend.operacionalChave === root.moduleKey ? backend.operacionalMetricas.total || 0 : 0) + ")"
                fillColor: root.mostrandoSugestoes ? "transparent" : backend.cores.selected
                borderColor: root.mostrandoSugestoes ? backend.cores.border : backend.cores.accent
                onClicked: root.abrirSubaba(false)
            }
            ToolbarButton {
                objectName: "suggestionsTab_" + root.moduleKey
                Layout.fillWidth: true
                text: (root.moduleKey === "cartas" ? "Sugestões de envio" : "Sugestões de encaminhamento")
                    + " (" + (backend.operacionalChave === root.moduleKey ? backend.operacionalSugestoes.length : 0) + ")"
                fillColor: root.mostrandoSugestoes ? backend.cores.selected : "transparent"
                borderColor: root.mostrandoSugestoes ? backend.cores.accent : backend.cores.border
                onClicked: root.abrirSubaba(true)
            }
        }
        RowLayout {
            objectName: "operationalMetrics_" + root.moduleKey
            Layout.fillWidth: true
            visible: root.moduleKey === "negociacoes"
            spacing: 6
            Repeater {
                model: root.moduleKey === "negociacoes"
                    ? [
                        {label:"Acordos ativos", value:backend.operacionalMetricas.total || 0, helper:(backend.operacionalMetricas.clientes || 0) + " clientes · " + (backend.operacionalMetricas.duplicados || 0) + " com possível duplicidade"},
                        {label:"Parcelas vencidas em aberto", value:backend.operacionalMetricas.parcelasVencidasAbertas || 0, helper:"Vencimento até hoje", markerColor:"#c68a2f"}
                    ]
                    : []
                Rectangle {
                    id: indicador
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    implicitHeight: 48
                    radius: Math.round(9 * backend.escalaCantos)
                    color: backend.cores.surface
                    border.width: 1
                    border.color: backend.cores.border
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 8
                        Rectangle { width: 4; Layout.fillHeight: true; radius: 2; color: indicador.modelData.markerColor || backend.cores.accent }
                        Text { text: String(indicador.modelData.value); font.pixelSize: 22; font.weight: Font.Bold; color: backend.cores.text }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 0
                            Text { Layout.fillWidth: true; text: indicador.modelData.label; font.pixelSize: 11; font.weight: Font.DemiBold; color: backend.cores.text; elide: Text.ElideRight }
                            Text { Layout.fillWidth: true; visible: text.length > 0; text: indicador.modelData.helper || ""; font.pixelSize: 10; color: backend.cores.muted; elide: Text.ElideRight }
                        }
                    }
                    HoverHandler { id: indicadorHover }
                    ToolTip.visible: indicadorHover.hovered
                    ToolTip.delay: 400
                    ToolTip.text: modelData.label + ": " + modelData.value + (modelData.helper ? "\n" + modelData.helper : "")
                }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: root.mostrandoSugestoes
            text: root.moduleKey === "cartas"
                ? "Clientes com pelo menos quatro meses de atraso na listagem em aberto mais antiga."
                : "Clientes em Cartas enviadas cujo prazo para SPC foi atingido e cuja listagem segue em aberto."
            color: backend.cores.muted
            font.pixelSize: 12
            wrapMode: Text.WordWrap
        }
        GridLayout {
            objectName: "operationalToolbar_" + root.moduleKey
            Layout.fillWidth: true
            columnSpacing: 6
            rowSpacing: 6
            columns: root.moduleKey === "negociacoes"
                ? (root.width >= 1000 ? 6 : root.width >= 580 ? 3 : 2)
                : (root.moduleKey === "cartas" || root.moduleKey === "spc") ? (root.width >= 1000 ? 5 : root.width >= 580 ? 3 : 2)
                : (root.width >= 580 ? 4 : 2)
            TextField {
                id: busca
                objectName: "operationalSearch_" + root.moduleKey
                Layout.fillWidth: true
                Layout.minimumWidth: 100
                implicitHeight: 34
                font.pixelSize: 12
                placeholderText: "Pesquisar clientes..."
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "Pesquisar por nome, CPF, código, cidade, observação ou listagem (Ctrl+F)"
                color: backend.cores.text
                placeholderTextColor: backend.cores.muted
                background: Rectangle { radius: Math.round(10 * backend.escalaCantos); color: backend.cores.fieldPanel; border.width: busca.activeFocus ? 2 : 1; border.color: busca.activeFocus ? backend.cores.accent : backend.cores.border }
                onTextChanged: root.filtro = text
            }
            ToolbarButton { visible: root.moduleKey !== "negociacoes"; text: "Atualizar"; onClicked: backend.carregarEtapaOperacional(root.moduleKey) }
            ToolbarButton {
                objectName: "newNegotiationButton_" + root.moduleKey
                visible: root.moduleKey === "negociacoes"
                text: "Nova negociação"
                fillColor: backend.cores.accent
                borderColor: backend.cores.accent
                textColor: backend.cores.onAccent
                ToolTip.visible: hovered
                ToolTip.text: "Selecionar cliente, conferir listagens e criar um acordo (Insert)."
                onClicked: novaNegociacao.open()
            }
            ToolbarButton {
                objectName: "removeFromLettersButton"
                visible: root.moduleKey === "cartas" && !root.mostrandoSugestoes
                enabled: root.selecionado > 0
                text: "Retirar de Cartas"
                textColor: backend.cores.danger
                ToolTip.visible: hovered
                ToolTip.delay: 400
                ToolTip.text: "Retirar o registro selecionado de Cartas enviadas, preservando o cadastro e as listagens (Delete)."
                onClicked: root.abrirRetiradaCartaSelecionada()
            }
            ToolbarButton {
                objectName: "removeFromSpcButton"
                visible: root.moduleKey === "spc" && !root.mostrandoSugestoes
                enabled: root.selecionado > 0
                text: "Retirar do SPC"
                textColor: backend.cores.danger
                ToolTip.visible: hovered
                ToolTip.delay: 400
                ToolTip.text: "Retirar o cliente selecionado da aba SPC / Advocacia, preservando cadastro e histórico (Delete)."
                onClicked: root.abrirRetiradaSpcSelecionada()
            }
            ComboBox {
                id: filtroStatusNegociacao
                objectName: "negotiationStatusFilter"
                Layout.fillWidth: true
                Layout.minimumWidth: 180
                implicitHeight: 34
                font.pixelSize: 12
                visible: root.moduleKey === "negociacoes"
                model: ["Negociações ativas", "Arquivadas / histórico", "Possíveis duplicidades"]
                contentItem: Text {
                    leftPadding: 10
                    rightPadding: 26
                    text: filtroStatusNegociacao.displayText
                    font: filtroStatusNegociacao.font
                    color: backend.cores.text
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                indicator: Text {
                    x: filtroStatusNegociacao.width - width - 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: "▾"
                    color: backend.cores.muted
                }
                background: Rectangle {
                    radius: Math.round(8 * backend.escalaCantos)
                    color: backend.cores.surface
                    border.color: filtroStatusNegociacao.activeFocus ? backend.cores.accent : backend.cores.border
                }
                onCurrentIndexChanged: root.filtroNegociacao = currentIndex
            }
            ToolbarButton {
                objectName: "negotiationArchiveButton"
                visible: root.moduleKey === "negociacoes"
                enabled: root.selecionadoNegociacaoId > 0
                text: root.selecionadoNegociacaoStatus === "arquivada" ? "Restaurar negociação" : "Arquivar negociação"
                textColor: backend.cores.danger
                onClicked: root.abrirArquivamentoSelecionado()
            }
            ToolbarButton {
                objectName: "operationalMembershipButton_" + root.moduleKey
                visible: !root.mostrandoSugestoes
                enabled: root.selecionado > 0
                text: root.selecionadoStatus === "excluido" ? "Restaurar na listagem" : "Excluir da listagem"
                textColor: root.selecionadoStatus === "excluido" ? backend.cores.success : backend.cores.danger
                onClicked: root.abrirExclusaoSelecionada()
            }
            ToolbarButton {
                objectName: "registerSuggestionButton_" + root.moduleKey
                visible: root.mostrandoSugestoes
                enabled: root.selecionado > 0
                text: root.moduleKey === "cartas" ? "Registrar envio" : "Registrar inclusão"
                fillColor: backend.cores.accent
                borderColor: backend.cores.accent
                textColor: backend.cores.onAccent
                onClicked: root.abrirResolucaoSugestao(false)
            }
            ToolbarButton {
                objectName: "dismissSuggestionButton_" + root.moduleKey
                visible: root.mostrandoSugestoes
                enabled: root.selecionado > 0
                text: "Excluir sugestão"
                textColor: backend.cores.danger
                onClicked: root.abrirResolucaoSugestao(true)
            }
            ToolbarButton { objectName: "operationalOpenCenter_" + root.moduleKey; enabled: root.selecionado > 0; text: "Abrir central"; fillColor: backend.cores.accent; borderColor: backend.cores.accent; textColor: backend.cores.onAccent; onClicked: backend.abrirCentralAcoes(root.selecionado) }
        }
        Rectangle {
            objectName: "operationalTablePanel_" + root.moduleKey
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Math.round(15 * backend.escalaCantos)
            color: backend.cores.surface
            border.width: 1
            border.color: backend.cores.border
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                Row {
                    Layout.fillWidth: true
                    height: 34
                    spacing: 8
                    TableHeaderCell { visible: root.exibirIndicadoresEReferencia; label: "INDICADORES"; settingsKey: "operacional_indicadores"; columnWidth: root.coluna(root.larguraIndicadores); sortable: false; onResized: value=>root.larguraIndicadores=value }
                    TableHeaderCell { label: "CLIENTE"; settingsKey: "operacional_nome"; columnWidth: root.coluna(root.larguraNome); sorted: root.ordem==="nome"; ascending: root.ascendente; onResized: value=>root.larguraNome=value; onSortRequested: root.trocarOrdem("nome") }
                    TableHeaderCell {
                        objectName: "operationalCodeHeader_" + root.moduleKey
                        label: "CÓDIGO"
                        settingsKey: "operacional_codigo"
                        columnWidth: root.larguraExibidaCodigo
                        minimumWidth: root.larguraMinimaCodigo
                        sorted: root.ordem === "codigo"
                        ascending: root.ascendente
                        onResized: value => root.larguraCodigo = value
                        onSortRequested: root.trocarOrdem("codigo")
                    }
                    TableHeaderCell { label: "CIDADE"; settingsKey: "operacional_cidade"; columnWidth: root.coluna(root.larguraCidade); sorted: root.ordem==="cidade"; ascending: root.ascendente; onResized: value=>root.larguraCidade=value; onSortRequested: root.trocarOrdem("cidade") }
                    TableHeaderCell { visible: root.exibirIndicadoresEReferencia; label: "REFERÊNCIA"; settingsKey: "operacional_referencia"; columnWidth: root.coluna(root.larguraReferencia); sorted: root.ordem==="referenciaIso"; ascending: root.ascendente; onResized: value=>root.larguraReferencia=value; onSortRequested: root.trocarOrdem("referenciaIso") }
                    TableHeaderCell { label: root.tituloDetalhe1(); settingsKey: "operacional_detalhe1"; columnWidth: root.coluna(root.larguraDetalhe1); sorted: root.ordem==="detalhe1Ordem"; ascending: root.ascendente; onResized: value=>root.larguraDetalhe1=value; onSortRequested: root.trocarOrdem("detalhe1Ordem") }
                    TableHeaderCell { label: root.tituloDetalhe2(); settingsKey: "operacional_detalhe2"; columnWidth: root.coluna(root.larguraDetalhe2); sorted: root.ordem==="detalhe2Ordem"; ascending: root.ascendente; onResized: value=>root.larguraDetalhe2=value; onSortRequested: root.trocarOrdem("detalhe2Ordem") }
                    TableHeaderCell { objectName: "expectedInstallmentHeader_" + root.moduleKey; visible: root.moduleKey === "negociacoes"; label: "PARCELA EM ABERTO"; settingsKey: "negociacoes_parcela_esperada"; columnWidth: root.coluna(root.larguraParcelaEsperada); sorted: root.ordem==="parcelaEsperadaIso"; ascending: root.ascendente; onResized: value=>root.larguraParcelaEsperada=value; onSortRequested: root.trocarOrdem("parcelaEsperadaIso") }
                    TableHeaderCell {
                        label: root.moduleKey === "negociacoes" ? "PARCELAS / SITUAÇÃO"
                            : root.mostrandoSugestoes && root.moduleKey === "spc" ? "LISTAGEM" : "OBSERVAÇÃO"
                        settingsKey: "operacional_observacao"; columnWidth: root.coluna(root.larguraObservacao)
                        sortable: false; onResized: value=>root.larguraObservacao=value
                    }
                }
                ListView {
                    id: tabela
                    objectName: "operationalTable_" + root.moduleKey
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: root.linhas
                    clip: true
                    spacing: 3
                    focus: visible
                    keyNavigationEnabled: true
                    onCountChanged: Qt.callLater(root.sincronizarSelecao)
                    onCurrentIndexChanged: root.selecionarIndice(currentIndex)
                    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
                    Keys.onReturnPressed: if (currentItem) backend.abrirCentralAcoes(currentItem.vinculoId)
                    Keys.onEnterPressed: if (currentItem) backend.abrirCentralAcoes(currentItem.vinculoId)
                    Keys.onDeletePressed: function(event) {
                        root.executarDeleteSelecionado()
                        event.accepted = true
                    }
                    delegate: Rectangle {
                        id: linhaOperacional
                        required property var modelData
                        required property int index
                        property int vinculoId: modelData.vinculoId
                        readonly property bool selecionada: root.selecionado === vinculoId
                        readonly property string textoSelecionado: selecionada ? backend.cores.onRowSelected : ""
                        width: tabela.width
                        height: backend.alturaLinha
                        radius: Math.round(9 * backend.escalaCantos)
                        color: selecionada ? backend.cores.rowSelected
                            : mouse.containsMouse ? backend.cores.surface2
                            : index % 2 ? backend.cores.rowAlternate : "transparent"
                        border.width: selecionada ? 1 : 0
                        border.color: backend.cores.accent
                        Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                            Item {
                                visible: root.exibirIndicadoresEReferencia
                                width: root.coluna(root.larguraIndicadores)
                                height: parent.height
                                StatusIndicators {
                                    anchors.centerIn: parent
                                    cliente: modelData
                                    agora: root.relogioAcompanhamento
                                    HoverHandler { id: hoverIndicadores }
                                }
                            }
                            Item {
                                width: root.coluna(root.larguraNome)
                                height: parent.height
                                StatusIndicators {
                                    id: alertaParcela
                                    objectName: "negotiationOverdueIndicator_" + modelData.vinculoId
                                    anchors.left: parent.left
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: root.moduleKey === "negociacoes" && !!modelData.parcelaVencidaEmAberto
                                    cliente: ({
                                        parcelaVencidaEmAberto: modelData.parcelaVencidaEmAberto,
                                        parcelasVencidasAbertas: modelData.parcelasVencidasAbertas,
                                        vencimentoAbertoMaisAntigo: modelData.vencimentoAbertoMaisAntigo
                                    })
                                }
                                Text {
                                    anchors.fill: parent
                                    anchors.leftMargin: alertaParcela.visible ? alertaParcela.width + 4 : 0
                                    verticalAlignment: Text.AlignVCenter
                                    text: modelData.nome
                                    color: linhaOperacional.textoSelecionado || backend.cores.text
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                }
                            }
                            Text {
                                objectName: "operationalClientCode_" + modelData.vinculoId
                                width: root.larguraExibidaCodigo
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.codigo
                                color: linhaOperacional.textoSelecionado || backend.cores.text
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                            Text { width: root.coluna(root.larguraCidade); anchors.verticalCenter: parent.verticalCenter; text: modelData.cidade; color: linhaOperacional.textoSelecionado || backend.cores.muted; elide: Text.ElideRight }
                            Text {
                                visible: root.exibirIndicadoresEReferencia
                                width: root.coluna(root.larguraReferencia)
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.referencia + (modelData.statusCodigo === "excluido" ? "  ·  Excluído" : "")
                                color: linhaOperacional.textoSelecionado || (modelData.statusCodigo === "excluido" ? backend.cores.danger : backend.cores.text)
                                font.weight: modelData.statusCodigo === "excluido" ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }
                            Text { width: root.coluna(root.larguraDetalhe1); anchors.verticalCenter: parent.verticalCenter; text: modelData.detalhe1; color: linhaOperacional.textoSelecionado || backend.cores.text; elide: Text.ElideRight }
                            Text { width: root.coluna(root.larguraDetalhe2); anchors.verticalCenter: parent.verticalCenter; text: modelData.detalhe2; color: linhaOperacional.textoSelecionado || backend.cores.accent; elide: Text.ElideRight }
                            Text { objectName: "expectedInstallmentDate_" + modelData.vinculoId; visible: root.moduleKey === "negociacoes"; width: root.coluna(root.larguraParcelaEsperada); anchors.verticalCenter: parent.verticalCenter; text: modelData.parcelaEsperadaBr || "—"; color: linhaOperacional.textoSelecionado || backend.cores.text; elide: Text.ElideRight }
                            Text { width: root.coluna(root.larguraObservacao); anchors.verticalCenter: parent.verticalCenter; text: modelData.detalhe3 || "—"; color: linhaOperacional.textoSelecionado || backend.cores.muted; elide: Text.ElideRight }
                        }
                        MouseArea {
                            id: mouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: {
                                tabela.currentIndex = index
                                root.selecionarIndice(index)
                                tabela.forceActiveFocus()
                            }
                            onDoubleClicked: backend.abrirCentralAcoes(modelData.vinculoId)
                            ToolTip.visible: containsMouse && !hoverIndicadores.hovered
                            ToolTip.delay: 600
                            ToolTip.text: modelData.nome + " · Código " + modelData.codigo
                                + "\nListagem: " + modelData.listagem + (modelData.listagemArquivada ? " (arquivada)" : "")
                                + (root.moduleKey === "negociacoes" ? "\n" + modelData.parcelaEsperadaDescricao : "")
                                + (root.moduleKey === "negociacoes" && modelData.parcelaVencidaEmAberto
                                    ? "\n" + modelData.parcelasVencidasAbertas + " parcela(s) vencida(s) em aberto (vencimento até hoje) · desde " + modelData.vencimentoAbertoMaisAntigo : "")
                                + "\n" + modelData.detalhe3 + "\nSituação na listagem: " + modelData.statusListagem
                        }
                    }
                    ScrollBar.vertical: ScrollBar { }
                }
                Text {
                    visible: root.linhas.length === 0
                    Layout.alignment: Qt.AlignHCenter
                    text: root.mostrandoSugestoes ? "Nenhuma sugestão encontrada." : "Nenhum cliente encontrado nesta etapa."
                    color: backend.cores.muted
                }
            }
        }
    }

    ResponsiveDialog {
        id: resolverSugestao
        objectName: "resolveSuggestionDialog_" + root.moduleKey
        property int alvo: 0
        property bool descarte: false
        property string resumo: ""
        preferredWidth: 500
        title: descarte ? "Excluir sugestão"
            : root.moduleKey === "cartas" ? "Registrar carta enviada" : "Registrar inclusão no SPC / Advocacia"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: GridLayout {
            columns: 2
            Text {
                Layout.columnSpan: 2
                Layout.fillWidth: true
                text: resolverSugestao.resumo
                color: backend.cores.text
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.columnSpan: 2
                Layout.fillWidth: true
                visible: resolverSugestao.descarte
                text: "A sugestão será removida para esta listagem. O vínculo e o histórico do cliente serão preservados."
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            Text {
                visible: !resolverSugestao.descarte
                text: root.moduleKey === "cartas" ? "Data do envio" : "Data da inclusão"
                color: backend.cores.muted
            }
            TextField {
                id: dataSugestao
                objectName: "suggestionDateField_" + root.moduleKey
                visible: !resolverSugestao.descarte
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                color: backend.cores.text
            }
            Text {
                visible: prazoSugestao.visible
                text: "Prazo para SPC (dias)"
                color: backend.cores.muted
            }
            SpinBox {
                id: prazoSugestao
                visible: !resolverSugestao.descarte && root.moduleKey === "cartas"
                from: 1; to: 180; value: backend.prazoCartaSpcPadrao; editable: true
            }
        }
        onOpened: {
            standardButton(Dialog.Save).text = descarte ? "Excluir sugestão" : "Registrar"
            if (!descarte) {
                dataSugestao.forceActiveFocus()
                dataSugestao.selectAll()
            }
        }
        onAccepted: {
            if (descarte) backend.descartarSugestaoCobranca(root.moduleKey, alvo)
            else backend.registrarSugestaoCobranca(root.moduleKey, alvo, dataSugestao.text, prazoSugestao.value)
            Qt.callLater(root.focarTabela)
        }
    }

    ResponsiveDialog {
        id: arquivar
        objectName: "negotiationArchiveDialog"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        property int alvo: 0
        property bool restauracao: false
        property string resumo: ""
        preferredWidth: 550
        title: restauracao ? "Restaurar negociação" : "Arquivar negociação"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { Layout.fillWidth: true; text: arquivar.resumo; color: backend.cores.text; wrapMode: Text.WordWrap; font.bold: true }
            Text {
                Layout.fillWidth: true
                text: arquivar.restauracao
                    ? "O acordo voltará ao acompanhamento com suas parcelas e pagamentos originais. A restauração será bloqueada se existir outro acordo ativo para este cliente."
                    : "Retira somente este acordo das negociações ativas. Cadastro, parcelas, pagamentos e situação nas listagens serão preservados. Você poderá consultá-lo em Arquivadas / histórico."
                color: backend.cores.muted; wrapMode: Text.WordWrap
            }
            TextField { id: motivoArquivamento; objectName: "negotiationArchiveReason"; visible: !arquivar.restauracao; Layout.fillWidth: true; placeholderText: "Motivo obrigatório (ex.: acordo duplicado)"; color: backend.cores.text }
        }
        onOpened: standardButton(Dialog.Save).text = restauracao ? "Restaurar" : "Arquivar"
        onAccepted: {
            var texto = motivoArquivamento.text
            var sucesso = restauracao ? backend.restaurarNegociacaoOperacional(alvo)
                                      : backend.arquivarNegociacaoOperacional(alvo, texto)
            if (!sucesso) Qt.callLater(function() { arquivar.open(); motivoArquivamento.text = texto })
            else Qt.callLater(root.focarTabela)
        }
    }

    ResponsiveDialog {
        id: excluir
        objectName: "operationalDeleteDialog_" + root.moduleKey
        preferredWidth: 500
        title: root.selecionadoStatus === "excluido" ? "Restaurar cliente na listagem" : "Excluir cliente da listagem"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { text: root.selecionadoNome; color: backend.cores.text; font.pixelSize: 15; font.weight: Font.Bold }
            Text {
                Layout.fillWidth: true
                text: root.selecionadoStatus === "excluido"
                    ? "O cliente voltará para Em aberto nesta listagem e continuará nesta etapa de acompanhamento."
                    : "Somente a presença em aberto nesta listagem será alterada. O cliente continuará visível nesta aba de acompanhamento."
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            ComboBox { id: motivo; visible: root.selecionadoStatus !== "excluido"; objectName: "operationalDeleteReason_" + root.moduleKey; Layout.fillWidth: true; editable: true; model: backend.motivosExclusao }
            ScrollView { visible: root.selecionadoStatus !== "excluido"; Layout.fillWidth: true; Layout.preferredHeight: 120; TextArea { id: observacao; color: backend.cores.text; wrapMode: TextEdit.Wrap } }
        }
        onOpened: {
            observacao.text = root.selecionadoObservacao
            standardButton(Dialog.Save).text = root.selecionadoStatus === "excluido" ? "Restaurar" : "Excluir da listagem"
            if (root.selecionadoStatus === "excluido")
                Qt.callLater(function() { excluir.standardButton(Dialog.Save).forceActiveFocus() })
        }
        onAccepted: {
            var textoObservacao = observacao.text
            var sugestaoSpc = root.selecionadoStatus === "excluido"
                ? ({}) : backend.prepararRetiradaSpcAposBaixa(root.selecionado)
            var sucesso = root.selecionadoStatus === "excluido"
                ? backend.restaurarClienteOperacional(root.selecionado)
                : backend.excluirClienteOperacional(
                    root.selecionado, motivo.editText || motivo.currentText, observacao.text)
            if (sucesso) {
                Qt.callLater(root.focarTabela)
                if (sugestaoSpc.devePerguntar) {
                    root.retiradaSpcPendente = sugestaoSpc
                    Qt.callLater(function() { confirmarRetiradaSpc.open() })
                }
            } else Qt.callLater(function() { excluir.open(); observacao.text = textoObservacao })
        }
    }
    ResponsiveDialog {
        id: retirarCarta
        objectName: "removeFromLettersDialog"
        property int alvo: 0
        property string resumo: ""
        preferredWidth: 530
        title: "Retirar de Cartas enviadas"
        standardButtons: Dialog.Save | Dialog.Cancel
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        contentItem: ColumnLayout {
            Text { Layout.fillWidth: true; text: retirarCarta.resumo; color: backend.cores.text; wrapMode: Text.WordWrap; font.bold: true }
            Text {
                Layout.fillWidth: true
                text: "Somente o registro da listagem acima sairá desta aba e voltará para Cobrança. Cadastro, histórico, data da carta e situação nas listagens serão preservados."
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            TextField { id: motivoRetiradaCarta; objectName: "removeFromLettersReason"; Layout.fillWidth: true; placeholderText: "Motivo (opcional)"; color: backend.cores.text }
        }
        onOpened: {
            standardButton(Dialog.Save).text = "Retirar de Cartas"
            Qt.callLater(function() { motivoRetiradaCarta.forceActiveFocus() })
        }
        onAccepted: {
            var texto = motivoRetiradaCarta.text
            if (backend.retirarClienteCartas(alvo, texto)) Qt.callLater(root.focarTabela)
            else Qt.callLater(function() { retirarCarta.open(); motivoRetiradaCarta.text = texto })
        }
    }
    ResponsiveDialog {
        id: retirarSpc
        objectName: "removeFromSpcDialog"
        property int alvo: 0
        property string resumo: ""
        preferredWidth: 550
        title: "Retirar do SPC / Advocacia"
        standardButtons: Dialog.Save | Dialog.Cancel
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        contentItem: ColumnLayout {
            Text { Layout.fillWidth: true; text: retirarSpc.resumo; color: backend.cores.text; wrapMode: Text.WordWrap; font.bold: true }
            Text {
                Layout.fillWidth: true
                text: "O cliente sairá da aba SPC / Advocacia e voltará para Cobrança. Cadastro, histórico, data de inclusão no SPC e situação nas listagens serão preservados."
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            TextField { id: motivoRetiradaSpc; objectName: "removeFromSpcReason"; Layout.fillWidth: true; placeholderText: "Motivo (opcional)"; color: backend.cores.text }
        }
        onOpened: {
            standardButton(Dialog.Save).text = "Retirar do SPC"
            Qt.callLater(function() { motivoRetiradaSpc.forceActiveFocus() })
        }
        onAccepted: {
            var texto = motivoRetiradaSpc.text
            if (backend.retirarClienteSpc(alvo, texto, false)) Qt.callLater(root.focarTabela)
            else Qt.callLater(function() { retirarSpc.open(); motivoRetiradaSpc.text = texto })
        }
    }
    ResponsiveDialog {
        id: confirmarRetiradaSpc
        objectName: "confirmRemoveFromSpcAfterOperationalDelete"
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
            "Vínculo atrasado excluído da listagem " + root.retiradaSpcPendente.listagemOrigem,
            false)
    }
    DialogEnterHandler { dialogs: [excluir, arquivar, retirarCarta, retirarSpc, confirmarRetiradaSpc, resolverSugestao] }

    Shortcut { sequence: "Ctrl+F"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto; onActivated: busca.forceActiveFocus() }
    Shortcut { sequence: "Delete"; context: Qt.ApplicationShortcut; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.selecionado > 0; onActivated: root.executarDeleteSelecionado() }
    Shortcut {
        sequences: ["Alt+Left", "Alt+Right"]
        enabled: root.visible && root.temSugestoes && !backend.centralAberta && !root.dialogoAberto
        onActivated: root.abrirSubaba(!root.mostrandoSugestoes)
    }
    function abrirSubaba(sugestoes) {
        if (sugestoes) backend.carregarEtapaOperacional(root.moduleKey)
        root.mostrandoSugestoes = sugestoes
        Qt.callLater(root.focarTabela)
    }
    function abrirResolucaoSugestao(descarte) {
        if (!root.mostrandoSugestoes || !root.visible || backend.centralAberta || root.dialogoAberto) return
        root.selecionarIndice(tabela.currentIndex)
        if (root.selecionado <= 0) return
        resolverSugestao.alvo = root.selecionado
        resolverSugestao.descarte = descarte
        resolverSugestao.resumo = root.selecionadoNome + "\nListagem: " + root.selecionadoListagem
        dataSugestao.text = Qt.formatDate(new Date(), "dd/MM/yyyy")
        prazoSugestao.value = backend.prazoCartaSpcPadrao
        resolverSugestao.open()
    }
    function executarDeleteSelecionado() {
        if (root.mostrandoSugestoes) root.abrirResolucaoSugestao(true)
        else if (root.moduleKey === "negociacoes") root.abrirArquivamentoSelecionado()
        else if (root.moduleKey === "cartas") root.abrirRetiradaCartaSelecionada()
        else if (root.moduleKey === "spc") root.abrirRetiradaSpcSelecionada()
        else root.abrirExclusaoSelecionada()
    }
    function abrirRetiradaCartaSelecionada() {
        if (root.moduleKey !== "cartas" || !root.visible || backend.centralAberta || root.dialogoAberto) return
        root.selecionarIndice(tabela.currentIndex)
        if (root.selecionado <= 0) return
        retirarCarta.alvo = root.selecionado
        retirarCarta.resumo = root.selecionadoNome + "\nListagem: " + root.selecionadoListagem
        motivoRetiradaCarta.text = ""
        retirarCarta.open()
    }
    function abrirRetiradaSpcSelecionada() {
        if (root.moduleKey !== "spc" || !root.visible || backend.centralAberta || root.dialogoAberto) return
        root.selecionarIndice(tabela.currentIndex)
        if (root.selecionado <= 0) return
        var resumo = backend.prepararRetiradaSpcAposBaixa(root.selecionado)
        retirarSpc.alvo = root.selecionado
        retirarSpc.resumo = root.selecionadoNome + "\nListagem: " + root.selecionadoListagem
            + ((resumo.quantidadeSpc || 0) > 1
                ? "\nTodos os " + resumo.quantidadeSpc + " registros deste cliente sairão da aba."
                : "")
        motivoRetiradaSpc.text = ""
        retirarSpc.open()
    }
    function textoConfirmacaoRetiradaSpc() {
        var dados = root.retiradaSpcPendente || {}
        var quantidade = Number(dados.quantidadeSpc || 0)
        return (dados.nome || "Este cliente") + " está no SPC / Advocacia e teve um vínculo de listagem atrasada excluído.\n\n"
            + "Deseja retirá-lo também da aba SPC / Advocacia?"
            + (quantidade > 1 ? "\nTodos os " + quantidade + " registros de SPC serão retirados." : "")
    }
    function coluna(valor) {
        var minimo = root.width < 520 ? 32 : root.width < 760 ? 42 : 54
        return Math.max(minimo, Math.round(valor * root.escalaTabela))
    }
    function selecionarIndice(index) {
        if (index < 0 || index >= root.linhas.length) {
            root.selecionado = 0
            root.selecionadoNome = ""
            root.selecionadoObservacao = ""
            root.selecionadoStatus = "em_aberto"
            root.selecionadoNegociacaoStatus = ""
            root.selecionadoNegociacaoId = 0
            root.selecionadoListagem = ""
            return
        }
        var item = root.linhas[index]
        root.selecionado = item.vinculoId
        root.selecionadoNome = item.nome
        root.selecionadoObservacao = item.observacao || ""
        root.selecionadoStatus = item.statusCodigo || "em_aberto"
        root.selecionadoNegociacaoStatus = item.negociacaoStatus || ""
        root.selecionadoNegociacaoId = item.negociacaoId || 0
        root.selecionadoListagem = item.listagem || ""
    }
    function sincronizarSelecao() {
        var indice = -1
        for (var i = 0; i < root.linhas.length; i++) {
            if (root.linhas[i].vinculoId === root.selecionado) { indice = i; break }
        }
        if (indice < 0 && root.linhas.length) indice = 0
        tabela.currentIndex = indice
        root.selecionarIndice(indice)
    }
    function focarTabela() {
        if (!visible) return
        if (tabela.count > 0 && tabela.currentIndex < 0) tabela.currentIndex = 0
        root.selecionarIndice(tabela.currentIndex)
        tabela.forceActiveFocus()
    }
    function abrirExclusaoSelecionada() {
        if (!root.visible || backend.centralAberta || root.dialogoAberto) return
        root.selecionarIndice(tabela.currentIndex)
        if (root.selecionado > 0) excluir.open()
    }
    function abrirArquivamentoSelecionado() {
        if (!root.visible || backend.centralAberta || root.dialogoAberto) return
        root.selecionarIndice(tabela.currentIndex)
        if (root.selecionadoNegociacaoId <= 0) return
        arquivar.alvo = root.selecionado
        arquivar.restauracao = root.selecionadoNegociacaoStatus === "arquivada"
        arquivar.resumo = root.selecionadoNome + "\nAcordo #" + root.selecionadoNegociacaoId + " · Listagem " + root.selecionadoListagem
        motivoArquivamento.text = ""
        arquivar.open()
    }
    function trocarOrdem(chave) { if (ordem===chave) ascendente=!ascendente; else { ordem=chave; ascendente=true } }
}
