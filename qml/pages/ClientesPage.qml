import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Item {
    id: root
    objectName: "clientesPage"
    implicitWidth: 0
    implicitHeight: 0
    property bool temCliente: Object.keys(backend.clienteSelecionado).length > 0
    property int larguraNome: backend.larguraColuna("clientes_nome", 300)
    property int larguraCodigo: backend.larguraColuna("clientes_codigo", 100)
    property int larguraCidade: backend.larguraColuna("clientes_cidade", 190)
    readonly property real larguraTabelaBase: larguraNome + larguraCodigo + larguraCidade + 16
    readonly property real escalaTabela: Math.min(1, Math.max(0.62, (width - (temCliente && width >= 780 ? 390 : 20)) / Math.max(1, larguraTabelaBase)))
    property string ordem: "nome"
    property bool ascendente: true
    property var clientesOrdenados: {
        var dados=backend.clientes.slice()
        dados.sort(function(a,b){var av=String(a[root.ordem]||"").toLocaleLowerCase(),bv=String(b[root.ordem]||"").toLocaleLowerCase();return av===bv?0:(av<bv?(root.ascendente?-1:1):(root.ascendente?1:-1))})
        return dados
    }
    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
    Component.onCompleted: if (visible) Qt.callLater(root.focarTabela)

    GridLayout {
        anchors.fill: parent
        rowSpacing: 12
        columnSpacing: 12
        columns: root.temCliente && root.width < 780 ? 1 : 2

        Rectangle {
            Layout.fillHeight: true
            Layout.fillWidth: true
            Layout.preferredWidth: 620
            Layout.minimumWidth: 0
            radius: Math.round(15 * backend.escalaCantos); color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: busca
                        Layout.fillWidth: true
                        placeholderText: "Buscar por nome ou código..."
                        color: backend.cores.text; placeholderTextColor: backend.cores.muted
                        leftPadding: 13; selectByMouse: true
                        background: Rectangle { radius: Math.round(10 * backend.escalaCantos); color: backend.cores.field; border.width: busca.activeFocus ? 2 : 1; border.color: busca.activeFocus ? backend.cores.accent : backend.cores.border }
                        onTextChanged: atrasoPesquisa.restart()
                    }
                    Rectangle {
                        implicitWidth: totalClientesTexto.implicitWidth + 22
                        implicitHeight: 34
                        radius: Math.round(9 * backend.escalaCantos)
                        color: backend.cores.surface2
                        border.width: 1
                        border.color: backend.cores.border
                        Text {
                            id: totalClientesTexto
                            anchors.centerIn: parent
                            text: (backend.metricas.totalClientes || 0) + " cadastrados"
                            color: backend.cores.muted
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                        }
                        ToolTip.visible: totalClientesHover.hovered
                        ToolTip.text: "Total de clientes cadastrados"
                        HoverHandler { id: totalClientesHover }
                    }
                }
                Timer { id: atrasoPesquisa; interval: 180; onTriggered: backend.buscarClientes(busca.text) }
                Row {
                    Layout.fillWidth: true; height: 32; spacing: 8
                    TableHeaderCell { label: "CLIENTE"; settingsKey: "clientes_nome"; columnWidth: root.coluna(root.larguraNome); sorted: root.ordem==="nome"; ascending: root.ascendente; onResized: value=>root.larguraNome=value; onSortRequested: root.trocarOrdem("nome") }
                    TableHeaderCell { label: "CÓDIGO"; settingsKey: "clientes_codigo"; columnWidth: root.coluna(root.larguraCodigo); sorted: root.ordem==="codigo"; ascending: root.ascendente; onResized: value=>root.larguraCodigo=value; onSortRequested: root.trocarOrdem("codigo") }
                    TableHeaderCell { label: "CIDADE"; settingsKey: "clientes_cidade"; columnWidth: root.coluna(root.larguraCidade); sorted: root.ordem==="cidade"; ascending: root.ascendente; onResized: value=>root.larguraCidade=value; onSortRequested: root.trocarOrdem("cidade") }
                }
                ListView {
                    id: lista
                    objectName: "cadastroClientesView"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: root.clientesOrdenados; clip: true; spacing: 3; focus: visible
                    keyNavigationEnabled: true
                    onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                    onVisibleChanged: if (visible) Qt.callLater(root.focarTabela)
                    Keys.onReturnPressed: if (currentItem) backend.selecionarCliente(currentItem.clienteId)
                    Keys.onEnterPressed: if (currentItem) backend.selecionarCliente(currentItem.clienteId)
                    delegate: Rectangle {
                        id: linhaCadastro
                        required property var modelData
                        required property int index
                        property int clienteId: modelData.id
                        readonly property bool selecionada: lista.currentIndex === index
                        readonly property string textoSelecionado: selecionada ? backend.cores.onRowSelected : ""
                        width: lista.width; height: backend.alturaLinha; radius: Math.round(9 * backend.escalaCantos)
                        color: selecionada ? backend.cores.rowSelected : mouse.containsMouse ? backend.cores.surface2
                            : index % 2 ? backend.cores.rowAlternate : "transparent"
                        border.width: selecionada ? 1 : 0; border.color: backend.cores.accent
                        Row {
                            z: 1
                            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                            Row {
                                width: root.coluna(root.larguraNome)
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 4
                                StatusIndicators {
                                    id: flagTelefone
                                    objectName: "indicadorTelefoneCadastro"
                                    visible: modelData.somenteTelefoneFixo
                                    anchors.verticalCenter: parent.verticalCenter
                                    cliente: ({somenteTelefoneFixo: modelData.somenteTelefoneFixo})
                                }
                                Text { width: Math.max(0, parent.width - (flagTelefone.visible ? flagTelefone.width + parent.spacing : 0)); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: linhaCadastro.textoSelecionado || backend.cores.text; font.pixelSize: 12; font.weight: Font.DemiBold; elide: Text.ElideRight }
                            }
                            Text { width: root.coluna(root.larguraCodigo); anchors.verticalCenter: parent.verticalCenter; text: modelData.codigo; color: linhaCadastro.textoSelecionado || backend.cores.text; font.pixelSize: 11 }
                            Text { width: root.coluna(root.larguraCidade); anchors.verticalCenter: parent.verticalCenter; text: modelData.cidade; color: linhaCadastro.textoSelecionado || backend.cores.muted; font.pixelSize: 11; elide: Text.ElideRight }
                        }
                        MouseArea {
                            id: mouse
                            objectName: "selecionarCadastro_" + modelData.id
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                lista.currentIndex = index
                                backend.selecionarCliente(modelData.id)
                            }
                            onDoubleClicked: backend.selecionarCliente(modelData.id)
                        }
                    }
                    ScrollBar.vertical: ScrollBar { }
                }
            }
        }

        Rectangle {
            Layout.fillHeight: true
            Layout.fillWidth: root.width < 780
            Layout.preferredWidth: root.temCliente ? 360 : 0
            Layout.minimumWidth: 0
            visible: root.temCliente
            radius: Math.round(15 * backend.escalaCantos); color: backend.cores.surface; border.width: 1; border.color: backend.cores.border
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; text: "Cliente selecionado"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                    ModernButton { text: "×"; onClicked: backend.fecharCliente() }
                }
                Text { Layout.fillWidth: true; text: backend.clienteSelecionado.nome || ""; color: backend.cores.text; font.pixelSize: 18; font.weight: Font.Bold; wrapMode: Text.WordWrap }
                Text { text: "Código: " + (backend.clienteSelecionado.codigo || "—"); color: backend.cores.muted; font.pixelSize: 12 }
                Text { text: "Cidade: " + (backend.clienteSelecionado.cidade || "—"); color: backend.cores.muted; font.pixelSize: 12 }
                Text { text: "Telefones: " + ((backend.clienteSelecionado.telefones || []).join("  ·  ") || "—"); color: backend.cores.muted; font.pixelSize: 12 }
                Rectangle { Layout.fillWidth: true; height: 1; color: backend.cores.border }
                Text { text: "VÍNCULOS E LISTAGENS"; color: backend.cores.muted; font.pixelSize: 10; font.weight: Font.Bold }
                ModernButton {
                    objectName: "abrirCentralCadastroButton"
                    Layout.fillWidth: true
                    text: "Central do Cliente"
                    enabled: root.temCliente && vinculos.currentItem !== null
                    onClicked: backend.abrirCentralAcoes(vinculos.currentItem.vinculoId)
                    ToolTip.visible: hovered
                    ToolTip.text: "Abrir a Central na listagem selecionada abaixo"
                }
                Text {
                    Layout.fillWidth: true
                    visible: root.temCliente && vinculos.count === 0
                    text: "Este cliente ainda não possui vínculo com uma listagem."
                    color: backend.cores.muted
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
                ListView {
                    id: vinculos
                    objectName: "vinculosCadastroView"
                    Layout.fillWidth: true; Layout.fillHeight: true; spacing: 6; clip: true
                    model: backend.vinculosCliente
                    onModelChanged: currentIndex = count > 0 ? 0 : -1
                    focus: visible
                    keyNavigationEnabled: true
                    onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
                    Keys.onReturnPressed: if (currentItem) backend.abrirCentralAcoes(currentItem.vinculoId)
                    Keys.onEnterPressed: if (currentItem) backend.abrirCentralAcoes(currentItem.vinculoId)
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        property int vinculoId: modelData.vinculoId
                        width: vinculos.width; height: 68; radius: Math.round(10 * backend.escalaCantos)
                        color: vinculos.currentIndex === index || hover.containsMouse ? backend.cores.selected : backend.cores.surface2
                        border.width: 1; border.color: vinculos.currentIndex === index ? backend.cores.accent : backend.cores.border
                        Column { anchors.fill: parent; anchors.margins: 10; spacing: 3
                            Text { width: parent.width; text: modelData.listagem; color: backend.cores.text; font.pixelSize: 12; font.weight: Font.DemiBold; elide: Text.ElideRight }
                            Text { text: modelData.referencia + "  ·  " + modelData.etapa + "  ·  " + modelData.status; color: backend.cores.muted; font.pixelSize: 10 }
                        }
                        MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vinculos.currentIndex = index; onDoubleClicked: backend.abrirCentralAcoes(modelData.vinculoId) }
                        ToolTip.visible: hover.containsMouse; ToolTip.text: "Duplo clique ou Enter para abrir a Central do Cliente"
                    }
                }
            }
        }
    }
    Shortcut { sequence: "Ctrl+F"; enabled: root.visible && !backend.centralAberta; onActivated: busca.forceActiveFocus() }
    Shortcut { sequence: "Escape"; enabled: root.visible && !backend.centralAberta && root.temCliente; onActivated: backend.fecharCliente() }
    function focarTabela() {
        if (!visible) return
        if (lista.count > 0 && lista.currentIndex < 0) lista.currentIndex = 0
        lista.forceActiveFocus()
    }
    function coluna(valor) {
        var minimo = root.width < 520 ? 40 : root.width < 760 ? 48 : 54
        return Math.max(minimo, Math.round(valor * root.escalaTabela))
    }
    function trocarOrdem(chave) { if (ordem===chave) ascendente=!ascendente; else { ordem=chave; ascendente=true } }
}
