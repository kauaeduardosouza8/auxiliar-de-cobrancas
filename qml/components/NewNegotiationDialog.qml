import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ResponsiveDialog {
    id: root
    title: "Nova negociação"
    preferredWidth: 720
    preferredHeight: 560
    standardButtons: Dialog.NoButton
    property int etapa: 0
    property int clienteId: 0
    property int vinculoId: 0
    property var resultados: []
    property var contexto: ({})
    property string erro: ""
    signal criada(int vinculo)

    function avancar() {
        erro = ""
        if (etapa === 0 && clienteId > 0) {
            contexto = backend.prepararNovaNegociacao(clienteId)
            vinculoId = 0
            etapa = 1
        } else if (etapa === 1 && vinculoId > 0) {
            etapa = 2
            valor.forceActiveFocus()
        }
    }
    function isoData(texto) {
        var partes = texto.trim().split("/")
        if (partes.length !== 3 || partes[2].length !== 4) return ""
        var dia = Number(partes[0]), mes = Number(partes[1]), ano = Number(partes[2])
        var data = new Date(ano, mes - 1, dia)
        if (data.getFullYear() !== ano || data.getMonth() !== mes - 1 || data.getDate() !== dia) return ""
        return Qt.formatDateTime(data, "yyyy-MM-dd")
    }
    function salvar() {
        if (etapa !== 2 || clienteId <= 0 || vinculoId <= 0) return
        var data = isoData(dataAcordo.text), vencimentoIso = isoData(vencimento.text)
        if (!data || !vencimentoIso) { erro = "Informe datas válidas no formato dd/mm/aaaa."; return }
        var resultado = backend.criarNegociacaoOperacional(clienteId, vinculoId, valor.text, quantidade.value, vencimentoIso, data)
        if (!resultado.ok) { erro = resultado.erro; return }
        criada(vinculoId)
        close()
    }
    onOpened: {
        etapa = 0; clienteId = 0; vinculoId = 0; contexto = ({}); erro = ""
        busca.clear()
        resultados = backend.buscarClientesNovaNegociacao("")
        valor.clear()
        quantidade.value = 1
        dataAcordo.text = Qt.formatDateTime(new Date(), "dd/MM/yyyy")
        vencimento.text = dataAcordo.text
        busca.forceActiveFocus()
    }
    background: Rectangle { radius: Math.round(12 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
    footer: DialogButtonBox {
        Button { objectName: "newNegotiationBack"; text: "Voltar"; visible: root.etapa > 0; onClicked: { root.etapa--; root.erro = "" } }
        Button { objectName: "newNegotiationCancel"; text: "Cancelar"; onClicked: root.close() }
        Button { objectName: "newNegotiationNext"; text: "Avançar"; visible: root.etapa < 2; enabled: root.etapa === 0 ? root.clienteId > 0 : root.vinculoId > 0; onClicked: root.avancar() }
        Button { objectName: "newNegotiationSave"; text: "Criar negociação"; visible: root.etapa === 2; onClicked: root.salvar() }
    }
    contentItem: ColumnLayout {
        spacing: 10
        Text { Layout.fillWidth: true; text: ["1 de 3 · Selecionar cliente", "2 de 3 · Conferir listagens", "3 de 3 · Dados da negociação"][root.etapa]; color: backend.cores.accent; font.pixelSize: 16; font.weight: Font.DemiBold }
        Text { Layout.fillWidth: true; visible: root.etapa > 0; text: root.contexto.nome || ""; color: backend.cores.text; font.weight: Font.DemiBold; elide: Text.ElideRight }
        Text { Layout.fillWidth: true; visible: root.erro.length > 0; text: root.erro; color: backend.cores.danger; wrapMode: Text.WordWrap }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.etapa
            ColumnLayout {
                TextField {
                    id: busca
                    objectName: "newNegotiationSearch"
                    Layout.fillWidth: true
                    placeholderText: "Pesquisar por nome, código ou CPF..."
                    onTextChanged: { root.resultados = backend.buscarClientesNovaNegociacao(text); root.clienteId = 0 }
                    onAccepted: clientes.forceActiveFocus()
                }
                ListView {
                    id: clientes
                    objectName: "newNegotiationClients"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: root.resultados
                    keyNavigationEnabled: true
                    Keys.onReturnPressed: if (currentIndex >= 0) { root.clienteId = root.resultados[currentIndex].id; root.avancar() }
                    delegate: ItemDelegate {
                        required property var modelData
                        required property int index
                        width: clientes.width
                        text: modelData.nome + "\nCódigo: " + modelData.codigo + "  ·  CPF: " + modelData.cpf
                        highlighted: root.clienteId === modelData.id
                        onClicked: { clientes.currentIndex = index; root.clienteId = modelData.id }
                    }
                    ScrollBar.vertical: ScrollBar {}
                }
                Text { visible: root.resultados.length === 0; text: "Nenhum cliente encontrado."; color: backend.cores.muted }
            }
            ColumnLayout {
                Text { Layout.fillWidth: true; text: root.contexto.erro || "Selecione a listagem de referência do acordo. As demais presenças do cliente serão mantidas."; color: root.contexto.erro ? backend.cores.danger : backend.cores.muted; wrapMode: Text.WordWrap }
                ListView {
                    id: listagens
                    objectName: "newNegotiationListings"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: root.contexto.listagens || []
                    keyNavigationEnabled: true
                    Keys.onReturnPressed: if (currentIndex >= 0 && model[currentIndex].elegivel) { root.vinculoId = model[currentIndex].vinculoId; root.avancar() }
                    delegate: RadioDelegate {
                        required property var modelData
                        required property int index
                        width: listagens.width
                        enabled: modelData.elegivel
                        checked: root.vinculoId === modelData.vinculoId
                        text: modelData.nome + "  ·  " + modelData.referencia + "\n" + modelData.situacao
                        onClicked: { listagens.currentIndex = index; root.vinculoId = modelData.vinculoId }
                    }
                    ScrollBar.vertical: ScrollBar {}
                }
            }
            ScrollView {
                id: dadosScroll
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: dadosScroll.availableWidth
                    spacing: 12
                    Text {
                        Layout.fillWidth: true
                        text: "Listagem: " + (root.contexto.listagens || []).filter(function(item) { return item.vinculoId === root.vinculoId }).map(function(item) { return item.nome + " · " + item.referencia }).join("")
                        color: backend.cores.muted
                        wrapMode: Text.WordWrap
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 12
                        rowSpacing: 12
                        Text { text: "Valor total (R$)"; color: backend.cores.text }
                        TextField { id: valor; objectName: "newNegotiationAmount"; Layout.fillWidth: true; placeholderText: "0,00"; selectByMouse: true }
                        Text { text: "Quantidade de parcelas"; color: backend.cores.text }
                        SpinBox { id: quantidade; objectName: "newNegotiationCount"; from: 1; to: 999; editable: true }
                        Text { text: "Data da negociação"; color: backend.cores.text }
                        TextField { id: dataAcordo; objectName: "newNegotiationDate"; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; inputMask: "00/00/0000;_" }
                        Text { text: "Primeiro vencimento"; color: backend.cores.text }
                        TextField { id: vencimento; objectName: "newNegotiationDueDate"; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa"; inputMask: "00/00/0000;_" }
                    }
                    Text { Layout.fillWidth: true; text: "As parcelas serão geradas mensalmente. Após salvar, abra o acordo na aba Negociações para acompanhar e ajustar as parcelas."; color: backend.cores.muted; wrapMode: Text.WordWrap }
                }
            }
        }
    }
}
