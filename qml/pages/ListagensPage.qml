import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"

Item {
    id: root
    objectName: "listagensPage"
    implicitWidth: 0
    implicitHeight: 0
    property string filtro: ""
    property string filtroCliente: ""
    property bool detalhe: Object.keys(backend.listagemAberta).length > 0
    readonly property int listagemVisivelId: visible ? (backend.listagemAberta.id || 0) : 0
    property int espacamentoColuna: 8
    property int margemTabela: 12
    property int larguraIndicadores: backend.larguraColuna("listagens_clientes_indicadores", 150)
    property int larguraCidade: backend.larguraColuna("listagens_clientes_cidade", 135)
    property int larguraAcompanhamento: backend.larguraColuna("listagens_clientes_acompanhamento", 165)
    property int larguraCodigo: backend.larguraColuna("listagens_clientes_codigo", 90)
    property int larguraDataExclusao: backend.larguraColuna("listagens_clientes_data_exclusao", 145)
    property int larguraOrigemExclusao: backend.larguraColuna("listagens_clientes_origem_exclusao", 185)
    readonly property bool mostrarExclusao: abaClientes === 1
    property real larguraNome: backend.larguraColuna("listagens_clientes_nome", 250)
    property int larguraReferencia: backend.larguraColuna("listagens_referencia", 120)
    property int larguraNumero: backend.larguraColuna("listagens_numero", 92)
    property int larguraPagamentos: backend.larguraColuna("listagens_pagamentos", 185)
    property real larguraNomeListagem: backend.larguraColuna("listagens_nome", 340)
    readonly property real larguraBaseListagens: larguraNomeListagem + larguraReferencia + larguraNumero * 3 + larguraPagamentos + espacamentoColuna * 5 + margemTabela * 2
    readonly property real larguraBaseClientes: larguraIndicadores + larguraNome + larguraCidade + larguraCodigo
        + (mostrarExclusao ? larguraDataExclusao + larguraOrigemExclusao : larguraAcompanhamento)
        + espacamentoColuna * (mostrarExclusao ? 5 : 4) + margemTabela * 2
    readonly property real escalaListagens: Math.min(1, Math.max(0.68, (width - 30) / Math.max(1, larguraBaseListagens)))
    readonly property real escalaClientes: Math.min(1, Math.max(0.58, (width - 30) / Math.max(1, larguraBaseClientes)))
    property int listagemSelecionada: 0
    property string listagemSelecionadaNome: ""
    property int vinculoSelecionado: 0
    property string clienteSelecionadoNome: ""
    property string clienteSelecionadoStatus: ""
    property string clienteSelecionadoObservacao: ""
    property string clienteSelecionadoAgendado: ""
    property string clienteSelecionadoAgendamentoObservacao: ""
    property string telefoneWhatsAppPreparado: ""
    property var telefonesWhatsAppDisponiveis: []
    property int vinculoWhatsAppPreparado: 0
    property string nomeWhatsAppPreparado: ""
    property string modeloWhatsAppPreparado: ""
    property string situacaoWhatsAppPreparada: ""
    property string dataCalendarioSelecionada: ""
    property bool clienteSelecionadoTelefoneInvalido: false
    property var retiradaSpcPendente: ({})
    property int clienteAdicionarId: 0
    property string filtroFlag: "todas"
    property int abaClientes: 0
    property string ordemListagem: "dataIso"
    property bool ordemListagemAsc: false
    property string ordemCliente: "nome"
    property bool ordemClienteAsc: true
    onMostrarExclusaoChanged: {
        if (!mostrarExclusao && (ordemCliente === "dataExclusaoIso" || ordemCliente === "origemExclusao")) {
            ordemCliente = "nome"
            ordemClienteAsc = true
        }
    }
    property double relogioAcompanhamento: Date.now()
    property var estadoVisualPendente: null
    property var listagensExibidas: {
        var dados = backend.listagens.filter(function(item) { return !root.filtro || item.nome.toLocaleLowerCase().indexOf(root.filtro) >= 0 || item.referencia.indexOf(root.filtro) >= 0 })
        return root.ordenar(dados, root.ordemListagem, root.ordemListagemAsc)
    }
    // Carteiras mensais: mês atual e os cinco anteriores ficam visíveis.
    property string mesAtualListagens: Qt.formatDateTime(new Date(relogioAcompanhamento), "yyyy-MM")
    property var anosListagensExpandidos: ({})
    property var linhasListagens: agruparListagens(listagensExibidas, mesAtualListagens, anosListagensExpandidos, filtro)

    function agruparListagens(dados, mesAtual, expandidos, buscaAtiva) {
        var partes = mesAtual.split("-")
        var limite = Number(partes[0]) * 12 + Number(partes[1]) - 1 - 5
        var grupos = ({})
        dados.forEach(function(item) {
            var referencia = String(item.dataIso || "")
            var ano = referencia.slice(0, 4)
            var mes = Number(referencia.slice(5, 7))
            var valida = /^\d{4}-\d{2}-\d{2}$/.test(referencia) && mes >= 1 && mes <= 12
            var recente = !valida || Number(ano) * 12 + mes - 1 >= limite
            var chave = (recente ? "recentes-" : "antigas-") + (valida ? ano : "sem-data")
            if (!grupos[chave]) grupos[chave] = { chave: chave, ano: valida ? ano : "Sem referência", recente: recente, itens: [] }
            grupos[chave].itens.push(item)
        })
        var resultado = []
        Object.keys(grupos).sort(function(a, b) {
            if (grupos[a].recente !== grupos[b].recente) return grupos[a].recente ? -1 : 1
            return grupos[b].ano.localeCompare(grupos[a].ano)
        }).forEach(function(chave) {
            var grupo = grupos[chave]
            var aberto = grupo.recente || !!expandidos[chave] || !!buscaAtiva
            resultado.push({ grupo: true, chave: chave, recente: grupo.recente, expandido: aberto,
                titulo: grupo.ano + (grupo.recente ? " · Listagens recentes" : " · Listagens anteriores") + "  (" + grupo.itens.length + ")",
                id: 0, nome: "", referencia: "", abertos: 0, cobrados: 0, detectados: 0, pagamentosTotais: 0, total: 0 })
            if (aberto) resultado = resultado.concat(grupo.itens)
        })
        return resultado
    }
    function alternarGrupoListagens(chave) {
        if (root.filtro) return
        var posicao = lista.contentY
        var expandidos = Object.assign({}, root.anosListagensExpandidos)
        expandidos[chave] = !expandidos[chave]
        root.anosListagensExpandidos = expandidos
        Qt.callLater(function() {
            for (var i = 0; i < root.linhasListagens.length; ++i) {
                if (root.linhasListagens[i].chave === chave) {
                    lista.currentIndex = i
                    root.selecionarListagemPorIndice(i)
                    break
                }
            }
            lista.contentY = Math.max(lista.originY, Math.min(posicao, lista.originY + Math.max(0, lista.contentHeight - lista.height)))
        })
    }
    function ativarLinhaListagens(indice) {
        var item = root.linhasListagens[indice]
        if (!item) return
        if (item.grupo) {
            if (!item.recente) root.alternarGrupoListagens(item.chave)
        } else backend.abrirListagem(item.id)
    }
    property var clientesExibidos: {
        var dados = backend.clientesListagem.filter(function(item) {
            var situacaoOk = root.abaClientes === 0
                ? item.status === "Em aberto"
                : root.abaClientes === 1
                    ? item.status === "Excluído"
                    : root.abaClientes === 2
                        ? item.status === "Em aberto" && item.telefoneInvalido
                        : item.pagamentoParcial
            var flagOk = root.filtroFlag === "todas"
                || (root.filtroFlag === "somente_fixo" ? item.somenteTelefoneFixo
                    : root.filtroFlag === "sem_flag" ? !item.flagCor && !item.somenteTelefoneFixo
                    : item.flagCor === root.filtroFlag)
            var nomeOk = !root.filtroCliente || String(item.nome || "").toLocaleLowerCase().indexOf(root.filtroCliente) >= 0
            return situacaoOk && flagOk && nomeOk
        })
        return root.ordenar(dados, root.ordemCliente, root.ordemClienteAsc)
    }
    onClientesExibidosChanged: if (detalhe) Qt.callLater(function() { root.garantirSelecaoCliente(false) })
    property int totalAbertos: backend.clientesListagem.filter(function(item) {
        return item.status === "Em aberto"
    }).length
    property int totalExcluidosPagos: backend.clientesListagem.filter(function(item) { return item.status === "Excluído" }).length
    property int totalSemContato: backend.clientesListagem.filter(function(item) {
        return item.status === "Em aberto" && item.telefoneInvalido
    }).length
    property int totalPagamentosParciais: backend.clientesListagem.filter(function(item) {
        return item.pagamentoParcial
    }).length
    readonly property bool dialogoAberto: novaListagem.visible || confirmarCobranca.visible || confirmarEnvioWhatsApp.visible || confirmarCobrancaManual.visible || confirmarTelefoneInvalido.visible || acompanhamentoListagem.visible || confirmarExcluirListagem.visible || confirmarImportacaoListagem.visible || adicionarCliente.visible || excluirCliente.visible || confirmarRestauracao.visible || confirmarRetiradaSpc.visible

    onListagemVisivelIdChanged: buscaCliente.clear()
    onDetalheChanged: {
        if (!detalhe) root.restaurarOrdemPadraoListagens()
        abaClientes = 0
        vinculoSelecionado = 0
        clienteSelecionadoNome = ""
        clienteSelecionadoStatus = ""
        clienteSelecionadoObservacao = ""
        clienteSelecionadoAgendado = ""
        clienteSelecionadoAgendamentoObservacao = ""
        clienteSelecionadoTelefoneInvalido = false
        Qt.callLater(root.focarConteudo)
    }
    onVisibleChanged: if (visible) {
        root.relogioAcompanhamento = Date.now()
        if (!detalhe) root.restaurarOrdemPadraoListagens()
        Qt.callLater(root.focarConteudo)
    }
    Component.onCompleted: if (visible) Qt.callLater(root.focarConteudo)

    ColumnLayout {
        anchors.fill: parent
        spacing: 12
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: childrenRect.height
            spacing: 8
            ModernButton { visible: root.detalhe; text: "‹  Voltar"; onClicked: backend.fecharListagem() }
            TextField {
                id: busca
                visible: !root.detalhe
                width: Math.min(340, root.width)
                placeholderText: "Buscar listagem..."
                color: backend.cores.text
                placeholderTextColor: backend.cores.muted
                selectByMouse: true
                leftPadding: 14
                background: Rectangle { radius: Math.round(10 * backend.escalaCantos); color: backend.cores.fieldPanel; border.width: busca.activeFocus ? 2 : 1; border.color: busca.activeFocus ? backend.cores.accent : backend.cores.border }
                onTextChanged: root.filtro = text.toLocaleLowerCase()
            }
            TextField {
                id: buscaCliente
                objectName: "buscaClienteListagem"
                visible: root.detalhe
                width: Math.min(300, root.width)
                placeholderText: "Pesquisar cliente...  (Enter para ir à lista)"
                color: backend.cores.text
                placeholderTextColor: backend.cores.muted
                selectByMouse: true
                leftPadding: 14
                background: Rectangle { radius: Math.round(10 * backend.escalaCantos); color: backend.cores.fieldPanel; border.width: buscaCliente.activeFocus ? 2 : 1; border.color: buscaCliente.activeFocus ? backend.cores.accent : backend.cores.border }
                onTextChanged: root.filtroCliente = text.toLocaleLowerCase()
                onAccepted: root.finalizarPesquisaCliente()
            }
            ColumnLayout {
                visible: root.detalhe
                spacing: 1
                Text { text: backend.listagemAberta.nome || ""; color: backend.cores.text; font.family: backend.fonteTexto; font.pixelSize: 16; font.weight: Font.Bold }
                Text { text: (backend.listagemAberta.referencia || "") + "  ·  " + backend.clientesListagem.length + " clientes"; color: backend.cores.muted; font.family: backend.fonteTexto; font.pixelSize: 11 }
            }
            Item { Layout.fillWidth: true }
            ModernButton {
                visible: !root.detalhe
                text: "Nova listagem"
                fillColor: backend.cores.accent
                borderColor: backend.cores.accent
                textColor: backend.cores.onAccent
                onClicked: novaListagem.open()
            }
            ModernButton {
                visible: !root.detalhe
                enabled: root.listagemSelecionada > 0
                text: "Excluir listagem"
                textColor: backend.cores.danger
                onClicked: confirmarExcluirListagem.open()
            }
            ModernButton {
                visible: root.detalhe
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "\uE8E5"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: "Importar planilha"
                onClicked: seletorListagem.open()
            }
            ModernButton {
                visible: root.detalhe
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "\uE8FA"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: "Adicionar cliente (Insert)"
                onClicked: { backend.buscarClientes(""); adicionarCliente.open() }
            }
            ModernButton {
                objectName: "abrirWhatsAppListagemButton"
                visible: root.detalhe
                enabled: root.vinculoSelecionado > 0 && root.clienteSelecionadoStatus === "Em aberto"
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "\uE724"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                textColor: backend.cores.accent
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: "Abrir cobrança no WhatsApp (Shift+Enter)"
                onClicked: root.prepararCobrancaWhatsApp()
            }
            ModernButton {
                objectName: "configurarMensagemWhatsAppButton"
                visible: root.detalhe
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "\uE713"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: "Abrir a aba Mensagens: modelos e regras por situação"
                onClicked: backend.selecionarPaginaPorChave("mensagens")
            }
            ModernButton {
                objectName: "registrarCobrancaManualButton"
                visible: root.detalhe
                enabled: root.vinculoSelecionado > 0 && root.clienteSelecionadoStatus === "Em aberto"
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "\uE73E"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                textColor: backend.cores.success
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: "Registrar cobrança por outro meio (Ctrl+Shift+C)"
                onClicked: confirmarCobrancaManual.open()
            }
            ModernButton {
                objectName: "telefoneInvalidoListagemButton"
                visible: root.detalhe
                enabled: root.vinculoSelecionado > 0 && root.clienteSelecionadoStatus === "Em aberto"
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: "☎"
                font.family: "Segoe UI Symbol"
                font.pixelSize: 19
                textColor: backend.cores.danger
                fillColor: root.clienteSelecionadoTelefoneInvalido
                    ? root.corComAlpha(backend.cores.danger, 0.18) : "transparent"
                borderColor: root.clienteSelecionadoTelefoneInvalido
                    ? backend.cores.danger : backend.cores.border
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: root.clienteSelecionadoTelefoneInvalido
                    ? "Retirar marcação Sem número (Ctrl+T)"
                    : "Marcar como Sem número (Ctrl+T)"
                onClicked: confirmarTelefoneInvalido.open()
            }
            ModernButton {
                objectName: "alternarExclusaoListagemButton"
                visible: root.detalhe
                enabled: root.vinculoSelecionado > 0
                width: 46
                leftPadding: 2
                rightPadding: 2
                text: root.clienteSelecionadoStatus === "Excluído" ? "\uE777" : "\uE74D"
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 18
                textColor: root.clienteSelecionadoStatus === "Excluído" ? backend.cores.success : backend.cores.danger
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: root.clienteSelecionadoStatus === "Excluído"
                    ? "Restaurar cliente para Em aberto (Delete)"
                    : "Excluir cliente somente desta listagem (Delete)"
                onClicked: root.acionarExclusaoSelecionado()
            }
            ComboBox {
                objectName: "filtroFlagsListagemCombo"
                visible: root.detalhe
                width: 150
                model: [{label:"Todas as flags",key:"todas"},{label:"Verde",key:"verde"},{label:"Amarela",key:"amarela"},{label:"Laranja",key:"laranja"},{label:"Vermelha",key:"vermelha"},{label:"Somente fixo",key:"somente_fixo"},{label:"Sem flag",key:"sem_flag"}]
                textRole: "label"
                onActivated: root.filtroFlag = model[currentIndex].key
                ToolTip.visible: hovered
                ToolTip.text: "Filtrar flags calculadas automaticamente"
            }
        }

        RowLayout {
            visible: root.detalhe
            Layout.fillWidth: true
            spacing: 6
            ModernButton {
                Layout.fillWidth: true
                text: "Em aberto  (" + root.totalAbertos + ")"
                fillColor: root.abaClientes === 0 ? backend.cores.selected : "transparent"
                borderColor: root.abaClientes === 0 ? backend.cores.accent : backend.cores.border
                onClicked: root.selecionarAbaClientes(0)
            }
            ModernButton {
                Layout.fillWidth: true
                text: "Excluídos / pagos  (" + root.totalExcluidosPagos + ")"
                fillColor: root.abaClientes === 1 ? backend.cores.selected : "transparent"
                borderColor: root.abaClientes === 1 ? backend.cores.accent : backend.cores.border
                onClicked: root.selecionarAbaClientes(1)
            }
            ModernButton {
                Layout.fillWidth: true
                text: "Sem contato  (" + root.totalSemContato + ")"
                fillColor: root.abaClientes === 2
                    ? root.corComAlpha(backend.cores.danger, 0.18) : "transparent"
                borderColor: root.abaClientes === 2
                    ? backend.cores.danger : backend.cores.border
                textColor: root.abaClientes === 2 ? backend.cores.danger : backend.cores.text
                onClicked: root.selecionarAbaClientes(2)
            }
            ModernButton {
                Layout.fillWidth: true
                text: "Pagamento parcial  (" + root.totalPagamentosParciais + ")"
                fillColor: root.abaClientes === 3
                    ? root.corComAlpha("#c68a2f", 0.18) : "transparent"
                borderColor: root.abaClientes === 3 ? "#c68a2f" : backend.cores.border
                textColor: root.abaClientes === 3 ? "#c68a2f" : backend.cores.text
                onClicked: root.selecionarAbaClientes(3)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Math.round(15 * backend.escalaCantos)
            color: backend.cores.surface
            border.width: 1
            border.color: backend.cores.border

            ListView {
                id: lista
                objectName: "listagensView"
                anchors.fill: parent
                anchors.margins: 10
                visible: !root.detalhe
                clip: true
                spacing: 5
                focus: visible
                keyNavigationEnabled: true
                model: root.linhasListagens
                onModelChanged: Qt.callLater(function() { root.selecionarListagemPorIndice(lista.currentIndex) })
                onCurrentIndexChanged: root.selecionarListagemPorIndice(currentIndex)
                onVisibleChanged: if (visible) Qt.callLater(root.focarConteudo)
                Keys.onReturnPressed: root.ativarLinhaListagens(currentIndex)
                Keys.onEnterPressed: root.ativarLinhaListagens(currentIndex)
                Keys.onSpacePressed: if (currentItem && currentItem.ehGrupo) root.ativarLinhaListagens(currentIndex)
                header: Row {
                    height: 36
                    x: root.margemTabela; width: lista.width-root.margemTabela*2; spacing: root.espacamentoColuna
                    TableHeaderCell { label: "LISTAGEM"; settingsKey: "listagens_nome"; columnWidth: root.colunaListagem(root.larguraNomeListagem); sorted: root.ordemListagem==="nome"; ascending: root.ordemListagemAsc; onResized: value => root.larguraNomeListagem=value; onSortRequested: root.trocarOrdemListagem("nome") }
                    TableHeaderCell { label: "REFERÊNCIA"; settingsKey: "listagens_referencia"; columnWidth: root.colunaListagem(root.larguraReferencia); sorted: root.ordemListagem==="dataIso"; ascending: root.ordemListagemAsc; onResized: value => root.larguraReferencia=value; onSortRequested: root.trocarOrdemListagem("dataIso") }
                    TableHeaderCell { label: "ABERTOS"; settingsKey: "listagens_numero"; columnWidth: root.colunaListagem(root.larguraNumero); sorted: root.ordemListagem==="abertos"; ascending: root.ordemListagemAsc; onResized: value => root.larguraNumero=value; onSortRequested: root.trocarOrdemListagem("abertos") }
                    TableHeaderCell { label: "COBRADOS"; settingsKey: "listagens_numero"; columnWidth: root.colunaListagem(root.larguraNumero); sorted: root.ordemListagem==="cobrados"; ascending: root.ordemListagemAsc; onResized: value => root.larguraNumero=value; onSortRequested: root.trocarOrdemListagem("cobrados") }
                    TableHeaderCell { label: "PAGAMENTOS"; settingsKey: "listagens_pagamentos"; columnWidth: root.colunaListagem(root.larguraPagamentos); sortable: false; onResized: value => root.larguraPagamentos=value }
                    TableHeaderCell { label: "TOTAL"; settingsKey: "listagens_numero"; columnWidth: root.colunaListagem(root.larguraNumero); sorted: root.ordemListagem==="total"; ascending: root.ordemListagemAsc; onResized: value => root.larguraNumero=value; onSortRequested: root.trocarOrdemListagem("total") }
                }
                delegate: Rectangle {
                    id: linha
                    required property var modelData
                    required property int index
                    readonly property bool ehGrupo: modelData.grupo === true
                    property int listagemId: modelData.id
                    readonly property string textoSelecionado: lista.currentIndex === index ? backend.cores.onRowSelected : ""
                    width: lista.width
                    height: ehGrupo ? 38 : 54
                    radius: Math.round(10 * backend.escalaCantos)
                    color: lista.currentIndex === index ? backend.cores.rowSelected : mouse.containsMouse ? backend.cores.surface2
                        : index % 2 && !ehGrupo ? backend.cores.rowAlternate : "transparent"
                    border.width: lista.currentIndex === index ? 1 : 0
                    border.color: linha.textoSelecionado || backend.cores.accent
                    Row {
                        visible: !linha.ehGrupo
                        anchors.fill: parent; anchors.leftMargin: root.margemTabela; anchors.rightMargin: root.margemTabela; spacing: root.espacamentoColuna
                        Text { width: root.colunaListagem(root.larguraNomeListagem); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: linha.textoSelecionado || backend.cores.text; font.family: backend.fonteTexto; font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight }
                        Text { width: root.colunaListagem(root.larguraReferencia); anchors.verticalCenter: parent.verticalCenter; text: modelData.referencia; color: linha.textoSelecionado || backend.cores.muted; font.pixelSize: 12 }
                        Text { width: root.colunaListagem(root.larguraNumero); anchors.verticalCenter: parent.verticalCenter; text: modelData.abertos; color: linha.textoSelecionado || backend.cores.accent; font.pixelSize: 12; font.weight: Font.Bold }
                        Text { width: root.colunaListagem(root.larguraNumero); anchors.verticalCenter: parent.verticalCenter; text: modelData.cobrados; color: linha.textoSelecionado || backend.cores.text; font.pixelSize: 12 }
                        Text { width: root.colunaListagem(root.larguraPagamentos); anchors.verticalCenter: parent.verticalCenter; text: "Detectados: " + modelData.detectados + "  ·  Totais: " + modelData.pagamentosTotais; color: linha.textoSelecionado || (modelData.detectados > 0 ? backend.cores.accent : backend.cores.text); font.pixelSize: 12; font.weight: modelData.detectados > 0 ? Font.DemiBold : Font.Normal; elide: Text.ElideRight }
                        Text { width: root.colunaListagem(root.larguraNumero); anchors.verticalCenter: parent.verticalCenter; text: modelData.total; color: linha.textoSelecionado || backend.cores.text; font.pixelSize: 12 }
                    }
                    Text {
                        visible: linha.ehGrupo
                        anchors.fill: parent
                        anchors.leftMargin: root.margemTabela
                        anchors.rightMargin: root.margemTabela
                        verticalAlignment: Text.AlignVCenter
                        text: linha.ehGrupo ? (modelData.recente ? "" : modelData.expandido ? "-  " : "+  ") + modelData.titulo : ""
                        color: linha.textoSelecionado || backend.cores.muted
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    ToolTip.visible: linha.ehGrupo && mouse.containsMouse
                    ToolTip.delay: 450
                    ToolTip.text: modelData.recente ? "Mês atual e cinco anteriores; referências futuras também permanecem visíveis."
                        : root.filtro ? "Os resultados da busca incluem as listagens anteriores."
                        : "Clique ou pressione Enter para expandir ou recolher as listagens deste ano."
                    MouseArea {
                        id: mouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            lista.currentIndex = index
                            lista.forceActiveFocus()
                            root.selecionarListagemPorIndice(index)
                            if (linha.ehGrupo) root.ativarLinhaListagens(index)
                        }
                        onDoubleClicked: if (!linha.ehGrupo) backend.abrirListagem(modelData.id)
                    }
                }
                ScrollBar.vertical: ScrollBar { }
            }

            ListView {
                id: clientes
                objectName: "clientesListagemView"
                anchors.fill: parent
                anchors.margins: 10
                visible: root.detalhe
                clip: true
                spacing: 4
                focus: visible
                model: root.clientesExibidos
                onCountChanged: if (visible && count > 0 && currentIndex < 0) currentIndex = 0
                onCurrentIndexChanged: root.selecionarClientePorIndice(currentIndex)
                onVisibleChanged: if (visible) Qt.callLater(root.focarConteudo)
                Keys.onReturnPressed: if (currentItem) root.abrirAcompanhamentoAtual()
                Keys.onEnterPressed: if (currentItem) root.abrirAcompanhamentoAtual()
                Keys.onSpacePressed: if (currentItem) backend.abrirCentralAcoes(root.vinculoSelecionado)
                Keys.onDeletePressed: function(event) {
                    root.acionarExclusaoSelecionado()
                    event.accepted = true
                }
                header: Row {
                    height: 36
                    x: root.margemTabela; width: clientes.width-root.margemTabela*2; spacing: root.espacamentoColuna
                    TableHeaderCell { label: "INDICADORES"; settingsKey: "listagens_clientes_indicadores"; columnWidth: root.colunaCliente(root.larguraIndicadores); sortable: false; onResized: value => root.larguraIndicadores=value }
                    TableHeaderCell { label: "CLIENTE"; settingsKey: "listagens_clientes_nome"; columnWidth: root.colunaCliente(root.larguraNome); sorted: root.ordemCliente==="nome"; ascending: root.ordemClienteAsc; onResized: value => root.larguraNome=value; onSortRequested: root.trocarOrdemCliente("nome") }
                    TableHeaderCell { label: "CIDADE"; settingsKey: "listagens_clientes_cidade"; columnWidth: root.colunaCliente(root.larguraCidade); sorted: root.ordemCliente==="cidade"; ascending: root.ordemClienteAsc; onResized: value => root.larguraCidade=value; onSortRequested: root.trocarOrdemCliente("cidade") }
                    TableHeaderCell { visible: !root.mostrarExclusao; label: "ACOMPANHAMENTO"; settingsKey: "listagens_clientes_acompanhamento"; columnWidth: root.colunaCliente(root.larguraAcompanhamento); sortable: false; onResized: value => root.larguraAcompanhamento=value }
                    TableHeaderCell { label: "CÓDIGO"; settingsKey: "listagens_clientes_codigo"; columnWidth: root.colunaCliente(root.larguraCodigo); sorted: root.ordemCliente==="codigo"; ascending: root.ordemClienteAsc; onResized: value => root.larguraCodigo=value; onSortRequested: root.trocarOrdemCliente("codigo") }
                    TableHeaderCell { visible: root.mostrarExclusao; label: "DATA DA EXCLUSÃO"; settingsKey: "listagens_clientes_data_exclusao"; columnWidth: root.colunaCliente(root.larguraDataExclusao); sorted: root.ordemCliente==="dataExclusaoIso"; ascending: root.ordemClienteAsc; onResized: value => root.larguraDataExclusao=value; onSortRequested: root.trocarOrdemCliente("dataExclusaoIso") }
                    TableHeaderCell { visible: root.mostrarExclusao; label: "ORIGEM"; settingsKey: "listagens_clientes_origem_exclusao"; columnWidth: root.colunaCliente(root.larguraOrigemExclusao); sorted: root.ordemCliente==="origemExclusao"; ascending: root.ordemClienteAsc; onResized: value => root.larguraOrigemExclusao=value; onSortRequested: root.trocarOrdemCliente("origemExclusao") }
                }
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    id: linhaCliente
                    readonly property string textoSelecionado: clientes.currentIndex === index && !modelData.telefoneInvalido
                        ? backend.cores.onRowSelected : ""
                    property int vinculoId: modelData.vinculoId
                    width: clientes.width; height: backend.alturaLinha; radius: Math.round(9 * backend.escalaCantos)
                    color: modelData.telefoneInvalido
                        ? root.corComAlpha(backend.cores.danger, clientes.currentIndex === index ? 0.28 : 0.18)
                        : clientes.currentIndex === index ? backend.cores.rowSelected
                        : modelData.status === "Em aberto" && modelData.totalCobrancas > 0 ? root.corComAlpha(backend.cores.success, 0.16)
                        : mouseCliente.containsMouse ? backend.cores.surface2
                        : index % 2 ? backend.cores.rowAlternate : "transparent"
                    border.width: modelData.telefoneInvalido ? 2 : clientes.currentIndex === index ? 1 : 0
                    border.color: modelData.telefoneInvalido ? backend.cores.danger : backend.cores.accent
                    Behavior on color { ColorAnimation { duration: 110 } }
                    Row {
                        z: 1
                        anchors.fill: parent; anchors.leftMargin: root.margemTabela; anchors.rightMargin: root.margemTabela; spacing: root.espacamentoColuna
                        Item {
                            width: root.colunaCliente(root.larguraIndicadores)
                            height: parent.height
                            StatusIndicators {
                                objectName: "statusIndicatorsListagem"
                                anchors.centerIn: parent
                                cliente: modelData
                                agora: root.relogioAcompanhamento
                            }
                        }
                        Text { width: root.colunaCliente(root.larguraNome); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: linhaCliente.textoSelecionado || backend.cores.text; font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight }
                        Text { width: root.colunaCliente(root.larguraCidade); anchors.verticalCenter: parent.verticalCenter; text: modelData.cidade; color: linhaCliente.textoSelecionado || backend.cores.muted; font.pixelSize: 12; elide: Text.ElideRight }
                        Text {
                            objectName: "acompanhamentoClienteListagem"
                            visible: !root.mostrarExclusao
                            width: root.colunaCliente(root.larguraAcompanhamento)
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.situacaoAcompanhamento(modelData)
                            color: linhaCliente.textoSelecionado || root.corSituacaoAcompanhamento(modelData, text)
                            font.pixelSize: 12
                            font.weight: root.exibirAgendamento(modelData) ? Font.Bold : Font.Normal
                            elide: Text.ElideRight
                            HoverHandler { id: hoverAcompanhamento }
                            ToolTip.visible: hoverAcompanhamento.hovered
                            ToolTip.text: "Enter ou duplo clique nesta coluna para abrir o calendário de agendamento"
                        }
                        Text { width: root.colunaCliente(root.larguraCodigo); anchors.verticalCenter: parent.verticalCenter; text: modelData.codigo; color: linhaCliente.textoSelecionado || backend.cores.text; font.pixelSize: 12 }
                        Text {
                            objectName: "dataExclusaoClienteListagem"
                            visible: root.mostrarExclusao
                            width: root.colunaCliente(root.larguraDataExclusao)
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.dataExclusao
                            color: linhaCliente.textoSelecionado || backend.cores.text
                            font.pixelSize: 12
                            elide: Text.ElideRight
                            HoverHandler { id: hoverDataExclusao }
                            ToolTip.visible: hoverDataExclusao.hovered
                            ToolTip.text: modelData.dataExclusaoIso ? "Exclusão realizada em " + modelData.dataExclusaoCompleta : "Data da exclusão não registrada"
                        }
                        Text {
                            objectName: "origemExclusaoClienteListagem"
                            visible: root.mostrarExclusao
                            width: root.colunaCliente(root.larguraOrigemExclusao)
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.origemExclusao
                            color: linhaCliente.textoSelecionado || (modelData.origemExclusaoCodigo === "controle_pagamento" ? backend.cores.success
                                : modelData.origemExclusaoCodigo === "manual" ? backend.cores.accent : backend.cores.muted)
                            font.pixelSize: 12
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                            HoverHandler { id: hoverOrigemExclusao }
                            ToolTip.visible: hoverOrigemExclusao.hovered
                            ToolTip.text: (modelData.origemExclusaoCodigo ? modelData.origemExclusao : "Registro antigo sem informação suficiente para identificar a origem")
                                + (modelData.motivoExclusao ? "\nMotivo: " + modelData.motivoExclusao : "")
                        }
                    }
                    MouseArea {
                        id: mouseCliente
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: {
                            clientes.currentIndex = index
                        }
                        onDoubleClicked: function(mouse) {
                            if (root.xNaColunaAcompanhamento(mouse.x)) root.abrirAcompanhamentoAtual()
                            else backend.abrirCentralAcoes(modelData.vinculoId)
                        }
                    }
                }
                ScrollBar.vertical: ScrollBar { }
            }
        }
    }

    DialogEnterHandler {
        objectName: "listagensDialogEnterHandler"
        dialogs: [novaListagem, confirmarCobranca, confirmarEnvioWhatsApp, confirmarCobrancaManual, confirmarTelefoneInvalido, acompanhamentoListagem, confirmarExcluirListagem, confirmarImportacaoListagem, adicionarCliente, excluirCliente, confirmarRestauracao, confirmarRetiradaSpc]
        actions: [null, null, null, null, null, function() { root.salvarAcompanhamentoAtual() }]
    }

    Shortcut {
        sequence: "Ctrl+F"
        enabled: root.visible && !backend.centralAberta && !root.dialogoAberto
        onActivated: {
            var campo = root.detalhe ? buscaCliente : busca
            campo.forceActiveFocus()
            campo.selectAll()
        }
    }
    Shortcut { sequence: "Escape"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe; onActivated: backend.fecharListagem() }
    Shortcut { sequence: "Insert"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe; onActivated: { backend.buscarClientes(""); adicionarCliente.open() } }
    Shortcut { sequence: "Delete"; context: Qt.ApplicationShortcut; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe && root.vinculoSelecionado > 0; onActivated: root.acionarExclusaoSelecionado() }
    Shortcut { sequence: "Shift+Return"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe && root.clienteSelecionadoStatus === "Em aberto"; onActivated: root.prepararCobrancaWhatsApp() }
    Shortcut { sequence: "Shift+Enter"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe && root.clienteSelecionadoStatus === "Em aberto"; onActivated: root.prepararCobrancaWhatsApp() }
    Shortcut { objectName: "registrarCobrancaManualShortcut"; sequence: "Ctrl+Shift+C"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe && root.clienteSelecionadoStatus === "Em aberto"; onActivated: confirmarCobrancaManual.open() }
    Shortcut { objectName: "telefoneInvalidoListagemShortcut"; sequence: "Ctrl+T"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe && root.clienteSelecionadoStatus === "Em aberto"; onActivated: confirmarTelefoneInvalido.open() }
    Shortcut { sequence: "Alt+Left"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe; onActivated: root.selecionarAbaClientes((root.abaClientes + 3) % 4) }
    Shortcut { sequence: "Alt+Right"; enabled: root.visible && !backend.centralAberta && !root.dialogoAberto && root.detalhe; onActivated: root.selecionarAbaClientes((root.abaClientes + 1) % 4) }

    Timer {
        interval: 60000
        repeat: true
        running: root.visible
        onTriggered: root.relogioAcompanhamento = Date.now()
    }
    FileDialog {
        id: seletorListagem
        title: "Selecionar planilha de inadimplentes"
        nameFilters: ["Planilhas Excel (*.xlsx)"]
        onAccepted: backend.prepararImportacaoListagem(selectedFile.toString())
    }

    ResponsiveDialog {
        id: novaListagem
        preferredWidth: 430
        title: "Nova listagem"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { text: "Data de referência"; color: backend.cores.muted; font.pixelSize: 11 }
            TextField {
                id: dataNovaListagem
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: backend.cores.border }
            }
            Text { id: erroDataListagem; visible: text.length > 0; color: backend.cores.danger; font.pixelSize: 11 }
        }
        onAccepted: {
            var partes = dataNovaListagem.text.trim().split("/")
            if (partes.length !== 3 || partes[0].length !== 2 || partes[1].length !== 2 || partes[2].length !== 4) {
                erroDataListagem.text = "Informe a data no formato dd/mm/aaaa."
                novaListagem.open()
                return
            }
            erroDataListagem.text = ""
            backend.criarListagem(partes[2] + "-" + partes[1] + "-" + partes[0])
            dataNovaListagem.clear()
        }
    }

    ResponsiveDialog {
        id: confirmarCobranca
        objectName: "confirmarCobrancaListagem"
        preferredWidth: 680
        preferredHeight: 610
        title: "Prévia da cobrança no WhatsApp"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 9
            Text {
                Layout.fillWidth: true
                text: root.nomeWhatsAppPreparado
                color: backend.cores.text
                font.pixelSize: 16
                font.weight: Font.Bold
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: "Situação: " + root.situacaoWhatsAppPreparada
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            ComboBox {
                id: modeloEnvioWhatsApp
                objectName: "modeloWhatsAppEnvioCombo"
                Layout.fillWidth: true
                model: backend.modelosWhatsApp
                textRole: "nome"
                Accessible.name: "Modelo da mensagem para envio"
                ToolTip.visible: hovered
                ToolTip.text: "Selecionar um modelo substitui a prévia e guarda a escolha para a próxima abertura"
                onActivated: {
                    var modelo = backend.modelosWhatsApp[modeloEnvioWhatsApp.currentIndex]
                    if (!modelo) return
                    var dados = backend.prepararWhatsAppListagem(root.vinculoWhatsAppPreparado, modelo.id)
                    if (!dados.ok) {
                        currentIndex = backend.modelosWhatsApp.findIndex(function(m) { return m.id === root.modeloWhatsAppPreparado })
                        return
                    }
                    root.modeloWhatsAppPreparado = dados.modeloId
                    root.situacaoWhatsAppPreparada = dados.situacao
                    mensagemWhatsApp.text = dados.mensagem
                    mensagemWhatsApp.cursorPosition = 0
                }
            }
            Text {
                Layout.fillWidth: true
                text: "Número para envio"
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
            ComboBox {
                id: telefoneWhatsApp
                objectName: "telefoneWhatsAppListagemCombo"
                Layout.fillWidth: true
                model: root.telefonesWhatsAppDisponiveis
                onCurrentTextChanged: if (currentText) root.telefoneWhatsAppPreparado = currentText
                ToolTip.visible: hovered && count > 1
                ToolTip.delay: 450
                ToolTip.text: "Escolha qual telefone cadastrado será usado no WhatsApp"
            }
            WhatsAppPlatformSelector { Layout.fillWidth: true }
            Text { text: "Prévia editável — confira todas as listagens antes de abrir"; color: backend.cores.muted; font.pixelSize: 11 }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 40
                TextArea {
                    id: mensagemWhatsApp
                    objectName: "mensagemWhatsAppListagem"
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    color: backend.cores.text
                    placeholderText: "Escreva a mensagem que será preparada no WhatsApp."
                    background: Rectangle {
                        radius: Math.round(9 * backend.escalaCantos)
                        color: backend.cores.surface2
                        border.width: 1
                        border.color: mensagemWhatsApp.activeFocus ? backend.cores.accent : backend.cores.border
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: mensagemWhatsApp.length + "/" + backend.limiteMensagemWhatsApp + "  ·  Abrir a conversa ainda não registra a cobrança."
                color: backend.cores.muted
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
        }
        onOpened: {
            standardButton(Dialog.Ok).text = "Abrir WhatsApp"
            standardButton(Dialog.Cancel).text = "Cancelar"
            modeloEnvioWhatsApp.currentIndex = backend.modelosWhatsApp.findIndex(function(m) { return m.id === root.modeloWhatsAppPreparado })
            telefoneWhatsApp.currentIndex = Math.max(0,
                root.telefonesWhatsAppDisponiveis.indexOf(root.telefoneWhatsAppPreparado))
            root.telefoneWhatsAppPreparado = telefoneWhatsApp.currentText || ""
            mensagemWhatsApp.forceActiveFocus()
            mensagemWhatsApp.cursorPosition = 0
        }
        onAccepted: root.abrirWhatsAppSelecionado()
    }

    ResponsiveDialog {
        id: confirmarEnvioWhatsApp
        objectName: "confirmarEnvioWhatsAppListagem"
        preferredWidth: 500
        title: "Confirmar envio"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "A mensagem foi realmente enviada no WhatsApp para "
                + root.nomeWhatsAppPreparado + " (" + root.telefoneWhatsAppPreparado + ")"
                + "?\n\nSomente confirme após pressionar Enviar no WhatsApp. O histórico guardará o texto preparado aqui; alterações feitas no WhatsApp não são capturadas."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: root.executarPreservandoPosicao(function() {
            if (!backend.confirmarEnvioWhatsAppListagem(root.vinculoWhatsAppPreparado))
                Qt.callLater(function() { confirmarEnvioWhatsApp.open() })
        })
        onRejected: backend.cancelarEnvioWhatsAppListagem()
        onClosed: Qt.callLater(function() {
            if (root.visible && root.detalhe && !root.dialogoAberto)
                clientes.forceActiveFocus()
        })
    }

    ResponsiveDialog {
        id: confirmarCobrancaManual
        objectName: "confirmarCobrancaManualListagem"
        preferredWidth: 520
        title: "Registrar cobrança por outro meio"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Registrar uma cobrança para "
                + root.clienteSelecionadoNome
                + "?\n\nUse esta opção quando o contato tiver sido realizado por ligação, e-mail ou outro meio. A cobrança será incluída no histórico com a data e a hora atuais."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: root.registrarCobrancaSelecionada()
        onClosed: Qt.callLater(function() {
            if (root.visible && root.detalhe && !root.dialogoAberto)
                clientes.forceActiveFocus()
        })
    }

    ResponsiveDialog {
        id: confirmarTelefoneInvalido
        objectName: "confirmarTelefoneInvalidoListagem"
        preferredWidth: 490
        title: root.clienteSelecionadoTelefoneInvalido
            ? "Retirar marcação Sem número"
            : "Marcar como Sem número"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: root.clienteSelecionadoTelefoneInvalido
                ? "Retirar a marcação Sem número de " + root.clienteSelecionadoNome + "?"
                : "Marcar " + root.clienteSelecionadoNome + " como Sem número?\nO cliente continuará na listagem, em vermelho, e a ação será registrada como cobrança."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: root.alternarTelefoneInvalidoSelecionado()
    }

    ResponsiveDialog {
        id: acompanhamentoListagem
        objectName: "acompanhamentoListagem"
        preferredWidth: 560
        title: "Agendar pagamento"
        standardButtons: Dialog.NoButton
        contentItem: ColumnLayout {
            spacing: 9
            Text { text: root.clienteSelecionadoNome; color: backend.cores.text; font.pixelSize: 16; font.weight: Font.Bold }
            Text {
                text: "Data do agendamento"
                color: backend.cores.muted
            }
            TextField {
                id: dataAcompanhamentoListagem
                objectName: "dataAcompanhamentoListagemField"
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                inputMask: "00/00/0000;_"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: dataAcompanhamentoListagem.activeFocus ? backend.cores.accent : backend.cores.border }
                onEditingFinished: root.sincronizarCalendarioComCampo()
            }
            Rectangle {
                objectName: "calendarioAcompanhamentoListagem"
                Layout.fillWidth: true
                Layout.preferredHeight: 250
                radius: Math.round(10 * backend.escalaCantos)
                color: backend.cores.surface2
                border.width: 1
                border.color: backend.cores.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 4

                    RowLayout {
                        Layout.fillWidth: true
                        ModernButton {
                            Layout.preferredWidth: 42
                            Layout.minimumWidth: 42
                            text: "‹"
                            onClicked: root.moverMesCalendario(-1)
                        }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: root.nomeMes(calendarioMes.month) + " " + calendarioMes.year
                            color: backend.cores.text
                            font.weight: Font.DemiBold
                        }
                        ModernButton {
                            Layout.preferredWidth: 42
                            Layout.minimumWidth: 42
                            text: "›"
                            onClicked: root.moverMesCalendario(1)
                        }
                    }
                    DayOfWeekRow {
                        Layout.fillWidth: true
                        locale: Qt.locale("pt_BR")
                        delegate: Text {
                            required property string shortName
                            text: shortName
                            color: backend.cores.muted
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                        }
                    }
                    MonthGrid {
                        id: calendarioMes
                        objectName: "mesAcompanhamentoListagem"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        locale: Qt.locale("pt_BR")
                        month: new Date().getMonth()
                        year: new Date().getFullYear()
                        delegate: Rectangle {
                            required property var model
                            readonly property string dataIso: root.dataIso(model.year, model.month, model.day)
                            color: dataIso === root.dataCalendarioSelecionada
                                ? backend.cores.accent
                                : model.today ? backend.cores.selected : "transparent"
                            radius: 7
                            opacity: model.month === calendarioMes.month ? 1 : 0.42
                            Text {
                                anchors.centerIn: parent
                                text: model.day
                                color: parent.dataIso === root.dataCalendarioSelecionada
                                    ? (backend.cores.onAccent)
                                    : backend.cores.text
                                font.weight: parent.dataIso === root.dataCalendarioSelecionada ? Font.Bold : Font.Normal
                            }
                        }
                        onClicked: function(data) {
                            root.selecionarDataCalendario(data.getFullYear(), data.getMonth(), data.getDate())
                        }
                    }
                }
            }
            Text {
                id: erroDataAcompanhamentoListagem
                objectName: "erroDataAcompanhamentoListagemText"
                Layout.fillWidth: true
                visible: text.length > 0
                color: backend.cores.danger
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            TextField {
                id: valorPrometidoListagem
                objectName: "valorAcompanhamentoListagemField"
                Layout.fillWidth: true
                placeholderText: "Valor prometido (opcional)"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: valorPrometidoListagem.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            TextField {
                id: observacaoAcompanhamentoListagem
                objectName: "observacaoAcompanhamentoListagemField"
                Layout.fillWidth: true
                placeholderText: "Observação do contato (opcional)"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: observacaoAcompanhamentoListagem.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: acompanhamentoListagem.width < 520 ? 2 : 3
                columnSpacing: 6
                rowSpacing: 6
                ModernButton {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: root.clienteSelecionadoAgendado.length > 0
                    text: "Limpar acompanhamento atual"
                    textColor: backend.cores.danger
                    onClicked: root.executarPreservandoPosicao(function() {
                        if (backend.limparAcompanhamentoListagem(root.vinculoSelecionado))
                            acompanhamentoListagem.close()
                    })
                }
                ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Cancelar"; onClicked: acompanhamentoListagem.close() }
                ModernButton {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    objectName: "salvarAcompanhamentoListagemButton"
                    text: "Salvar agendamento"
                    fillColor: backend.cores.accent
                    borderColor: backend.cores.accent
                    textColor: backend.cores.onAccent
                    onClicked: root.salvarAcompanhamentoAtual()
                }
            }
        }
        onOpened: {
            dataAcompanhamentoListagem.text = root.dataBr(root.clienteSelecionadoAgendado)
            root.sincronizarCalendarioComCampo()
            observacaoAcompanhamentoListagem.text = root.clienteSelecionadoAgendamentoObservacao
            valorPrometidoListagem.clear()
            erroDataAcompanhamentoListagem.text = ""
            dataAcompanhamentoListagem.forceActiveFocus()
        }
    }

    ResponsiveDialog {
        id: confirmarExcluirListagem
        preferredWidth: 500
        title: "Arquivar listagem"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Arquivar a listagem de " + root.listagemSelecionadaNome + "?\nEla sairá da rotina diária, mas clientes, vínculos, cobranças, negociações e históricos serão mantidos."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: {
            if (backend.excluirListagem(root.listagemSelecionada)) {
                root.listagemSelecionada = 0
                root.listagemSelecionadaNome = ""
            }
        }
    }

    ResponsiveDialog {
        id: confirmarImportacaoListagem
        preferredWidth: 520
        title: "Prévia da importação"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: ColumnLayout {
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: "Arquivo: " + (backend.previewImportacaoListagem.arquivo || "") + "\nLinhas válidas: " + (backend.previewImportacaoListagem.validos || 0) + "\nSem código: " + (backend.previewImportacaoListagem.semCodigo || 0)
                color: backend.cores.text
                wrapMode: Text.WordWrap
            }
            Rectangle {
                Layout.fillWidth: true
                height: Math.min(150, amostraListagem.implicitHeight + 20)
                radius: Math.round(9 * backend.escalaCantos)
                color: backend.cores.surface2
                border.width: 1
                border.color: backend.cores.border
                Text { id: amostraListagem; anchors.fill: parent; anchors.margins: 10; text: backend.previewImportacaoListagem.amostra || ""; color: backend.cores.muted; wrapMode: Text.WordWrap; font.pixelSize: 11 }
            }
        }
        onAccepted: root.executarPreservandoPosicao(function() { backend.confirmarImportacaoListagem() })
    }

    ResponsiveDialog {
        id: adicionarCliente
        preferredWidth: 560
        preferredHeight: 520
        title: "Adicionar cliente cadastrado"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 8
            TextField {
                id: buscaClienteAdicionar
                Layout.fillWidth: true
                placeholderText: "Nome ou código do cliente"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: backend.cores.border }
                onTextChanged: atrasoBuscaAdicionar.restart()
            }
            Timer { id: atrasoBuscaAdicionar; interval: 180; onTriggered: backend.buscarClientes(buscaClienteAdicionar.text) }
            ListView {
                id: listaAdicionar
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 3
                model: backend.clientes
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: listaAdicionar.width
                    height: 44
                    radius: Math.round(8 * backend.escalaCantos)
                    color: root.clienteAdicionarId === modelData.id ? backend.cores.selected : mouseAdicionar.containsMouse ? backend.cores.surface2 : "transparent"
                    Text { anchors.fill: parent; anchors.margins: 10; verticalAlignment: Text.AlignVCenter; text: modelData.nome + "  ·  " + modelData.codigo; color: backend.cores.text; elide: Text.ElideRight }
                    MouseArea { id: mouseAdicionar; anchors.fill: parent; hoverEnabled: true; onClicked: root.clienteAdicionarId = modelData.id; onDoubleClicked: { root.clienteAdicionarId = modelData.id; adicionarCliente.accept() } }
                }
            }
        }
        onOpened: { root.clienteAdicionarId = 0; buscaClienteAdicionar.clear(); buscaClienteAdicionar.forceActiveFocus() }
        onAccepted: if (root.clienteAdicionarId > 0) root.executarPreservandoPosicao(function() {
            backend.adicionarClienteListagem(root.clienteAdicionarId)
        })
    }

    ResponsiveDialog {
        id: excluirCliente
        objectName: "excluirClienteListagemDialog"
        preferredWidth: 500
        title: "Excluir cliente da listagem"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 8
            Text { text: root.clienteSelecionadoNome; color: backend.cores.text; font.pixelSize: 15; font.weight: Font.Bold }
            Text { text: "Motivo"; color: backend.cores.muted; font.pixelSize: 11 }
            ComboBox { id: motivoExclusao; objectName: "motivoExclusaoListagem"; Layout.fillWidth: true; editable: true; model: backend.motivosExclusao }
            Text { text: "Observação"; color: backend.cores.muted; font.pixelSize: 11 }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 130
                TextArea { id: observacaoExclusao; color: backend.cores.text; wrapMode: TextEdit.Wrap; background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: backend.cores.border } }
            }
        }
        onOpened: observacaoExclusao.text = root.clienteSelecionadoObservacao
        onAccepted: {
            var vinculo = root.vinculoSelecionado
            var sugestaoSpc = backend.prepararRetiradaSpcAposBaixa(vinculo)
            root.executarPreservandoPosicao(function() {
                if (backend.excluirClienteListagem(
                        vinculo, motivoExclusao.editText || motivoExclusao.currentText,
                        observacaoExclusao.text) && sugestaoSpc.devePerguntar) {
                    root.retiradaSpcPendente = sugestaoSpc
                    Qt.callLater(function() { confirmarRetiradaSpc.open() })
                }
            })
        }
    }

    ResponsiveDialog {
        id: confirmarRestauracao
        preferredWidth: 440
        title: "Restaurar cliente"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Restaurar " + root.clienteSelecionadoNome + " em Em aberto?\nA etapa Carta enviada, SPC ou Negociação será mantida."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: root.executarPreservandoPosicao(function() {
            backend.restaurarClienteListagem(root.vinculoSelecionado)
        })
    }

    ResponsiveDialog {
        id: confirmarRetiradaSpc
        objectName: "confirmRemoveFromSpcAfterListDelete"
        preferredWidth: 550
        title: "Retirar também do SPC / Advocacia?"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: root.textoConfirmacaoRetiradaSpc()
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: root.executarPreservandoPosicao(function() {
            backend.retirarClienteSpc(
                root.retiradaSpcPendente.vinculoOrigem,
                "Vínculo atrasado excluído da listagem " + root.retiradaSpcPendente.listagemOrigem,
                false)
        })
    }

    Connections {
        target: backend
        function onListagemRecarregando() {
            if (root.detalhe) root.estadoVisualPendente = root.capturarEstadoVisual()
        }
        function onListagemAbertaAlterada() {
            if (root.estadoVisualPendente)
                Qt.callLater(root.restaurarEstadoVisualPendente)
            else
                Qt.callLater(function() { root.garantirSelecaoCliente(false) })
        }
        function onImportacaoListagemPreparadaAlterada() {
            if (Object.keys(backend.previewImportacaoListagem).length) confirmarImportacaoListagem.open()
        }
    }

    function ordenar(dados, chave, ascendente) {
        var copia = dados.slice()
        copia.sort(function(a,b) {
            var av=a[chave], bv=b[chave]
            if (typeof av === "string") { av=av.toLocaleLowerCase(); bv=String(bv||"").toLocaleLowerCase() }
            if (av < bv) return ascendente ? -1 : 1
            if (av > bv) return ascendente ? 1 : -1
            return 0
        })
        return copia
    }
    function restaurarOrdemPadraoListagens() {
        root.ordemListagem = "dataIso"
        root.ordemListagemAsc = false
    }
    function trocarOrdemListagem(chave) {
        if (ordemListagem === chave) ordemListagemAsc = !ordemListagemAsc
        else {
            ordemListagem = chave
            ordemListagemAsc = chave !== "dataIso"
        }
    }
    function trocarOrdemCliente(chave) { if (ordemCliente===chave) ordemClienteAsc=!ordemClienteAsc; else { ordemCliente=chave; ordemClienteAsc=true } }
    function colunaListagem(valor) {
        var minimo = root.width < 520 ? 34 : root.width < 760 ? 44 : 54
        return Math.max(minimo, Math.round(valor * root.escalaListagens))
    }
    function colunaCliente(valor) {
        var minimo = root.width < 520 ? 34 : root.width < 760 ? 44 : 54
        return Math.max(minimo, Math.round(valor * root.escalaClientes))
    }
    function corComAlpha(cor, alpha) {
        var base = Qt.color(cor)
        return Qt.rgba(base.r, base.g, base.b, alpha)
    }
    function selecionarClientePorIndice(indice) {
        if (indice < 0 || indice >= root.clientesExibidos.length) {
            root.limparSelecaoCliente()
            return
        }
        var item = root.clientesExibidos[indice]
        root.vinculoSelecionado = item.vinculoId
        root.clienteSelecionadoNome = item.nome
        root.clienteSelecionadoStatus = item.status
        root.clienteSelecionadoObservacao = item.observacao || ""
        root.clienteSelecionadoAgendado = item.agendadoIso || ""
        root.clienteSelecionadoAgendamentoObservacao = item.agendamentoObservacao || ""
        root.clienteSelecionadoTelefoneInvalido = Boolean(item.telefoneInvalido)
    }
    function limparSelecaoCliente() {
        root.vinculoSelecionado = 0
        root.clienteSelecionadoNome = ""
        root.clienteSelecionadoStatus = ""
        root.clienteSelecionadoObservacao = ""
        root.clienteSelecionadoAgendado = ""
        root.clienteSelecionadoAgendamentoObservacao = ""
        root.clienteSelecionadoTelefoneInvalido = false
    }
    function garantirSelecaoCliente(focarTabela) {
        if (!root.detalhe) return
        if (root.clientesExibidos.length === 0) {
            clientes.currentIndex = -1
            root.limparSelecaoCliente()
            return
        }
        var indice = clientes.currentIndex
        if (indice < 0 || indice >= root.clientesExibidos.length) indice = 0
        clientes.currentIndex = indice
        root.selecionarClientePorIndice(indice)
        if (focarTabela && root.visible) clientes.forceActiveFocus()
    }
    function finalizarPesquisaCliente() {
        root.garantirSelecaoCliente(true)
    }
    function acionarExclusaoSelecionado() {
        if (!root.detalhe || root.dialogoAberto || backend.centralAberta) return
        root.garantirSelecaoCliente(false)
        if (root.vinculoSelecionado <= 0) return
        if (root.clienteSelecionadoStatus === "Excluído") confirmarRestauracao.open()
        else excluirCliente.open()
    }
    function textoConfirmacaoRetiradaSpc() {
        var dados = root.retiradaSpcPendente || {}
        var quantidade = Number(dados.quantidadeSpc || 0)
        return (dados.nome || "Este cliente") + " está no SPC / Advocacia e teve um vínculo de listagem atrasada excluído.\n\n"
            + "Deseja retirá-lo também da aba SPC / Advocacia?"
            + (quantidade > 1 ? "\nTodos os " + quantidade + " registros de SPC serão retirados." : "")
    }
    function registrarCobrancaSelecionada() {
        if (!root.detalhe || root.vinculoSelecionado <= 0) return
        root.executarPreservandoPosicao(function() {
            backend.registrarCobrancaListagem(root.vinculoSelecionado)
        })
    }
    function prepararCobrancaWhatsApp() {
        if (!root.detalhe || root.vinculoSelecionado <= 0 || root.clienteSelecionadoStatus !== "Em aberto")
            return
        var preparacao = backend.prepararUltimaMensagemWhatsAppListagem(root.vinculoSelecionado)
        if (!preparacao || !preparacao.ok) return
        root.vinculoWhatsAppPreparado = root.vinculoSelecionado
        root.nomeWhatsAppPreparado = preparacao.nome
        root.modeloWhatsAppPreparado = preparacao.modeloId
        root.situacaoWhatsAppPreparada = preparacao.situacao
        root.telefonesWhatsAppDisponiveis = preparacao.telefones || []
        root.telefoneWhatsAppPreparado = preparacao.telefone || preparacao.numero || ""
        mensagemWhatsApp.text = preparacao.mensagem || ""
        confirmarCobranca.open()
    }
    function abrirWhatsAppSelecionado() {
        if (root.vinculoWhatsAppPreparado <= 0) return
        var texto = mensagemWhatsApp.text
        if (backend.abrirWhatsAppListagem(
                root.vinculoWhatsAppPreparado, texto, root.telefoneWhatsAppPreparado, root.modeloWhatsAppPreparado)) {
            Qt.callLater(function() { confirmarEnvioWhatsApp.open() })
            return
        }
        Qt.callLater(function() {
            confirmarCobranca.open()
            mensagemWhatsApp.forceActiveFocus()
        })
    }
    function alternarTelefoneInvalidoSelecionado() {
        if (!root.detalhe || root.vinculoSelecionado <= 0 || root.clienteSelecionadoStatus !== "Em aberto")
            return
        var marcarComoInvalido = !root.clienteSelecionadoTelefoneInvalido
        root.executarPreservandoPosicao(function() {
            backend.definirTelefoneInvalidoListagem(root.vinculoSelecionado, marcarComoInvalido)
        })
    }
    function capturarEstadoVisual() {
        if (root.detalhe) {
            return {
                detalhe: true,
                id: root.vinculoSelecionado,
                indice: clientes.currentIndex,
                posicao: clientes.contentY
            }
        }
        return {
            detalhe: false,
            id: root.listagemSelecionada,
            indice: lista.currentIndex,
            posicao: lista.contentY
        }
    }
    function executarPreservandoPosicao(acao) {
        root.estadoVisualPendente = root.capturarEstadoVisual()
        acao()
        Qt.callLater(root.restaurarEstadoVisualPendente)
    }
    function preservarPosicaoAoAtualizar(acao) {
        root.executarPreservandoPosicao(acao)
    }
    function restaurarEstadoVisualPendente() {
        var estado = root.estadoVisualPendente
        if (!estado) return
        root.estadoVisualPendente = null

        if (estado.detalhe && root.detalhe) {
            var indiceCliente = -1
            for (var i = 0; i < root.clientesExibidos.length; ++i) {
                if (root.clientesExibidos[i].vinculoId === estado.id) {
                    indiceCliente = i
                    break
                }
            }
            if (indiceCliente < 0 && root.clientesExibidos.length > 0)
                indiceCliente = Math.min(Math.max(estado.indice, 0), root.clientesExibidos.length - 1)
            clientes.currentIndex = indiceCliente
            root.selecionarClientePorIndice(indiceCliente)
            Qt.callLater(function() {
                clientes.contentY = estado.posicao
                if (root.visible && root.detalhe && !backend.centralAberta)
                    clientes.forceActiveFocus()
            })
            return
        }

        if (!estado.detalhe && !root.detalhe) {
            var indiceListagem = -1
            for (var j = 0; j < root.linhasListagens.length; ++j) {
                if (root.linhasListagens[j].id === estado.id) {
                    indiceListagem = j
                    break
                }
            }
            if (indiceListagem < 0 && root.linhasListagens.length > 0)
                indiceListagem = Math.min(Math.max(estado.indice, 0), root.linhasListagens.length - 1)
            lista.currentIndex = indiceListagem
            root.selecionarListagemPorIndice(indiceListagem)
            Qt.callLater(function() {
                lista.contentY = estado.posicao
                if (root.visible && !root.detalhe && !backend.centralAberta)
                    lista.forceActiveFocus()
            })
        }
    }
    function selecionarListagemPorIndice(indice) {
        if (indice < 0 || indice >= root.linhasListagens.length || root.linhasListagens[indice].grupo) {
            root.listagemSelecionada = 0
            root.listagemSelecionadaNome = ""
            return
        }
        var item = root.linhasListagens[indice]
        root.listagemSelecionada = item.id
        root.listagemSelecionadaNome = item.referencia
    }
    function focarConteudo() {
        if (!visible) return
        var tabela = root.detalhe ? clientes : lista
        if (root.detalhe) root.garantirSelecaoCliente(true)
        else {
            if (tabela.count > 0 && tabela.currentIndex < 0) tabela.currentIndex = 0
            root.selecionarListagemPorIndice(tabela.currentIndex)
        }
        tabela.forceActiveFocus()
    }
    function abrirAcompanhamentoAtual() {
        if (root.vinculoSelecionado > 0 && root.clienteSelecionadoStatus === "Em aberto") acompanhamentoListagem.open()
    }
    function salvarAcompanhamentoAtual() {
        var dataIso = root.isoDataValida(dataAcompanhamentoListagem.text)
        if (!dataIso) {
            erroDataAcompanhamentoListagem.text = "Informe uma data válida no formato dd/mm/aaaa."
            dataAcompanhamentoListagem.forceActiveFocus()
            dataAcompanhamentoListagem.selectAll()
            return
        }
        erroDataAcompanhamentoListagem.text = ""
        var salvo = false
        root.executarPreservandoPosicao(function() {
            salvo = backend.salvarAcompanhamentoListagem(
                    root.vinculoSelecionado,
                    dataIso,
                    "Prometeu pagamento",
                    observacaoAcompanhamentoListagem.text,
                    valorPrometidoListagem.text)
        })
        if (salvo) {
            acompanhamentoListagem.close()
        }
    }
    function dataIso(ano, mes, dia) {
        return String(ano).padStart(4, "0") + "-" + String(mes + 1).padStart(2, "0") + "-" + String(dia).padStart(2, "0")
    }
    function nomeMes(mes) {
        return ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
                "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"][mes]
    }
    function selecionarDataCalendario(ano, mes, dia) {
        root.dataCalendarioSelecionada = root.dataIso(ano, mes, dia)
        dataAcompanhamentoListagem.text = String(dia).padStart(2, "0") + "/"
                + String(mes + 1).padStart(2, "0") + "/" + String(ano).padStart(4, "0")
        erroDataAcompanhamentoListagem.text = ""
        calendarioMes.month = mes
        calendarioMes.year = ano
    }
    function sincronizarCalendarioComCampo() {
        var iso = root.isoDataValida(dataAcompanhamentoListagem.text)
        if (!iso) {
            var hoje = new Date()
            root.dataCalendarioSelecionada = ""
            calendarioMes.month = hoje.getMonth()
            calendarioMes.year = hoje.getFullYear()
            return
        }
        var partes = iso.split("-")
        root.dataCalendarioSelecionada = iso
        calendarioMes.month = Number(partes[1]) - 1
        calendarioMes.year = Number(partes[0])
    }
    function moverMesCalendario(delta) {
        var novaData = new Date(calendarioMes.year, calendarioMes.month + delta, 1)
        calendarioMes.month = novaData.getMonth()
        calendarioMes.year = novaData.getFullYear()
    }
    function exibirAgendamento(item) {
        return item.agendadoIso && !item.agendamentoDesconsiderado
    }
    function situacaoAcompanhamento(item) {
        root.relogioAcompanhamento
        if (item.status !== "Em aberto") return "—"
        if (root.exibirAgendamento(item)) return item.agendadoBr || root.dataBr(item.agendadoIso)
        var ultimaCobranca = item.ultimaCobrancaIso ? Date.parse(item.ultimaCobrancaIso) : NaN
        var ultimoResultado = item.ultimoResultadoIso ? Date.parse(item.ultimoResultadoIso) : NaN
        if (!isNaN(ultimoResultado) && (isNaN(ultimaCobranca) || ultimoResultado > ultimaCobranca)) return item.ultimoResultado || "Atualizado"
        if (!isNaN(ultimaCobranca)) return root.relogioAcompanhamento - ultimaCobranca >= 86400000 ? "Não respondeu" : "Em aguardo"
        return item.ultimoResultado || "Sem atualização"
    }
    function corSituacaoAcompanhamento(item, situacao) {
        if (root.exibirAgendamento(item)) return item.agendadoIso < root.hojeIso() ? backend.cores.danger : backend.cores.success
        if (situacao === "Em aguardo") return backend.cores.accent
        if (situacao === "Não respondeu") return backend.cores.danger
        return backend.cores.muted
    }
    function xNaColunaAcompanhamento(x) {
        if (root.mostrarExclusao) return false
        var inicio = root.margemTabela + root.colunaCliente(root.larguraIndicadores) + root.espacamentoColuna + root.colunaCliente(root.larguraNome) + root.espacamentoColuna + root.colunaCliente(root.larguraCidade) + root.espacamentoColuna
        return x >= inicio && x <= inicio + root.colunaCliente(root.larguraAcompanhamento)
    }
    function hojeIso() {
        var hoje = new Date()
        return hoje.getFullYear() + "-" + String(hoje.getMonth()+1).padStart(2,"0") + "-" + String(hoje.getDate()).padStart(2,"0")
    }
    function dataBr(valor) {
        if (!valor || valor.length < 10) return ""
        return valor.slice(8,10) + "/" + valor.slice(5,7) + "/" + valor.slice(0,4)
    }
    function isoDataValida(valor) {
        var partes = String(valor || "").trim().split("/")
        if (partes.length !== 3 || partes[0].length !== 2 || partes[1].length !== 2 || partes[2].length !== 4) return ""
        var dia = Number(partes[0]), mes = Number(partes[1]), ano = Number(partes[2])
        var data = new Date(ano, mes - 1, dia)
        if (data.getFullYear() !== ano || data.getMonth() !== mes - 1 || data.getDate() !== dia) return ""
        return partes[2] + "-" + partes[1] + "-" + partes[0]
    }
    function selecionarAbaClientes(indice) {
        abaClientes = indice
        root.limparSelecaoCliente()
        clientes.currentIndex = -1
        Qt.callLater(function() { root.garantirSelecaoCliente(true) })
    }
}
