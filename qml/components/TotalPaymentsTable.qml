import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var rows: []
    property bool shortcutsEnabled: true
    property int selectedClientId: 0
    property string hoje: Qt.formatDate(new Date(), "yyyy-MM-dd")
    signal openClient(int vinculoId)
    signal requestRelease(var cliente)
    readonly property var filteredRows: rows.filter(function(item) {
        var termo = normalizar(busca.text)
        var texto = item.nome + " " + item.codigo + " " + item.listagens.map(function(l) { return l.nome + " " + l.referencia }).join(" ")
        return (!termo || normalizar(texto).indexOf(termo) >= 0)
            && (periodo.currentIndex === 0 || item.confirmadoIso.slice(0, 10) === hoje)
    })
    onFilteredRowsChanged: Qt.callLater(restoreSelection)
    onVisibleChanged: if (visible) { hoje = Qt.formatDate(new Date(), "yyyy-MM-dd"); Qt.callLater(forceTableFocus) }
    Timer { interval: 60000; repeat: true; running: root.visible; onTriggered: root.hoje = Qt.formatDate(new Date(), "yyyy-MM-dd") }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: busca
                objectName: "buscaPagamentosTotais"
                Layout.fillWidth: true; Layout.minimumWidth: 100
                placeholderText: "Pesquisar cliente, código ou listagem"
                color: backend.cores.text; placeholderTextColor: backend.cores.muted
                leftPadding: 12
                background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.field; border.width: busca.activeFocus ? 2 : 1; border.color: busca.activeFocus ? backend.cores.accent : backend.cores.border }
                selectByMouse: true
                Accessible.name: placeholderText
            }
            ComboBox {
                id: periodo
                objectName: "periodoPagamentosTotais"
                Layout.preferredWidth: 185
                model: ["Todos os pendentes", "Confirmados hoje"]
                contentItem: Text { leftPadding: 10; rightPadding: 26; text: periodo.displayText; verticalAlignment: Text.AlignVCenter; color: backend.cores.text; font.pixelSize: 12; elide: Text.ElideRight }
                background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.field; border.width: 1; border.color: periodo.activeFocus ? backend.cores.accent : backend.cores.border }
                indicator: Canvas {
                    x: periodo.width - 22; width: 10; height: 6
                    anchors.verticalCenter: parent.verticalCenter
                    property color arrowColor: backend.cores.text
                    onArrowColorChanged: requestPaint()
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        ctx.fillStyle = arrowColor
                        ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(width, 0)
                        ctx.lineTo(width / 2, height); ctx.closePath(); ctx.fill()
                    }
                }
                delegate: ItemDelegate {
                    required property string modelData
                    required property int index
                    width: periodo.width
                    highlighted: periodo.highlightedIndex === index
                    contentItem: Text { text: modelData; color: backend.cores.text; font.pixelSize: 12 }
                    background: Rectangle { color: parent.highlighted ? backend.cores.selected : backend.cores.surface }
                }
                Accessible.name: "Data da última confirmação total do cliente"
                ToolTip.visible: hovered
                ToolTip.text: "Filtrar pela data da última confirmação total entre as listagens do cliente"
            }
        }
        Text {
            Layout.fillWidth: true
            text: root.filteredRows.length + " cliente(s) · Confirmações desde " + backend.pagamentosTotaisInicio + ". Marque como liberado após concluir o desbloqueio no sistema."
            color: backend.cores.muted; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
        Flickable {
            id: area
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; contentWidth: Math.max(640, width); contentHeight: height
            flickableDirection: Flickable.HorizontalFlick; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.horizontal: ScrollBar { }
            ColumnLayout {
                width: area.contentWidth; height: area.height - (area.contentWidth > area.width ? 14 : 0)
                spacing: 4
                Row {
                    Layout.fillWidth: true; height: 28; spacing: 8
                    Text { width: area.contentWidth * 0.25; leftPadding: 6; text: "CLIENTE"; color: backend.cores.muted; font.pixelSize: 10; font.bold: true }
                    Text { width: 78; text: "CÓDIGO"; color: backend.cores.muted; font.pixelSize: 10; font.bold: true }
                    Text { width: area.contentWidth * 0.75 - 254; text: "LISTAGENS QUITADAS"; color: backend.cores.muted; font.pixelSize: 10; font.bold: true }
                    Text { width: 144; text: "CONFIRMADO EM"; color: backend.cores.muted; font.pixelSize: 10; font.bold: true }
                }
                ListView {
                    id: lista
                    objectName: "pagamentosTotaisView"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 4; model: root.filteredRows
                    keyNavigationEnabled: true
                    onCurrentIndexChanged: if (currentIndex >= 0 && currentIndex < root.filteredRows.length) root.selectedClientId = root.filteredRows[currentIndex].clienteId
                    Keys.onReturnPressed: root.abrirSelecionado()
                    Keys.onEnterPressed: root.abrirSelecionado()
                    delegate: Rectangle {
                        id: linha
                        required property var modelData
                        required property int index
                        objectName: "pagamentoTotalCliente_" + modelData.clienteId
                        width: lista.width
                        height: Math.max(backend.alturaLinha, detalhes.height + 12, nome.implicitHeight + 12)
                        radius: Math.round(8 * backend.escalaCantos)
                        color: lista.currentIndex === index ? backend.cores.selected : mouse.containsMouse ? backend.cores.surface2 : "transparent"
                        border.width: lista.currentIndex === index ? 1 : 0
                        border.color: backend.cores.accent
                        Row {
                            width: parent.width; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                            Text { id: nome; width: area.contentWidth * 0.25; leftPadding: 6; anchors.verticalCenter: parent.verticalCenter; text: linha.modelData.nome; color: backend.cores.text; font.pixelSize: 12; font.weight: Font.DemiBold; wrapMode: Text.Wrap }
                            Text { width: 78; anchors.verticalCenter: parent.verticalCenter; text: linha.modelData.codigo; color: backend.cores.text; font.pixelSize: 11; elide: Text.ElideRight }
                            Column {
                                id: detalhes
                                width: area.contentWidth * 0.75 - 102
                                Repeater {
                                    model: linha.modelData.listagens
                                    delegate: Row {
                                        required property var modelData
                                        spacing: 8; height: 30
                                        Text { width: area.contentWidth * 0.75 - 254; anchors.verticalCenter: parent.verticalCenter; text: modelData.nome + " · " + modelData.referencia; color: backend.cores.text; font.pixelSize: 11; elide: Text.ElideRight }
                                        Text { width: 144; anchors.verticalCenter: parent.verticalCenter; text: modelData.confirmadoEm; color: backend.cores.text; font.pixelSize: 11 }
                                    }
                                }
                            }
                        }
                        MouseArea {
                            id: mouse
                            anchors.fill: parent; hoverEnabled: true
                            onClicked: { lista.currentIndex = linha.index; lista.forceActiveFocus() }
                            onDoubleClicked: root.abrirSelecionado()
                        }
                        ToolTip.visible: mouse.containsMouse
                        ToolTip.delay: 650
                        ToolTip.text: modelData.nome + " · " + modelData.codigo + "\n" + modelData.listagens.map(function(l) { return l.nome + " (" + l.referencia + ") — " + l.confirmadoEm }).join("\n")
                    }
                    ScrollBar.vertical: ScrollBar { }
                    Text {
                        anchors.centerIn: parent; width: parent.width - 24
                        visible: lista.count === 0
                        text: root.rows.length ? "Nenhum cliente encontrado para os filtros selecionados." : "Nenhum cliente aguardando liberação no período deste controle."
                        color: backend.cores.muted; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            ModernButton {
                objectName: "abrirClientePagamentoTotal"
                text: "Abrir cliente"; enabled: lista.count > 0
                onClicked: root.abrirSelecionado()
                ToolTip.visible: hovered; ToolTip.text: "Abrir o cliente selecionado para conferência (Enter)"
            }
            ModernButton {
                objectName: "marcarCreditoLiberadoButton"
                text: "Marcar como liberado"
                enabled: lista.count > 0 && root.shortcutsEnabled && !backend.centralAberta
                fillColor: backend.cores.accent; borderColor: backend.cores.accent
                textColor: backend.cores.onAccent
                onClicked: root.solicitarLiberacao()
                ToolTip.visible: hovered
                ToolTip.text: "Informar que o crédito já foi liberado no sistema e guardar a conferência no histórico"
            }
        }
    }
    Shortcut { sequence: "Ctrl+F"; enabled: root.visible && root.shortcutsEnabled && !backend.centralAberta; onActivated: { busca.forceActiveFocus(); busca.selectAll() } }
    function normalizar(texto) { return String(texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim() }
    function restoreSelection() {
        var indice = root.filteredRows.findIndex(function(item) { return item.clienteId === root.selectedClientId })
        lista.currentIndex = indice >= 0 ? indice : (root.filteredRows.length ? 0 : -1)
        root.selectedClientId = lista.currentIndex >= 0 ? root.filteredRows[lista.currentIndex].clienteId : 0
    }
    function forceTableFocus() { if (visible) { restoreSelection(); lista.forceActiveFocus() } }
    function abrirSelecionado() {
        if (root.shortcutsEnabled && !backend.centralAberta && lista.currentIndex >= 0 && lista.currentIndex < root.filteredRows.length)
            root.openClient(root.filteredRows[lista.currentIndex].listagens[0].vinculoId)
    }
    function solicitarLiberacao() {
        if (root.shortcutsEnabled && !backend.centralAberta && lista.currentIndex >= 0 && lista.currentIndex < root.filteredRows.length)
            root.requestRelease(root.filteredRows[lista.currentIndex])
    }
}
