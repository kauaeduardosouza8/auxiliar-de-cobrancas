import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Row {
    id: root
    property var cliente: ({})
    property double agora: Date.now()
    readonly property bool cobrancaRecenteEmOutraListagem: !!cliente.cobrancaOutraListagemIso
        && agora < Date.parse(cliente.cobrancaOutraListagemIso) + 7 * 24 * 60 * 60 * 1000
    spacing: 5

    function corFlag(nome) {
        return ({"verde":"#57c58a", "amarela":"#e5bd55", "laranja":"#ee9148", "vermelha":"#e25e68"})[nome] || backend.cores.muted
    }

    Repeater {
        model: {
            var itens=[]
            if (root.cobrancaRecenteEmOutraListagem) itens.push({
                chave:"cobranca_outra_listagem", simbolo:"⧉", cor:backend.cores.danger,
                dica:"Cobrança recente em outra listagem\n" + root.cliente.cobrancaOutraListagemNome
                    + " · " + root.cliente.cobrancaOutraListagemEm
            })
            if (root.cliente.flagCor) itens.push({chave:"flag", simbolo:"⚑", cor:root.corFlag(root.cliente.flagCor), dica:root.cliente.flagDescricao || "Flag de acompanhamento"})
            if (root.cliente.spc) itens.push({chave:"spc", simbolo:"◆", cor:"#d98b8b", dica:"SPC / Advocacia"})
            if (root.cliente.negociacao) itens.push({chave:"negociacao", simbolo:"●", cor:"#69c89c", dica:"Em negociação"})
            if (root.cliente.cartaEnviada) itens.push({chave:"carta", simbolo:"✉", cor:"#d9ad72", dica:"Carta enviada"})
            if (root.cliente.parcelaVencidaEmAberto) itens.push({
                chave:"parcela_negociacao_aberta", simbolo:"◷", cor:"#c68a2f",
                dica:(root.cliente.parcelasVencidasAbertas || 1) + " parcela(s) vencida(s) em aberto"
                    + (root.cliente.vencimentoAbertoMaisAntigo ? " · desde " + root.cliente.vencimentoAbertoMaisAntigo : "")
            })
            if (root.cliente.pagamentoDetectado) itens.push({chave:"pagamento_detectado", simbolo:"✓", cor:"#70a8ff", dica:"Pagamento aguardando conferência"})
            if (root.cliente.pagamentoParcial) itens.push({chave:"pagamento_parcial", simbolo:"◐", cor:"#c68a2f", dica:"Pagamento parcial"})
            if (root.cliente.alteracaoManual) itens.push({
                chave:"alteracao_manual", simbolo:"✎", cor:"#8faee8",
                dica:"Classificação alterada manualmente"
                    + (root.cliente.alteradoManualmenteEm ? " em " + root.cliente.alteradoManualmenteEm : "")
            })
            if (root.cliente.telefoneInvalido) itens.push({chave:"sem_numero", simbolo:"☎", cor:backend.cores.danger, dica:"Sem número"})
            if (root.cliente.semTelefone) itens.push({chave:"sem_telefone", simbolo:"☎", cor:"#e5a35b", dica:"Telefone não cadastrado"})
            if (root.cliente.somenteTelefoneFixo) itens.push({chave:"somente_fixo", simbolo:"☎", cor:"#a879d6", dica:"Somente telefone fixo cadastrado"})
            return itens
        }
        Item {
            required property var modelData
            objectName: "statusIndicatorIcon_" + modelData.chave
            readonly property bool tooltipAtivo: hover.hovered
            width: 20
            height: 24
            Text {
                anchors.centerIn: parent
                text: modelData.simbolo
                color: modelData.cor
                font.family: "Segoe UI Symbol"
                font.pixelSize: 15
                font.weight: Font.Bold
            }
            HoverHandler { id: hover }
            ToolTip.visible: hover.hovered
            ToolTip.delay: 200
            ToolTip.timeout: 3500
            ToolTip.text: modelData.dica
        }
    }
}
