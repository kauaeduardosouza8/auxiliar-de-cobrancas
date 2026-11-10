import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: root
    modal: true
    width: Math.min(1000, Math.max(300, Overlay.overlay ? Overlay.overlay.width - 24 : 1000))
    height: Math.min(720, Math.max(300, Overlay.overlay ? Overlay.overlay.height - 24 : 720))
    anchors.centerIn: Overlay.overlay
    closePolicy: Popup.CloseOnEscape
    padding: 0

    property int aba: 0
    property var retiradaSpcSelecionada: ({})
    property int cobrancaSelecionada: 0
    property int promessaSelecionada: 0
    property string promessaStatus: ""
    property int parcelaSelecionada: 0
    property int parcelaAntesRecarga: 0
    property bool recarregandoParcelas: false
    property int parcelaNumero: 0
    property string parcelaValor: ""
    property string parcelaVencimento: ""
    property string parcelaStatus: ""
    property string parcelaPagamento: ""
    readonly property bool negociacaoArquivada: backend.centralNegociacao.status === "arquivada"
    property var lembreteParcela: ({})
    readonly property var parcelaAtual: backend.centralParcelas.find(function(p) { return p.id === root.parcelaSelecionada }) || ({})
    readonly property bool dialogoCobrancaParcelaAberto: previaCobrancaParcela.visible || confirmarEnvioParcela.visible
    readonly property bool dialogoParcelaAberto: editarParcela.visible || pagamentoParcela.visible || confirmarReabrirParcela.visible || confirmarExcluirParcela.visible || agendamentoParcela.visible || confirmarCancelarAgendamento.visible
    readonly property bool subdialogoAberto: cancelarRetiradaSpc.visible || detalhesWhatsApp.visible || confirmarCobranca.visible || confirmarExcluirCobranca.visible || acompanhamento.visible || novaPromessa.visible || editarCadastro.visible || excluirCliente.visible || carta.visible || spc.visible || negociacao.visible || dialogoParcelaAberto || dialogoCobrancaParcelaAberto || inicioAtraso.visible
    readonly property var cobrancaDetalhada: backend.centralCobrancas.find(function(c) { return c.id === root.cobrancaSelecionada }) || ({})

    ResponsiveDialog {
        id: cancelarRetiradaSpc
        objectName: "cancelarRetiradaSpcDialog"
        preferredWidth: 480
        title: "Cancelar retirada do SPC"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Cancelar a retirada registrada em " + (root.retiradaSpcSelecionada.momento || "")
                + " na listagem “" + (root.retiradaSpcSelecionada.listagem || "") + "”?"
                + "\n\nSomente este vínculo voltará ao SPC / Advocacia, com a data de inclusão original."
                + " Pagamentos e exclusões da listagem mensal serão mantidos. O cancelamento ficará no histórico."
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: backend.cancelarRetiradaSpcCentral(root.retiradaSpcSelecionada.eventoId || 0)
    }

    ResponsiveDialog {
        id: detalhesWhatsApp
        objectName: "detalhesWhatsAppHistoricoDialog"
        preferredWidth: 650
        preferredHeight: 520
        title: "Histórico da cobrança"
        standardButtons: Dialog.Close
        contentItem: ColumnLayout {
            Text {
                Layout.fillWidth: true
                text: (root.cobrancaDetalhada.listagem || "") + " · " + (root.cobrancaDetalhada.referencia || "")
                    + "\n" + (root.cobrancaDetalhada.momento || "") + " · " + (root.cobrancaDetalhada.telefone || "Telefone não registrado")
                    + "\nModelo: " + (root.cobrancaDetalhada.modelo || "Não registrado")
                color: backend.cores.text
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: "Texto preparado no sistema, com envio confirmado manualmente. Alterações feitas no WhatsApp não são capturadas."
                color: backend.cores.muted
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    objectName: "textoWhatsAppHistoricoField"
                    text: root.cobrancaDetalhada.mensagem || "Registro antigo ou contato por outro meio, sem texto armazenado."
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                }
            }
        }
    }

    background: Rectangle {
        radius: Math.round(18 * backend.escalaCantos)
        color: backend.cores.bg
        border.width: 1
        border.color: backend.cores.border
    }

    contentItem: ColumnLayout {
        spacing: 10
        Item { Layout.preferredHeight: 2 }
        GridLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            columns: root.width >= 520 ? 2 : 1
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text { text: backend.centralCliente.nome || "Central de ações"; color: backend.cores.text; font.pixelSize: 22; font.weight: Font.Bold }
                Text {
                    text: "ERP: " + (backend.centralCliente.codigo || "—") + "  ·  " + (backend.centralCliente.referencia || "—") + "  ·  " + (backend.centralCliente.cidade || "Cidade não informada")
                    color: backend.cores.muted
                    font.pixelSize: 12
                }
            }
            ModernButton { text: "Fechar  Esc"; onClicked: backend.fecharCentralAcoes() }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            spacing: 6
            ModernButton {
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE710"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                fillColor: backend.cores.accent; borderColor: backend.cores.accent; textColor: backend.cores.onAccent
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Registrar cobrança"
                onClicked: confirmarCobranca.open()
            }
            ModernButton {
                objectName: "atualizarAcompanhamentoCentralButton"
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE717"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Atualizar contato"
                onClicked: root.abrirAcompanhamento()
            }
            ModernButton {
                objectName: "novaPromessaCentralButton"
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE823"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Nova promessa de pagamento (Alt+P)"
                onClicked: root.abrirNovaPromessa()
            }
            ModernButton {
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE715"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Enviar carta (Alt+C)"
                onClicked: carta.open()
            }
            ModernButton {
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE83D"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18; textColor: backend.cores.danger
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Encaminhar ao SPC (Alt+S)"
                onClicked: spc.open()
            }
            ModernButton {
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE8D4"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Negociar (Alt+R)"
                enabled: !root.negociacaoArquivada
                onClicked: negociacao.open()
            }
            ModernButton {
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE70F"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Editar cadastro (Alt+E)"
                onClicked: editarCadastro.open()
            }
            ModernButton {
                objectName: "excluirTodasListagensButton"
                Layout.fillWidth: true; Layout.minimumWidth: 28; Layout.maximumWidth: 72
                leftPadding: 2; rightPadding: 2; text: "\uE74D"; font.family: "Segoe Fluent Icons"; font.pixelSize: 18; textColor: backend.cores.danger
                ToolTip.visible: hovered; ToolTip.delay: 450; ToolTip.text: "Excluir de todas as listagens"
                onClicked: { backend.prepararExclusaoClienteCentral(); excluirCliente.open() }
            }
            Item { Layout.fillWidth: true }
        }

        Rectangle {
            visible: (backend.centralCliente.cartaEnviadaEm || "").length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            implicitHeight: avisoCarta.implicitHeight + 18
            radius: Math.round(10 * backend.escalaCantos)
            color: backend.cores.accentSoft
            border.width: 1
            border.color: backend.cores.accent
            Text {
                id: avisoCarta
                anchors.fill: parent
                anchors.margins: 9
                text: "CARTA ENVIADA  ·  " + root.dataBr(backend.centralCliente.cartaEnviadaEm) + ((backend.centralCliente.prazoSpc || "").length ? "  ·  Prazo para SPC: " + root.dataBr(backend.centralCliente.prazoSpc) : "")
                color: backend.cores.text
                font.pixelSize: 11
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
            }
        }

        GridLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            rowSpacing: 6
            columnSpacing: 6
            columns: root.width >= 860 ? 5 : root.width >= 560 ? 3 : 2
            Repeater {
                model: [
                    {label:"Resumo", index:0},
                    {label:"Cobranças (" + backend.centralCobrancas.length + ")", index:1},
                    {label:"Linha do tempo", index:2},
                    {label:"Promessas (" + backend.centralPromessas.length + ")", index:3},
                    {label:"Parcelas (" + backend.centralParcelas.length + ")", index:4}
                ]
                ModernButton {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label
                    fillColor: root.aba === modelData.index ? backend.cores.selected : "transparent"
                    borderColor: root.aba === modelData.index ? backend.cores.accent : backend.cores.border
                    onClicked: root.aba = modelData.index
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.bottomMargin: 18
            radius: Math.round(14 * backend.escalaCantos)
            color: backend.cores.surface
            border.width: 1
            border.color: backend.cores.border

            StackLayout {
                anchors.fill: parent
                anchors.margins: 12
                currentIndex: root.aba

                ScrollView {
                    clip: true
                    ColumnLayout {
                        width: parent.width
                        spacing: 10
                        Text { text: "Situação atual"; color: backend.cores.text; font.pixelSize: 18; font.weight: Font.Bold }
                        Text { Layout.fillWidth: true; text: "Etapa: " + root.etapaTexto(backend.centralCliente.etapa) + "  ·  Cobranças enviadas: " + (backend.centralCliente.totalCobrancas || 0); color: backend.cores.text; wrapMode: Text.WordWrap }
                        Text { Layout.fillWidth: true; text: "Telefones: " + ((backend.centralCliente.telefones || []).join("  ·  ") || "Não cadastrado") + "  ·  CPF: " + (backend.centralCliente.cpf || "Não cadastrado"); color: backend.cores.muted; wrapMode: Text.WordWrap }
                        Text { visible: backend.centralCliente.somenteTelefoneFixo || false; Layout.fillWidth: true; text: "☎ Somente telefone fixo cadastrado"; color: "#a879d6"; wrapMode: Text.WordWrap }
                        Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
                        Text { text: "Próximo passo"; color: backend.cores.text; font.pixelSize: 16; font.weight: Font.Bold }
                        Text {
                            Layout.fillWidth: true
                            text: (backend.centralCliente.agendadoPara || "").length ? "Pagamento agendado para " + backend.centralCliente.agendadoParaBr + "  ·  " + (backend.centralCliente.agendamentoObservacao || "Sem observação") : "Nenhum pagamento ou retorno agendado."
                            color: (backend.centralCliente.agendadoPara || "").length ? backend.cores.success : backend.cores.muted
                            wrapMode: Text.WordWrap
                        }
                        Text { visible: (backend.centralCliente.flagDescricao || "").length > 0; Layout.fillWidth: true; text: backend.centralCliente.flagDescricao || ""; color: backend.cores.accent; wrapMode: Text.WordWrap }
                        Text { visible: (backend.centralCliente.spcIncluidoEm || "").length > 0; text: "Incluído no SPC em " + root.dataBr(backend.centralCliente.spcIncluidoEm); color: backend.cores.danger; font.weight: Font.DemiBold }
                        ModernButton { visible: backend.centralCliente.etapa === "spc"; text: "Ajustar início do atraso  ·  " + (backend.centralCliente.mesesAtraso || 0) + " meses"; onClicked: inicioAtraso.open() }
                    }
                }

                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        Row { Layout.fillWidth: true; height: 32; spacing: 8
                            Text { width: root.colunaCentral(cobrancas.width, 190, 0.36, 92); text: "DATA E HORA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: Math.max(0, cobrancas.width - root.colunaCentral(cobrancas.width, 190, 0.36, 92) - 16); text: "REFERÊNCIA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                        }
                        ListView {
                            id: cobrancas
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            model: backend.centralCobrancas
                            clip: true
                            spacing: 3
                            delegate: Rectangle {
                                required property var modelData
                                width: cobrancas.width
                                height: backend.alturaLinha
                                radius: Math.round(8 * backend.escalaCantos)
                                color: root.cobrancaSelecionada === modelData.id ? backend.cores.selected : mouseCobranca.containsMouse ? backend.cores.surface2 : "transparent"
                                Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                                    Text { width: root.colunaCentral(cobrancas.width, 190, 0.36, 92); anchors.verticalCenter: parent.verticalCenter; text: modelData.momento; color: backend.cores.text; elide: Text.ElideRight }
                                    Text { width: Math.max(0, cobrancas.width - root.colunaCentral(cobrancas.width, 190, 0.36, 92) - 16); anchors.verticalCenter: parent.verticalCenter; text: modelData.tipo + "  ·  " + modelData.referencia; color: modelData.tipo === "Sem número" ? backend.cores.danger : backend.cores.muted; font.weight: modelData.tipo === "Sem número" ? Font.DemiBold : Font.Normal; elide: Text.ElideRight }
                                }
                                MouseArea { id: mouseCobranca; anchors.fill: parent; hoverEnabled: true; onClicked: root.cobrancaSelecionada = modelData.id }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Item { Layout.fillWidth: true }
                            ModernButton { objectName: "detalhesCobrancaButton"; enabled: root.cobrancaSelecionada > 0; text: "Ver mensagem"; onClicked: detalhesWhatsApp.open() }
                            ModernButton { enabled: root.cobrancaSelecionada > 0; text: "Excluir cobrança"; textColor: backend.cores.danger; onClicked: confirmarExcluirCobranca.open() }
                        }
                    }
                }

                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        Row { Layout.fillWidth: true; height: 32; spacing: 8
                            Text { width: root.colunaCentral(eventos.width, 170, 0.22, 76); text: "DATA E HORA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(eventos.width, 130, 0.16, 58); text: "TIPO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(eventos.width, 220, 0.24, 76); text: "LISTAGEM"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: Math.max(0, eventos.width - root.colunaCentral(eventos.width, 170, 0.22, 76) - root.colunaCentral(eventos.width, 130, 0.16, 58) - root.colunaCentral(eventos.width, 220, 0.24, 76) - 32); text: "OCORRÊNCIA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                        }
                        ListView {
                            id: eventos
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            model: backend.centralEventos
                            clip: true
                            spacing: 3
                            delegate: Rectangle {
                                required property var modelData
                                width: eventos.width
                                height: backend.alturaLinha
                                radius: Math.round(8 * backend.escalaCantos)
                                color: hoverEvento.containsMouse ? backend.cores.surface2 : "transparent"
                                Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                                    Text { width: root.colunaCentral(eventos.width, 170, 0.22, 76); anchors.verticalCenter: parent.verticalCenter; text: modelData.momento; color: backend.cores.muted; font.pixelSize: 11; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(eventos.width, 130, 0.16, 58); anchors.verticalCenter: parent.verticalCenter; text: modelData.tipo; color: backend.cores.accent; font.pixelSize: 11; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(eventos.width, 220, 0.24, 76); anchors.verticalCenter: parent.verticalCenter; text: modelData.listagem || "—"; color: backend.cores.muted; font.pixelSize: 11; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: Math.max(0, eventos.width - root.colunaCentral(eventos.width, 170, 0.22, 76) - root.colunaCentral(eventos.width, 130, 0.16, 58) - root.colunaCentral(eventos.width, 220, 0.24, 76) - 32); anchors.verticalCenter: parent.verticalCenter; text: modelData.descricao; color: backend.cores.text; font.pixelSize: 11; elide: Text.ElideRight }
                                }
                                MouseArea {
                                    id: hoverEvento
                                    objectName: "eventoCentral_" + modelData.eventoId
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: modelData.podeCancelarRetiradaSpc ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onClicked: {
                                        if (modelData.podeCancelarRetiradaSpc) {
                                            root.retiradaSpcSelecionada = modelData
                                            cancelarRetiradaSpc.open()
                                        }
                                    }
                                    ToolTip.visible: containsMouse
                                    ToolTip.delay: 500
                                    ToolTip.text: modelData.podeCancelarRetiradaSpc
                                        ? "Clique para cancelar esta retirada do SPC"
                                        : (modelData.retiradaSpcCancelada ? "Retirada do SPC já cancelada" : modelData.descricao)
                                }
                            }
                        }
                    }
                }

                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        Row { Layout.fillWidth: true; height: 32; spacing: 8
                            Text { width: root.colunaCentral(promessas.width, 120, 0.18, 62); text: "DATA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(promessas.width, 130, 0.18, 62); text: "VALOR"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(promessas.width, 130, 0.22, 72); text: "SITUAÇÃO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: Math.max(0, promessas.width - root.colunaCentral(promessas.width, 120, 0.18, 62) - root.colunaCentral(promessas.width, 130, 0.18, 62) - root.colunaCentral(promessas.width, 130, 0.22, 72) - 32); text: "OBSERVAÇÃO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                        }
                        ListView {
                            id: promessas
                            objectName: "centralPromisesTable"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            model: backend.centralPromessas
                            clip: true
                            spacing: 3
                            focus: visible
                            keyNavigationEnabled: true
                            onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                            onCurrentIndexChanged: root.selecionarPromessaPorIndice(currentIndex)
                            onVisibleChanged: if (visible) Qt.callLater(function() { promessas.forceActiveFocus() })
                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                width: promessas.width
                                height: backend.alturaLinha
                                radius: Math.round(8 * backend.escalaCantos)
                                color: root.promessaSelecionada === modelData.id ? backend.cores.selected : mousePromessa.containsMouse ? backend.cores.surface2 : "transparent"
                                Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                                    Text { width: root.colunaCentral(promessas.width, 120, 0.18, 62); anchors.verticalCenter: parent.verticalCenter; text: modelData.data; color: backend.cores.text; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(promessas.width, 130, 0.18, 62); anchors.verticalCenter: parent.verticalCenter; text: modelData.valor; color: backend.cores.text; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(promessas.width, 130, 0.22, 72); anchors.verticalCenter: parent.verticalCenter; text: modelData.status; color: modelData.status === "cumprida" ? backend.cores.success : modelData.status === "descumprida" ? backend.cores.danger : backend.cores.accent; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: Math.max(0, promessas.width - root.colunaCentral(promessas.width, 120, 0.18, 62) - root.colunaCentral(promessas.width, 130, 0.18, 62) - root.colunaCentral(promessas.width, 130, 0.22, 72) - 32); anchors.verticalCenter: parent.verticalCenter; text: modelData.observacao || "—"; color: backend.cores.muted; elide: Text.ElideRight }
                                }
                                MouseArea { id: mousePromessa; anchors.fill: parent; hoverEnabled: true; onClicked: { promessas.currentIndex = index; root.selecionarPromessaPorIndice(index) } }
                            }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: root.width < 700 ? 2 : 4
                            columnSpacing: 6
                            rowSpacing: 6
                            ModernButton { objectName: "novaPromessaAbaButton"; Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Nova promessa  Insert"; onClicked: root.abrirNovaPromessa() }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; enabled: root.promessaSelecionada > 0; text: "Marcar aguardando"; onClicked: backend.atualizarPromessaCentral(root.promessaSelecionada, "aguardando") }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; enabled: root.promessaSelecionada > 0; text: "Marcar descumprida"; textColor: backend.cores.danger; onClicked: backend.atualizarPromessaCentral(root.promessaSelecionada, "descumprida") }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; enabled: root.promessaSelecionada > 0; text: "Marcar cumprida"; textColor: backend.cores.success; onClicked: backend.atualizarPromessaCentral(root.promessaSelecionada, "cumprida") }
                        }
                    }
                }

                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 8

                        GridLayout {
                            Layout.fillWidth: true
                            columns: root.width >= 780 ? 2 : 1
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 2
                                Text {
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    text: root.negociacaoArquivada ? "Negociação arquivada · consulta do histórico" : Object.keys(backend.centralNegociacao).length ? "Controle da negociação" : "Nenhuma negociação cadastrada"
                                    color: backend.cores.text
                                    font.pixelSize: 17
                                    font.weight: Font.Bold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: Object.keys(backend.centralNegociacao).length
                                        ? "Total: " + backend.centralNegociacao.valorTotal + "  ·  Parcelas abertas: " + (backend.centralNegociacao.parcelasAbertas || "nenhuma") + "  ·  Pagas: " + (backend.centralNegociacao.pagamentos || "nenhuma")
                                        : "Crie a negociação para gerar e acompanhar as parcelas deste cliente."
                                    color: backend.cores.muted
                                    elide: Text.ElideRight
                                }
                            }
                            RowLayout {
                                Layout.alignment: Qt.AlignRight
                                ModernButton {
                                    objectName: "enviarCobrancaParcelaButton"
                                    text: "Enviar cobrança"
                                    enabled: root.parcelaAtual.status === "aberta" && backend.centralNegociacao.status === "ativa" && backend.centralCliente.etapa === "negociacao"
                                    ToolTip.visible: hovered
                                    ToolTip.delay: 450
                                    ToolTip.text: "Preparar lembrete no WhatsApp para a parcela selecionada. Confirme o envio depois."
                                    onClicked: root.prepararLembreteParcela()
                                }
                                ModernButton {
                                    objectName: "ajustarNegociacaoButton"
                                    text: Object.keys(backend.centralNegociacao).length ? "Ajustar negociação" : "Criar negociação"
                                    enabled: !root.negociacaoArquivada
                                    fillColor: backend.cores.accent
                                    borderColor: backend.cores.accent
                                    textColor: backend.cores.onAccent
                                    onClicked: negociacao.open()
                                }
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: "Marque para registrar o pagamento e informe a data. Desmarque para reabrir a parcela."
                            color: backend.cores.muted
                            font.pixelSize: 11
                            wrapMode: Text.WordWrap
                        }

                        Row {
                            Layout.fillWidth: true
                            height: 30
                            spacing: 8
                            Text { width: root.colunaCentral(listaParcelas.width, 70, 0.10, 36); text: "PAGA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(listaParcelas.width, 80, 0.11, 40); text: "PARCELA"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(listaParcelas.width, 125, 0.18, 62); text: "VENCIMENTO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(listaParcelas.width, 125, 0.17, 58); text: "VALOR"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: root.colunaCentral(listaParcelas.width, 105, 0.16, 54); text: "SITUAÇÃO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                            Text { width: Math.max(0, listaParcelas.width - root.colunaCentral(listaParcelas.width, 70, 0.10, 36) - root.colunaCentral(listaParcelas.width, 80, 0.11, 40) - root.colunaCentral(listaParcelas.width, 125, 0.18, 62) - root.colunaCentral(listaParcelas.width, 125, 0.17, 58) - root.colunaCentral(listaParcelas.width, 105, 0.16, 54) - 48); text: "PAGAMENTO / AGENDAMENTO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight }
                        }

                        ListView {
                            id: listaParcelas
                            objectName: "clientInstallmentsTable"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            model: backend.centralParcelas
                            clip: true
                            spacing: 3
                            focus: visible
                            keyNavigationEnabled: true
                            onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                            onCurrentIndexChanged: if (!root.recarregandoParcelas) root.selecionarParcelaPorIndice(currentIndex)
                            onVisibleChanged: if (visible) Qt.callLater(function() { listaParcelas.forceActiveFocus() })
                            Keys.onReturnPressed: if (root.parcelaSelecionada > 0 && !root.negociacaoArquivada && root.parcelaStatus !== "paga") editarParcela.open()
                            Keys.onEnterPressed: if (root.parcelaSelecionada > 0 && !root.negociacaoArquivada && root.parcelaStatus !== "paga") editarParcela.open()
                            Keys.onSpacePressed: root.alternarPagamentoParcela()

                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                width: listaParcelas.width
                                height: backend.alturaLinha
                                radius: Math.round(8 * backend.escalaCantos)
                                color: root.parcelaSelecionada === modelData.id ? backend.cores.selected : parcelaMouse.containsMouse ? backend.cores.surface2 : "transparent"
                                border.width: root.parcelaSelecionada === modelData.id ? 1 : 0
                                border.color: backend.cores.accent
                                ToolTip.visible: parcelaMouse.containsMouse && !!modelData.agendadoBr
                                ToolTip.text: "Pagamento agendado: " + (modelData.agendadoBr || "") + (modelData.agendamentoObservacao ? "\n" + modelData.agendamentoObservacao : "")

                                MouseArea {
                                    id: parcelaMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: { listaParcelas.currentIndex = index; root.selecionarParcelaPorIndice(index) }
                                    onDoubleClicked: if (!root.negociacaoArquivada && root.parcelaStatus !== "paga") editarParcela.open()
                                }

                                Row {
                                    anchors.fill: parent
                                    anchors.leftMargin: 8
                                    spacing: 8
                                    CheckBox {
                                        enabled: !root.negociacaoArquivada
                                        width: root.colunaCentral(listaParcelas.width, 70, 0.10, 36)
                                        anchors.verticalCenter: parent.verticalCenter
                                        checked: modelData.status === "paga"
                                        focusPolicy: Qt.NoFocus
                                        ToolTip.visible: hovered
                                        ToolTip.text: checked ? "Desmarcar e reabrir parcela" : "Marcar como paga"
                                        onClicked: {
                                            var novoEstado = checked
                                            checked = modelData.status === "paga"
                                            listaParcelas.currentIndex = index
                                            root.selecionarParcelaPorIndice(index)
                                            if (novoEstado && modelData.status !== "paga") pagamentoParcela.open()
                                            else if (!novoEstado && modelData.status === "paga") confirmarReabrirParcela.open()
                                        }
                                    }
                                    Text { width: root.colunaCentral(listaParcelas.width, 80, 0.11, 40); anchors.verticalCenter: parent.verticalCenter; text: modelData.numero + "ª"; color: backend.cores.text; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(listaParcelas.width, 125, 0.18, 62); anchors.verticalCenter: parent.verticalCenter; text: modelData.vencimento; color: backend.cores.text; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(listaParcelas.width, 125, 0.17, 58); anchors.verticalCenter: parent.verticalCenter; text: modelData.valor; color: backend.cores.accent; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: root.colunaCentral(listaParcelas.width, 105, 0.16, 54); anchors.verticalCenter: parent.verticalCenter; text: modelData.status; color: modelData.status === "paga" ? backend.cores.success : backend.cores.accent; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                    Text { width: Math.max(0, listaParcelas.width - root.colunaCentral(listaParcelas.width, 70, 0.10, 36) - root.colunaCentral(listaParcelas.width, 80, 0.11, 40) - root.colunaCentral(listaParcelas.width, 125, 0.18, 62) - root.colunaCentral(listaParcelas.width, 125, 0.17, 58) - root.colunaCentral(listaParcelas.width, 105, 0.16, 54) - 48); anchors.verticalCenter: parent.verticalCenter; text: modelData.status === "paga" ? modelData.pagamento : (modelData.agendadoBr ? "Agendado: " + modelData.agendadoBr : "—"); color: modelData.status === "paga" ? backend.cores.success : backend.cores.muted; elide: Text.ElideRight }
                                }
                            }
                            ScrollBar.vertical: ScrollBar { }
                        }

                        Text {
                            visible: backend.centralParcelas.length === 0
                            Layout.alignment: Qt.AlignHCenter
                            text: "Nenhuma parcela cadastrada para este cliente."
                            color: backend.cores.muted
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: root.width >= 900 ? 5 : (root.width >= 720 ? 3 : 2)
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Nova parcela  Insert"; enabled: Object.keys(backend.centralNegociacao).length > 0 && !root.negociacaoArquivada; onClicked: root.novaParcela() }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Editar  Enter"; enabled: root.parcelaSelecionada > 0 && !root.negociacaoArquivada && root.parcelaStatus !== "paga"; onClicked: editarParcela.open() }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Excluir  Delete"; enabled: root.parcelaSelecionada > 0 && !root.negociacaoArquivada && root.parcelaStatus !== "paga"; textColor: backend.cores.danger; onClicked: confirmarExcluirParcela.open() }
                            ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: root.parcelaStatus === "paga" ? "Reabrir parcela" : "Marcar como paga"; enabled: root.parcelaSelecionada > 0 && !root.negociacaoArquivada; textColor: root.parcelaStatus === "paga" ? backend.cores.accent : backend.cores.success; onClicked: root.alternarPagamentoParcela() }
                            ModernButton { objectName: "scheduleInstallmentButton"; Layout.fillWidth: true; Layout.minimumWidth: 0; text: root.parcelaAtual.agendadoIso ? "Alterar agendamento" : "Agendar pagamento"; enabled: root.parcelaSelecionada > 0 && !root.negociacaoArquivada && root.parcelaStatus !== "paga"; onClicked: agendamentoParcela.open() }
                        }
                    }
                }
            }
        }
    }

    ResponsiveDialog {
        id: confirmarCobranca
        preferredWidth: 440
        title: "Registrar cobrança"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Registrar cobrança para " + (backend.centralCliente.nome || "este cliente") + "?"
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: backend.registrarCobrancaCentral()
    }
    ResponsiveDialog {
        id: previaCobrancaParcela
        objectName: "previaCobrancaParcelaDialog"
        preferredWidth: 700
        preferredHeight: 540
        title: "Lembrete da parcela no WhatsApp"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: root.lembreteParcela.nome || ""
                color: backend.cores.text; font.bold: true; wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                text: root.resumoLembreteParcela()
                color: backend.cores.accent; wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "Modelo: " + (root.lembreteParcela.modelo_nome || ""); color: backend.cores.muted; elide: Text.ElideRight }
                ModernButton { text: "Reaplicar modelo"; onClicked: root.reaplicarLembreteParcela() }
            }
            ComboBox {
                id: telefoneCobrancaParcela
                objectName: "telefoneCobrancaParcelaCombo"
                Layout.fillWidth: true
                model: root.lembreteParcela.telefones || []
            }
            WhatsAppPlatformSelector { Layout.fillWidth: true }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                TextArea {
                    id: textoCobrancaParcela
                    objectName: "textoCobrancaParcelaField"
                    color: backend.cores.text
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    background: Rectangle { color: backend.cores.bg; radius: Math.round(8 * backend.escalaCantos); border.color: backend.cores.border }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "Abrir a conversa não registra cobrança. Envie manualmente no WhatsApp e confirme depois."
                color: backend.cores.muted; wrapMode: Text.WordWrap
            }
        }
        onOpened: { standardButton(Dialog.Ok).text = "Abrir WhatsApp"; textoCobrancaParcela.forceActiveFocus() }
        onAccepted: {
            if (backend.abrirWhatsAppParcelaCentral(root.lembreteParcela.parcela.id,
                    textoCobrancaParcela.text, telefoneCobrancaParcela.currentText)) {
                Qt.callLater(function() { confirmarEnvioParcela.open() })
            } else Qt.callLater(function() { previaCobrancaParcela.open() })
        }
        onRejected: backend.cancelarEnvioWhatsAppParcelaCentral()
    }
    ResponsiveDialog {
        id: confirmarEnvioParcela
        objectName: "confirmarEnvioCobrancaParcelaDialog"
        preferredWidth: 560
        title: "Confirmar envio da cobrança"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "A mensagem foi realmente enviada para " + (root.lembreteParcela.nome || "")
                + " (" + telefoneCobrancaParcela.currentText + ")?\n\n" + root.resumoLembreteParcela()
                + "\n\nConfirme somente após pressionar Enviar no WhatsApp. O histórico guardará o texto preparado aqui; alterações no WhatsApp não são capturadas."
            color: backend.cores.text; wrapMode: Text.WordWrap
        }
        onAccepted: {
            if (!backend.confirmarEnvioWhatsAppParcelaCentral(root.lembreteParcela.parcela.id))
                Qt.callLater(function() { confirmarEnvioParcela.open() })
        }
        onRejected: backend.cancelarEnvioWhatsAppParcelaCentral()
    }
    ResponsiveDialog {
        id: confirmarExcluirCobranca
        preferredWidth: 440
        title: "Excluir cobrança"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text {
            text: "Excluir a cobrança selecionada?"
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAccepted: {
            if (backend.excluirCobrancaCentral(root.cobrancaSelecionada))
                root.cobrancaSelecionada = 0
        }
    }

    ResponsiveDialog {
        id: acompanhamento
        objectName: "acompanhamentoCentralDialog"
        preferredWidth: 560
        title: "Atualizar acompanhamento"
        standardButtons: Dialog.NoButton
        contentItem: ColumnLayout {
            spacing: 9
            Text { text: "Resultado do contato"; color: backend.cores.muted }
            ComboBox {
                id: resultadoContato
                objectName: "resultadoAcompanhamentoCombo"
                Layout.fillWidth: true
                model: ["Sem atualização manual", "Não respondeu", "Prometeu pagamento", "Solicitou retorno", "Renegociação proposta", "Contestou a dívida"]
                onCurrentTextChanged: if (currentText === "Prometeu pagamento") Qt.callLater(function() { dataAcompanhamento.forceActiveFocus(); dataAcompanhamento.selectAll() })
            }
            Text {
                visible: resultadoContato.currentText === "Prometeu pagamento"
                text: "Data prometida"
                color: backend.cores.muted
            }
            TextField {
                id: dataAcompanhamento
                objectName: "dataAcompanhamentoField"
                Layout.fillWidth: true
                visible: resultadoContato.currentText === "Prometeu pagamento"
                placeholderText: "dd/mm/aaaa"
                inputMask: "00/00/0000;_"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: dataAcompanhamento.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            Text {
                id: erroDataAcompanhamento
                objectName: "erroDataAcompanhamentoText"
                Layout.fillWidth: true
                visible: resultadoContato.currentText === "Prometeu pagamento" && text.length > 0
                color: backend.cores.danger
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            TextField {
                id: valorPrometido
                objectName: "valorAcompanhamentoField"
                Layout.fillWidth: true
                visible: resultadoContato.currentText === "Prometeu pagamento"
                placeholderText: "Valor prometido (opcional)"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: valorPrometido.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            TextField {
                id: observacaoAcompanhamento
                objectName: "observacaoAcompanhamentoField"
                Layout.fillWidth: true
                placeholderText: "Observação do contato (opcional)"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: observacaoAcompanhamento.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: acompanhamento.width < 520 ? 2 : 3
                columnSpacing: 6
                rowSpacing: 6
                ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; visible: (backend.centralCliente.agendadoPara || "").length > 0; text: "Limpar acompanhamento"; textColor: backend.cores.danger; onClicked: { if (backend.limparAcompanhamentoCentral()) acompanhamento.close() } }
                ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Cancelar"; onClicked: acompanhamento.close() }
                ModernButton { Layout.fillWidth: true; Layout.minimumWidth: 0; objectName: "salvarAcompanhamentoButton"; text: "Salvar atualização"; fillColor: backend.cores.accent; borderColor: backend.cores.accent; textColor: backend.cores.onAccent; onClicked: root.salvarAcompanhamento() }
            }
        }
        onOpened: {
            dataAcompanhamento.text = root.dataBr(backend.centralCliente.agendadoPara || "")
            observacaoAcompanhamento.text = backend.centralCliente.agendamentoObservacao || ""
            resultadoContato.currentIndex = 0
            valorPrometido.clear()
            erroDataAcompanhamento.text = ""
        }
    }

    ResponsiveDialog {
        id: novaPromessa
        objectName: "novaPromessaCentralDialog"
        preferredWidth: 540
        title: "Nova promessa de pagamento"
        standardButtons: Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 9
            Text { text: "Data prometida"; color: backend.cores.muted }
            TextField {
                id: dataNovaPromessa
                objectName: "dataNovaPromessaField"
                Layout.fillWidth: true
                placeholderText: "dd/mm/aaaa"
                inputMask: "00/00/0000;_"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: dataNovaPromessa.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            Text { text: "Valor prometido (opcional)"; color: backend.cores.muted }
            TextField {
                id: valorNovaPromessa
                objectName: "valorNovaPromessaField"
                Layout.fillWidth: true
                placeholderText: "0,00"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: valorNovaPromessa.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            Text { text: "Observação (opcional)"; color: backend.cores.muted }
            TextField {
                id: observacaoNovaPromessa
                objectName: "observacaoNovaPromessaField"
                Layout.fillWidth: true
                placeholderText: "Detalhes combinados com o cliente"
                color: backend.cores.text
                background: Rectangle { radius: Math.round(9 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: observacaoNovaPromessa.activeFocus ? backend.cores.accent : backend.cores.border }
            }
            Text {
                id: erroNovaPromessa
                objectName: "erroNovaPromessaText"
                Layout.fillWidth: true
                visible: text.length > 0
                color: backend.cores.danger
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "A promessa ficará disponível nesta Central e na linha do tempo."; color: backend.cores.muted; font.pixelSize: 11; wrapMode: Text.WordWrap }
                ModernButton {
                    objectName: "salvarNovaPromessaButton"
                    text: "Salvar promessa"
                    fillColor: backend.cores.accent
                    borderColor: backend.cores.accent
                    textColor: backend.cores.onAccent
                    onClicked: root.salvarNovaPromessa()
                }
            }
        }
        onOpened: {
            dataNovaPromessa.clear()
            valorNovaPromessa.clear()
            observacaoNovaPromessa.clear()
            erroNovaPromessa.text = ""
            dataNovaPromessa.forceActiveFocus()
        }
    }

    ResponsiveDialog {
        id: editarCadastro
        preferredWidth: 560
        title: "Editar cadastro do cliente"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: GridLayout {
            columns: 2
            rowSpacing: 7
            columnSpacing: 10
            Text { text: "Código ERP"; color: backend.cores.muted }
            TextField { id: codigoCliente; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "Nome"; color: backend.cores.muted }
            TextField { id: nomeCliente; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "CPF"; color: backend.cores.muted }
            TextField { id: cpfCliente; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "Telefone 1"; color: backend.cores.muted }
            TextField { id: telefoneCliente; objectName: "telefone1CadastroCentral"; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "Telefone 2"; color: backend.cores.muted }
            TextField { id: telefone2Cliente; objectName: "telefone2CadastroCentral"; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "Telefone 3"; color: backend.cores.muted }
            TextField { id: telefone3Cliente; objectName: "telefone3CadastroCentral"; Layout.fillWidth: true; color: backend.cores.text }
            Text { text: "Cidade"; color: backend.cores.muted }
            TextField { id: cidadeCliente; Layout.fillWidth: true; color: backend.cores.text }
        }
        onOpened: {
            codigoCliente.text = backend.centralCliente.codigo || ""
            nomeCliente.text = backend.centralCliente.nome || ""
            cpfCliente.text = backend.centralCliente.cpf || ""
            telefoneCliente.text = backend.centralCliente.telefone || ""
            telefone2Cliente.text = backend.centralCliente.telefone2 || ""
            telefone3Cliente.text = backend.centralCliente.telefone3 || ""
            cidadeCliente.text = backend.centralCliente.cidade || ""
        }
        onAccepted: {
            var codigo = codigoCliente.text
            var nome = nomeCliente.text
            var cpf = cpfCliente.text
            var telefone = telefoneCliente.text
            var telefone2 = telefone2Cliente.text
            var telefone3 = telefone3Cliente.text
            var cidade = cidadeCliente.text
            if (!backend.salvarCadastroCentral(
                    codigo, nome, cpf, telefone, cidade, telefone2, telefone3)) {
                Qt.callLater(function() {
                    editarCadastro.open()
                    codigoCliente.text = codigo
                    nomeCliente.text = nome
                    cpfCliente.text = cpf
                    telefoneCliente.text = telefone
                    telefone2Cliente.text = telefone2
                    telefone3Cliente.text = telefone3
                    cidadeCliente.text = cidade
                    nomeCliente.forceActiveFocus()
                })
            }
        }
    }

    ResponsiveDialog {
        id: excluirCliente
        objectName: "excluirTodasListagensDialog"
        preferredWidth: 620
        title: "Excluir das listagens"
        standardButtons: Dialog.Yes | Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: "Remover " + (backend.centralResumoExclusao.nome || "este cliente") +
                      " de todas as listagens em aberto?\nO cadastro, o histórico e os acompanhamentos especiais serão mantidos."
                color: backend.cores.text
                wrapMode: Text.WordWrap
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: statusExclusao.implicitHeight + 16
                radius: Math.round(8 * backend.escalaCantos)
                color: backend.cores.accentSoft
                border.width: 1
                border.color: backend.cores.border
                Text {
                    id: statusExclusao
                    objectName: "statusExclusaoTodasListagens"
                    anchors.fill: parent
                    anchors.margins: 8
                    text: "Carta enviada: " + (backend.centralResumoExclusao.emCarta ? "Sim" : "Não") +
                          "   ·   SPC: " + (backend.centralResumoExclusao.emSpc ? "Sim" : "Não") +
                          "   ·   Em negociação: " + (backend.centralResumoExclusao.emNegociacao ? "Sim" : "Não")
                    color: backend.cores.text
                    font.weight: Font.DemiBold
                }
            }
            Text {
                Layout.fillWidth: true
                text: (backend.centralResumoExclusao.totalListagens || 0) > 0
                      ? "Listagens encontradas (" + backend.centralResumoExclusao.totalListagens + "):"
                      : "O cliente não está em nenhuma listagem aberta."
                color: backend.cores.muted
                font.weight: Font.DemiBold
            }
            CheckBox {
                id: retirarSpcAoExcluirListagens
                objectName: "removeFromSpcWithCentralDelete"
                Layout.fillWidth: true
                visible: Boolean(backend.centralResumoExclusao.sugerirRetiradaSpc)
                text: "Retirar também o cliente da aba SPC / Advocacia"
                ToolTip.visible: hovered
                ToolTip.text: "A opção é manual. Cadastro, histórico e data de inclusão no SPC serão preservados."
            }
            ScrollView {
                id: listagensExclusao
                objectName: "listagensExclusaoResumo"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(240, listaListagensExclusao.implicitHeight)
                visible: (backend.centralResumoExclusao.totalListagens || 0) > 0
                clip: true
                Column {
                    id: listaListagensExclusao
                    width: listagensExclusao.availableWidth
                    spacing: 5
                    Repeater {
                        model: backend.centralResumoExclusao.listagens || []
                        delegate: Rectangle {
                            required property var modelData
                            objectName: "exclusaoListagemItem"
                            width: listaListagensExclusao.width
                            implicitHeight: detalheListagem.implicitHeight + 12
                            radius: 6
                            color: backend.cores.surface2
                            Text {
                                id: detalheListagem
                                anchors.fill: parent
                                anchors.margins: 6
                                text: modelData.nome + (modelData.referencia ? "  ·  " + modelData.referencia : "") +
                                      "  ·  " + root.etapaTexto(modelData.etapa)
                                color: backend.cores.text
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }
        onOpened: {
            standardButton(Dialog.Yes).enabled = (backend.centralResumoExclusao.totalListagens || 0) > 0
            retirarSpcAoExcluirListagens.checked = false
        }
        onAccepted: {
            var retirarSpc = retirarSpcAoExcluirListagens.visible && retirarSpcAoExcluirListagens.checked
            var vinculo = Number(backend.centralCliente.vinculoId || 0)
            var nomeListagem = backend.centralCliente.listagem || "listagens em aberto"
            if (backend.excluirClienteCentral() && retirarSpc)
                backend.retirarClienteSpc(vinculo, "Vínculos atrasados excluídos pela Central em " + nomeListagem, false)
        }
    }

    ResponsiveDialog {
        id: carta
        preferredWidth: 500
        title: "Registrar carta enviada"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: GridLayout {
            columns: 2
            rowSpacing: 8
            columnSpacing: 10
            Text { text: "Data de envio"; color: backend.cores.muted }
            TextField { id: dataCarta; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
            Text { text: "Prazo para SPC"; color: backend.cores.muted }
            SpinBox { id: prazoCarta; from: 1; to: 180; value: backend.prazoCartaSpcPadrao; editable: true }
            Text { Layout.columnSpan: 2; Layout.fillWidth: true; text: "A data prevista para encaminhamento ao SPC será calculada automaticamente."; color: backend.cores.muted; wrapMode: Text.WordWrap }
        }
        onOpened: {
            dataCarta.text = (backend.centralCliente.cartaEnviadaEm || "").length ? root.dataBr(backend.centralCliente.cartaEnviadaEm) : root.hojeBr()
            prazoCarta.value = backend.prazoCartaSpcPadrao
        }
        onAccepted: {
            var dataDigitada = dataCarta.text
            var prazoDigitado = prazoCarta.value
            if (!backend.registrarCartaCentral(root.isoDataValida(dataDigitada), prazoDigitado)) {
                Qt.callLater(function() {
                    carta.open()
                    dataCarta.text = dataDigitada
                    prazoCarta.value = prazoDigitado
                    dataCarta.forceActiveFocus()
                    dataCarta.selectAll()
                })
            }
        }
    }

    ResponsiveDialog {
        id: spc
        preferredWidth: 500
        title: "Encaminhar ao SPC / Advocacia"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { text: "Data da inclusão"; color: backend.cores.muted }
            TextField { id: dataSpc; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
            Text { Layout.fillWidth: true; text: "Este registro move o vínculo atual para a etapa SPC / Advocacia. O cliente continua visível nas listagens mensais."; color: backend.cores.muted; wrapMode: Text.WordWrap }
        }
        onOpened: dataSpc.text = (backend.centralCliente.spcIncluidoEm || "").length ? root.dataBr(backend.centralCliente.spcIncluidoEm) : root.hojeBr()
        onAccepted: {
            var dataDigitada = dataSpc.text
            if (!backend.registrarSpcCentral(root.isoDataValida(dataDigitada))) {
                Qt.callLater(function() {
                    spc.open()
                    dataSpc.text = dataDigitada
                    dataSpc.forceActiveFocus()
                    dataSpc.selectAll()
                })
            }
        }
    }

    ResponsiveDialog {
        id: negociacao
        objectName: "clientNegotiationDialog"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        preferredWidth: 640
        title: Object.keys(backend.centralNegociacao).length ? "Ajustar negociação" : "Criar negociação"
        standardButtons: Dialog.NoButton
        footer: DialogButtonBox {
            Button { text: "Salvar parcelamento"; DialogButtonBox.buttonRole: DialogButtonBox.ActionRole; onClicked: root.salvarNegociacao() }
            Button { text: "Cancelar"; DialogButtonBox.buttonRole: DialogButtonBox.RejectRole }
            onRejected: negociacao.close()
        }
        contentItem: ColumnLayout {
            spacing: 10
            GridLayout {
                Layout.fillWidth: true
                columns: negociacao.width >= 580 ? 4 : 2
                columnSpacing: 8
                rowSpacing: 6
                Text { text: "Data da negociação"; color: backend.cores.muted }
                TextField { id: dataNegociacao; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
                Text { text: "Valor total"; color: backend.cores.muted }
                TextField { id: valorNegociacao; Layout.fillWidth: true; placeholderText: "0,00"; color: backend.cores.text }
                Text { text: "Quantidade"; color: backend.cores.muted }
                SpinBox { id: quantidadeNegociacao; from: 1; to: 999; value: 1; editable: true }
                Text { text: "Primeiro vencimento"; color: backend.cores.muted }
                TextField { id: vencimentoNegociacao; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
            }
            Text {
                Layout.fillWidth: true
                text: "Ao salvar, as parcelas abertas serão recalculadas; as pagas serão preservadas. As parcelas ficam na aba Parcelas desta Central."
                color: backend.cores.muted
                wrapMode: Text.WordWrap
            }
        }
        onOpened: {
            dataNegociacao.text = Object.keys(backend.centralNegociacao).length ? backend.centralNegociacao.dataNegociacaoBr : root.hojeBr()
            valorNegociacao.text = Object.keys(backend.centralNegociacao).length ? String(backend.centralNegociacao.valorTotalNumero).replace(".", ",") : ""
            quantidadeNegociacao.value = Object.keys(backend.centralNegociacao).length ? Math.max(1, backend.centralNegociacao.quantidade) : 1
            vencimentoNegociacao.text = Object.keys(backend.centralNegociacao).length ? backend.centralNegociacao.primeiroVencimentoBr : root.hojeBr()
        }
    }

    ResponsiveDialog {
        id: editarParcela
        objectName: "clientInstallmentDialog"
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        property int alvoParcela: 0
        preferredWidth: 470
        title: root.parcelaSelecionada > 0 ? "Editar parcela" : "Nova parcela"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: GridLayout {
            columns: 2
            rowSpacing: 8
            Text { text: "Número"; color: backend.cores.muted }
            SpinBox { id: numeroParcela; objectName: "clientInstallmentNumber"; from: 1; to: 999; editable: true }
            Text { text: "Vencimento"; color: backend.cores.muted }
            TextField { id: vencimentoParcela; objectName: "clientInstallmentDueDate"; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
            Text { text: "Valor"; color: backend.cores.muted }
            TextField { id: valorParcela; objectName: "clientInstallmentValue"; Layout.fillWidth: true; placeholderText: "0,00"; color: backend.cores.text }
        }
        onAboutToShow: { alvoParcela = root.parcelaSelecionada; numeroParcela.value = root.parcelaNumero || 1; vencimentoParcela.text = root.parcelaVencimento || root.hojeBr(); valorParcela.text = root.parcelaValor || "" }
        onAccepted: {
            var parcelaId = editarParcela.alvoParcela
            var numero = numeroParcela.value
            var valor = valorParcela.text
            var vencimentoDigitado = vencimentoParcela.text
            if (!backend.salvarParcelaCentral(
                        parcelaId, numero, valor,
                        root.isoDataValida(vencimentoDigitado),
                        backend.centralNegociacao.dataNegociacao || "")) {
                Qt.callLater(function() {
                    editarParcela.open()
                    editarParcela.alvoParcela = parcelaId
                    numeroParcela.value = numero
                    valorParcela.text = valor
                    vencimentoParcela.text = vencimentoDigitado
                    vencimentoParcela.forceActiveFocus()
                    vencimentoParcela.selectAll()
                })
            }
        }
    }

    ResponsiveDialog {
        id: agendamentoParcela
        objectName: "installmentScheduleDialog"
        property int parcelaId: 0
        preferredWidth: 500
        title: "Agendar pagamento da parcela"
        standardButtons: Dialog.NoButton
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        onAboutToShow: {
            parcelaId = root.parcelaSelecionada
            dataAgendamentoParcela.text = root.parcelaAtual.agendadoBr || root.hojeBr()
            observacaoAgendamentoParcela.text = root.parcelaAtual.agendamentoObservacao || ""
            erroAgendamentoParcela.text = ""
        }
        onOpened: {
            dataAgendamentoParcela.forceActiveFocus()
            dataAgendamentoParcela.selectAll()
        }
        function salvar() {
            var dataIso = root.isoDataValida(dataAgendamentoParcela.text)
            if (!dataIso) {
                erroAgendamentoParcela.text = "Informe uma data válida no formato dd/mm/aaaa."
                dataAgendamentoParcela.forceActiveFocus()
                return
            }
            if (backend.agendarParcelaCentral(parcelaId, dataIso, observacaoAgendamentoParcela.text)) close()
        }
        contentItem: ColumnLayout {
            spacing: 8
            Text { Layout.fillWidth: true; text: root.parcelaNumero + "ª parcela · Vencimento: " + root.parcelaVencimento; color: backend.cores.text; wrapMode: Text.WordWrap }
            Text { Layout.fillWidth: true; text: "O vencimento original será mantido. O acompanhamento da parcela passará a considerar esta data agendada."; color: backend.cores.muted; wrapMode: Text.WordWrap }
            TextField { id: dataAgendamentoParcela; objectName: "installmentScheduleDateField"; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; inputMask: "00/00/0000"; color: backend.cores.text }
            TextField { id: observacaoAgendamentoParcela; objectName: "installmentScheduleNoteField"; Layout.fillWidth: true; placeholderText: "Observação (opcional)"; color: backend.cores.text }
            Text { id: erroAgendamentoParcela; objectName: "installmentScheduleError"; Layout.fillWidth: true; visible: text.length > 0; color: backend.cores.danger; wrapMode: Text.WordWrap }
            ModernButton { objectName: "cancelInstallmentScheduleButton"; Layout.fillWidth: true; visible: !!root.parcelaAtual.agendadoIso; text: "Cancelar agendamento existente"; textColor: backend.cores.danger; onClicked: confirmarCancelarAgendamento.open() }
        }
        footer: DialogButtonBox {
            Button { objectName: "saveInstallmentScheduleButton"; text: "Salvar"; DialogButtonBox.buttonRole: DialogButtonBox.ActionRole; onClicked: agendamentoParcela.salvar() }
            Button { text: "Voltar"; DialogButtonBox.buttonRole: DialogButtonBox.RejectRole }
            onRejected: agendamentoParcela.close()
        }
    }

    ResponsiveDialog {
        id: confirmarCancelarAgendamento
        objectName: "cancelInstallmentScheduleDialog"
        preferredWidth: 440
        title: "Cancelar agendamento"
        standardButtons: Dialog.Yes | Dialog.No
        background: Rectangle { color: backend.cores.surface; radius: Math.round(12 * backend.escalaCantos); border.color: backend.cores.border }
        contentItem: Text { text: "Cancelar o agendamento desta parcela? O vencimento e o histórico serão preservados."; color: backend.cores.text; wrapMode: Text.WordWrap }
        onAccepted: if (backend.cancelarAgendamentoParcelaCentral(agendamentoParcela.parcelaId)) agendamentoParcela.close()
    }

    DialogEnterHandler {
        dialogs: [agendamentoParcela, confirmarCancelarAgendamento]
        actions: [function() { agendamentoParcela.salvar() }]
    }

    ResponsiveDialog {
        id: pagamentoParcela
        objectName: "clientPaymentDateDialog"
        preferredWidth: 440
        title: "Confirmar pagamento"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { text: root.parcelaNumero + "ª parcela"; color: backend.cores.text; font.pixelSize: 15; font.weight: Font.Bold }
            TextField { id: dataPagamentoParcela; objectName: "clientPaymentDateField"; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; inputMask: "00/00/0000"; color: backend.cores.text }
            Text { id: erroDataPagamento; visible: text.length > 0; color: backend.cores.danger; font.pixelSize: 11 }
        }
        onOpened: { erroDataPagamento.text = ""; dataPagamentoParcela.text = root.parcelaPagamento !== "—" ? root.parcelaPagamento : root.hojeBr(); dataPagamentoParcela.forceActiveFocus(); dataPagamentoParcela.selectAll() }
        onAccepted: {
            var dataIso = root.isoDataValida(dataPagamentoParcela.text)
            if (!dataIso) {
                erroDataPagamento.text = "Informe uma data válida no formato dd/mm/aaaa."
                Qt.callLater(function() { pagamentoParcela.open(); dataPagamentoParcela.forceActiveFocus(); dataPagamentoParcela.selectAll() })
                return
            }
            var dataDigitada = dataPagamentoParcela.text
            if (!backend.pagarParcelaCentral(root.parcelaSelecionada, dataIso)) {
                Qt.callLater(function() {
                    pagamentoParcela.open()
                    dataPagamentoParcela.text = dataDigitada
                    dataPagamentoParcela.forceActiveFocus()
                    dataPagamentoParcela.selectAll()
                })
            }
        }
    }

    ResponsiveDialog {
        id: confirmarReabrirParcela
        preferredWidth: 440
        title: "Reabrir parcela"
        standardButtons: Dialog.Yes | Dialog.No
        contentItem: Text { text: "Reabrir a " + root.parcelaNumero + "ª parcela?\nA data de pagamento será removida."; color: backend.cores.text; wrapMode: Text.WordWrap }
        onAccepted: backend.reabrirParcelaCentral(root.parcelaSelecionada)
    }

    ResponsiveDialog {
        id: confirmarExcluirParcela
        objectName: "confirmarExcluirParcelaDialog"
        property var parcelaConfirmada: ({})
        preferredWidth: 430
        title: "Excluir parcela"
        standardButtons: Dialog.Yes | Dialog.No
        onAboutToShow: parcelaConfirmada = {id: root.parcelaAtual.id, numero: root.parcelaAtual.numero, estado: root.parcelaAtual.estadoExclusao}
        contentItem: Text { text: "Excluir a " + (confirmarExcluirParcela.parcelaConfirmada.numero || "") + "ª parcela?\nOs dados originais serão preservados no histórico."; color: backend.cores.text; wrapMode: Text.WordWrap }
        onAccepted: {
            if (backend.excluirParcelaCentral(parcelaConfirmada.id || 0, parcelaConfirmada.estado || ""))
                root.parcelaSelecionada = 0
        }
    }

    ResponsiveDialog {
        id: inicioAtraso
        preferredWidth: 430
        title: "Início do atraso"
        standardButtons: Dialog.Save | Dialog.Cancel
        contentItem: ColumnLayout {
            Text { text: "Informe uma data dentro do mês inicial do atraso:"; color: backend.cores.muted }
            TextField { id: dataInicioAtraso; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; color: backend.cores.text }
        }
        onOpened: dataInicioAtraso.text = root.dataBr(backend.centralCliente.atrasoInicio || "")
        onAccepted: {
            var dataDigitada = dataInicioAtraso.text
            if (!backend.definirInicioAtrasoCentral(root.isoDataValida(dataDigitada))) {
                Qt.callLater(function() {
                    inicioAtraso.open()
                    dataInicioAtraso.text = dataDigitada
                    dataInicioAtraso.forceActiveFocus()
                    dataInicioAtraso.selectAll()
                })
            }
        }
    }

    DialogEnterHandler {
        dialogs: [confirmarCobranca, confirmarExcluirCobranca, acompanhamento, novaPromessa, editarCadastro, excluirCliente, carta, spc, negociacao, editarParcela, pagamentoParcela, confirmarReabrirParcela, confirmarExcluirParcela, inicioAtraso, detalhesWhatsApp, previaCobrancaParcela, confirmarEnvioParcela]
        actions: [
            null,
            null,
            function() { root.salvarAcompanhamento() },
            function() { root.salvarNovaPromessa() },
            null,
            null,
            null,
            null,
            function() { root.salvarNegociacao() }
        ]
    }

    Shortcut { objectName: "novaPromessaShortcut"; sequence: "Alt+P"; enabled: root.opened && !root.subdialogoAberto; onActivated: root.abrirNovaPromessa() }
    Shortcut { sequence: "Alt+C"; enabled: root.opened && !root.subdialogoAberto; onActivated: carta.open() }
    Shortcut { sequence: "Alt+S"; enabled: root.opened && !root.subdialogoAberto; onActivated: spc.open() }
    Shortcut { sequence: "Alt+R"; enabled: root.opened && !root.subdialogoAberto && !root.negociacaoArquivada; onActivated: negociacao.open() }
    Shortcut { sequence: "Alt+E"; enabled: root.opened && !root.subdialogoAberto; onActivated: editarCadastro.open() }
    Shortcut { sequence: "Ctrl+PgUp"; enabled: root.opened && !root.subdialogoAberto; onActivated: root.aba = (root.aba + 4) % 5 }
    Shortcut { sequence: "Ctrl+PgDown"; enabled: root.opened && !root.subdialogoAberto; onActivated: root.aba = (root.aba + 1) % 5 }
    Shortcut { sequence: "Insert"; enabled: root.opened && (root.aba === 3 || root.aba === 4) && !root.subdialogoAberto; onActivated: { if (root.aba === 3) root.abrirNovaPromessa(); else root.novaParcela() } }
    Shortcut { sequence: "Delete"; enabled: root.opened && root.aba === 4 && root.parcelaSelecionada > 0 && !root.subdialogoAberto && !root.negociacaoArquivada && root.parcelaStatus !== "paga"; onActivated: confirmarExcluirParcela.open() }

    Connections {
        target: backend
        function onCentralRecarregando() {
            if (!root.recarregandoParcelas) root.parcelaAntesRecarga = root.parcelaSelecionada
            root.recarregandoParcelas = true
        }
        function onCentralAlterada() {
            Qt.callLater(function() {
                var selecionada = root.recarregandoParcelas ? root.parcelaAntesRecarga : root.parcelaSelecionada
                var indice = backend.centralParcelas.findIndex(function(p) { return p.id === selecionada })
                if (indice < 0 && backend.centralParcelas.length) indice = 0
                listaParcelas.currentIndex = indice
                root.selecionarParcelaPorIndice(indice)
                root.recarregandoParcelas = false
            })
        }
        function onCentralVisibilidadeAlterada() {
            if (backend.centralAberta && !root.opened) root.open()
            else if (!backend.centralAberta && root.opened) root.close()
        }
    }

    onClosed: if (backend.centralAberta) backend.fecharCentralAcoes()

    function selecionarParcelaPorIndice(index) {
        if (index < 0 || index >= backend.centralParcelas.length) {
            root.parcelaSelecionada = 0
            return
        }
        var item = backend.centralParcelas[index]
        root.parcelaSelecionada = item.id
        root.parcelaNumero = item.numero
        root.parcelaValor = String(item.valorNumero).replace(".", ",")
        root.parcelaVencimento = item.vencimento
        root.parcelaStatus = item.status
        root.parcelaPagamento = item.pagamento
    }
    function selecionarPromessaPorIndice(index) {
        if (index < 0 || index >= backend.centralPromessas.length) {
            root.promessaSelecionada = 0
            root.promessaStatus = ""
            return
        }
        var item = backend.centralPromessas[index]
        root.promessaSelecionada = item.id
        root.promessaStatus = item.status
    }
    function abrirAcompanhamento() {
        acompanhamento.open()
    }
    function salvarAcompanhamento() {
        var prometeu = resultadoContato.currentText === "Prometeu pagamento"
        var dataIso = prometeu ? root.isoDataValida(dataAcompanhamento.text) : ""
        if (prometeu && !dataIso) {
            erroDataAcompanhamento.text = "Informe uma data válida no formato dd/mm/aaaa."
            dataAcompanhamento.forceActiveFocus()
            dataAcompanhamento.selectAll()
            return
        }
        erroDataAcompanhamento.text = ""
        var resultado = resultadoContato.currentIndex > 0 ? resultadoContato.currentText : ""
        if (backend.salvarAcompanhamentoCentral(dataIso, resultado, observacaoAcompanhamento.text, prometeu ? valorPrometido.text : "")) {
            acompanhamento.close()
        }
    }
    function abrirNovaPromessa() {
        novaPromessa.open()
    }
    function salvarNovaPromessa() {
        var dataIso = root.isoDataValida(dataNovaPromessa.text)
        if (!dataIso) {
            erroNovaPromessa.text = "Informe uma data válida no formato dd/mm/aaaa."
            dataNovaPromessa.forceActiveFocus()
            dataNovaPromessa.selectAll()
            return
        }
        erroNovaPromessa.text = ""
        if (backend.salvarPromessaCentral(dataIso, valorNovaPromessa.text, observacaoNovaPromessa.text)) {
            novaPromessa.close()
            root.aba = 3
        }
    }
    function salvarNegociacao() {
        if (backend.salvarNegociacaoCentral(
                    valorNegociacao.text,
                    quantidadeNegociacao.value,
                    root.isoDataValida(vencimentoNegociacao.text),
                    root.isoDataValida(dataNegociacao.text))) {
            negociacao.close()
            root.aba = 4
        }
    }
    function resumoLembreteParcela() {
        var campos = root.lembreteParcela.campos
        return campos ? "Parcela nº " + campos.numero_parcela + " · " + campos.valor_parcela
            + " · Vencimento: " + campos.vencimento + " · Acordo: " + campos.data_negociacao : ""
    }
    function prepararLembreteParcela() {
        if (root.subdialogoAberto) return
        root.selecionarParcelaPorIndice(listaParcelas.currentIndex)
        var dados = backend.prepararCobrancaParcelaCentral(root.parcelaSelecionada)
        if (!dados.ok) return
        root.lembreteParcela = dados
        textoCobrancaParcela.text = dados.mensagem
        telefoneCobrancaParcela.currentIndex = 0
        previaCobrancaParcela.open()
    }
    function reaplicarLembreteParcela() {
        if (!root.lembreteParcela.parcela) return
        var telefone = telefoneCobrancaParcela.currentText
        var dados = backend.prepararCobrancaParcelaCentral(root.lembreteParcela.parcela.id)
        if (!dados.ok) return
        root.lembreteParcela = dados
        textoCobrancaParcela.text = dados.mensagem
        telefoneCobrancaParcela.currentIndex = Math.max(0, dados.telefones.indexOf(telefone))
    }
    function novaParcela() {
        if (root.negociacaoArquivada || !Object.keys(backend.centralNegociacao).length) return
        root.parcelaSelecionada = 0
        root.parcelaNumero = backend.centralParcelas.reduce(function(maior, p) { return Math.max(maior, p.numero) }, 0) + 1
        root.parcelaValor = ""
        root.parcelaVencimento = root.hojeBr()
        root.parcelaStatus = "aberta"
        root.parcelaPagamento = "—"
        editarParcela.open()
    }
    function alternarPagamentoParcela() {
        if (root.negociacaoArquivada || root.parcelaSelecionada <= 0 || root.dialogoParcelaAberto) return
        if (root.parcelaStatus === "paga") confirmarReabrirParcela.open()
        else pagamentoParcela.open()
    }
    function dataBr(iso) {
        var texto = String(iso || "")
        if (texto.length < 10) return texto
        return texto.slice(8,10) + "/" + texto.slice(5,7) + "/" + texto.slice(0,4)
    }
    function etapaTexto(etapa) {
        return ({cobranca:"Cobrança", carta_enviada:"Carta enviada", spc:"SPC / Advocacia", negociacao:"Negociação"})[etapa] || "Cobrança"
    }
    function hojeBr() {
        var d = new Date()
        var dia = String(d.getDate()).padStart(2, "0")
        var mes = String(d.getMonth() + 1).padStart(2, "0")
        return dia + "/" + mes + "/" + d.getFullYear()
    }
    function isoDataValida(texto) {
        var p = String(texto || "").trim().split("/")
        if (p.length !== 3 || p[0].length !== 2 || p[1].length !== 2 || p[2].length !== 4) return ""
        var dia = Number(p[0]), mes = Number(p[1]), ano = Number(p[2])
        var data = new Date(ano, mes - 1, dia)
        if (data.getFullYear() !== ano || data.getMonth() !== mes - 1 || data.getDate() !== dia) return ""
        return p[2] + "-" + p[1] + "-" + p[0]
    }
    function colunaCentral(larguraTabela, desejada, proporcao, minimo) {
        return Math.min(desejada, Math.max(minimo, larguraTabela * proporcao))
    }
}
