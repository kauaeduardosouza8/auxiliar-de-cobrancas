import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    implicitWidth: 0
    implicitHeight: 0
    property string filtro: ""
    readonly property real escalaTabela: Math.min(1, Math.max(0.6, width / 950))
    property var linhas: backend.atualizacoesRegistros.filter(function(item) { var t=root.filtro.toLocaleLowerCase(); return !t || (item.tipo+" "+item.nome+" "+item.listagem+" "+item.descricao).toLocaleLowerCase().indexOf(t)>=0 })
    onVisibleChanged: if (visible) {
        backend.carregarAtualizacoes(backend.atualizacoesData)
        Qt.callLater(root.focarTabela)
    }
    Component.onCompleted: if (visible) {
        backend.carregarAtualizacoes("")
        Qt.callLater(root.focarTabela)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        GridLayout {
            Layout.fillWidth: true
            columns: root.width >= 820 ? 4 : 2
            Text { text: "Data consultada:"; color: backend.cores.muted }
            TextField {
                id: dataConsulta
                Layout.preferredWidth: 150
                placeholderText: "dd/mm/aaaa"
                color: backend.cores.text
                background: Rectangle { radius: 9; color: backend.cores.surface; border.width: 1; border.color: backend.cores.border }
                onAccepted: backend.carregarAtualizacoes(root.isoData(text))
            }
            ModernButton { text: "Consultar"; onClicked: backend.carregarAtualizacoes(root.isoData(dataConsulta.text)) }
            Text { Layout.fillWidth: true; text: "Movimentações registradas em " + root.dataBr(backend.atualizacoesData); color: backend.cores.muted; horizontalAlignment: Text.AlignRight }
        }
        GridLayout {
            Layout.fillWidth: true
            columns: root.width >= 820 ? 3 : 1
            MetricCard { Layout.fillWidth: true; value: String(backend.atualizacoesMetricas.total || 0); label: "Atualizações"; helper: "Na data selecionada" }
            MetricCard { Layout.fillWidth: true; value: String(backend.atualizacoesMetricas.clientes || 0); label: "Clientes envolvidos"; helper: "Registros distintos" }
            MetricCard { Layout.fillWidth: true; value: String(backend.atualizacoesMetricas.tipos || 0); label: "Tipos de atividade"; helper: "Categorias registradas" }
        }
        TextField {
            id: busca
            Layout.fillWidth: true
            placeholderText: "Pesquisar por nome, tipo, listagem ou descrição..."
            color: backend.cores.text
            placeholderTextColor: backend.cores.muted
            background: Rectangle { radius: 10; color: backend.cores.surface; border.width: busca.activeFocus?2:1; border.color: busca.activeFocus?backend.cores.accent:backend.cores.border }
            onTextChanged: root.filtro=text
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; radius: 15; color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10
                Row { Layout.fillWidth: true; height: 32; spacing: 8
                    Text { width: root.coluna(80); text: "HORÁRIO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    Text { width: root.coluna(125); text: "TIPO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    Text { width: root.coluna(200); text: "NOME"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    Text { width: root.coluna(210); text: "LISTAGEM"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    Text { width: root.larguraDescricao(tabela.width); text: "DESCRIÇÃO"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                }
                ListView {
                    id: tabela; Layout.fillWidth: true; Layout.fillHeight: true; model: root.linhas; clip: true; spacing: 3
                    focus: visible
                    keyNavigationEnabled: true
                    onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: tabela.width; height: backend.alturaLinha; radius: 8
                        color: tabela.currentIndex === index ? backend.cores.selected : hover.containsMouse ? backend.cores.surface2 : "transparent"
                        border.width: tabela.currentIndex === index ? 1 : 0; border.color: backend.cores.accent
                        Row { anchors.fill: parent; anchors.leftMargin: 8; spacing: 8
                            Text { width: root.coluna(80); anchors.verticalCenter: parent.verticalCenter; text: modelData.horario; color: backend.cores.muted }
                            Text { width: root.coluna(125); anchors.verticalCenter: parent.verticalCenter; text: modelData.tipo; color: backend.cores.accent; font.weight: Font.DemiBold; elide: Text.ElideRight }
                            Text { width: root.coluna(200); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: backend.cores.text; elide: Text.ElideRight }
                            Text { width: root.coluna(210); anchors.verticalCenter: parent.verticalCenter; text: modelData.listagem; color: backend.cores.muted; elide: Text.ElideRight }
                            Text { width: root.larguraDescricao(tabela.width); anchors.verticalCenter: parent.verticalCenter; text: modelData.descricao; color: backend.cores.text; elide: Text.ElideRight }
                        }
                        MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; onClicked: tabela.currentIndex=index }
                    }
                }
                Text { visible: root.linhas.length===0; Layout.alignment: Qt.AlignHCenter; text: "Nenhuma atualização registrada na data selecionada."; color: backend.cores.muted }
            }
        }
    }
    Shortcut { sequence: "Ctrl+F"; enabled: root.visible && !backend.centralAberta; onActivated: busca.forceActiveFocus() }
    function focarTabela() {
        if (!visible) return
        if (tabela.count > 0 && tabela.currentIndex < 0) tabela.currentIndex = 0
        tabela.forceActiveFocus()
    }
    function coluna(valor) {
        var minimo = root.width < 520 ? 34 : root.width < 760 ? 42 : 48
        return Math.max(minimo, Math.round(valor * root.escalaTabela))
    }
    function larguraDescricao(largura) { return Math.max(root.width < 520 ? 56 : 90, largura - root.coluna(80) - root.coluna(125) - root.coluna(200) - root.coluna(210) - 40) }
    function isoData(texto) { var p=String(texto||"").trim().split("/"); return p.length===3?p[2]+"-"+p[1]+"-"+p[0]:"" }
    function dataBr(iso) { var t=String(iso||""); return t.length>=10?t.slice(8,10)+"/"+t.slice(5,7)+"/"+t.slice(0,4):t }
}
