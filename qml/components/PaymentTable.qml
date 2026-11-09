import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    implicitWidth: 0
    implicitHeight: 0
    property var rows: []
    property int selectedPaymentId: 0
    property int selectedVinculoId: 0
    property string selectedName: ""
    signal openClient(int vinculoId)
    signal classify(int pagamentoId, string name, string classification)
    property int gap: 8
    property int margin: 12
    property bool shortcutsEnabled: true
    property bool correctionMode: false
    property bool groupByListing: false
    property bool showOpenListings: false
    property int iconWidth: backend.larguraColuna("pagamentos_indicadores", 150)
    property int codeWidth: backend.larguraColuna("pagamentos_codigo", 95)
    property int cityWidth: backend.larguraColuna("pagamentos_cidade", 125)
    property int refWidth: backend.larguraColuna("pagamentos_listagem", 145)
    property int dateWidth: backend.larguraColuna("pagamentos_data", 155)
    property int openListingsWidth: backend.larguraColuna("pagamentos_listagens_abertas", 285)
    property real nameWidth: backend.larguraColuna("pagamentos_nome", 250)
    readonly property color corRecenteInicial: backend.temaEscuro ? "#172E29" : "#F4FBF8"
    readonly property color corRecenteFinal: backend.temaEscuro ? "#1D3D35" : "#DFF3EC"
    readonly property color corAntigaInicial: backend.temaEscuro ? "#402126" : "#FFF5F3"
    readonly property color corAntigaFinal: backend.temaEscuro ? "#612A32" : "#F7CBC7"
    readonly property real tableBaseWidth: iconWidth + nameWidth + codeWidth + cityWidth + refWidth + dateWidth
        + (showOpenListings ? openListingsWidth + gap : 0) + gap * 5 + margin * 2
    readonly property real tableScale: Math.min(1, Math.max(0.62, width / Math.max(1, tableBaseWidth)))
    property string ordem: groupByListing ? "listagemGrupo" : "nome"
    property bool ascendente: true
    property var rowsOrdenadas: {
        var dados = root.rows.slice()
        dados.sort(function(a, b) { return root.compararLinhas(a, b) })
        return dados
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8
        Row {
            Layout.fillWidth: true; Layout.leftMargin: root.margin; Layout.rightMargin: root.margin; height: 34; spacing: root.gap
            TableHeaderCell { label: "INDICADORES"; settingsKey: "pagamentos_indicadores"; columnWidth: root.column(root.iconWidth); sortable: false; onResized: value=>root.iconWidth=value }
            TableHeaderCell { label: "CLIENTE"; settingsKey: "pagamentos_nome"; columnWidth: root.column(root.nameWidth); sorted: root.ordem==="nome"; ascending: root.ascendente; onResized: value=>root.nameWidth=value; onSortRequested: root.trocarOrdem("nome") }
            TableHeaderCell { label: "CÓDIGO"; settingsKey: "pagamentos_codigo"; columnWidth: root.column(root.codeWidth); sorted: root.ordem==="codigo"; ascending: root.ascendente; onResized: value=>root.codeWidth=value; onSortRequested: root.trocarOrdem("codigo") }
            TableHeaderCell { label: "CIDADE"; settingsKey: "pagamentos_cidade"; columnWidth: root.column(root.cityWidth); sorted: root.ordem==="cidade"; ascending: root.ascendente; onResized: value=>root.cityWidth=value; onSortRequested: root.trocarOrdem("cidade") }
            TableHeaderCell { label: root.correctionMode ? "LISTAGEM MARCADA" : "LISTAGEM"; settingsKey: "pagamentos_listagem"; columnWidth: root.column(root.refWidth); sorted: root.ordem==="listagemGrupo"; ascending: root.ascendente; onResized: value=>root.refWidth=value; onSortRequested: root.trocarOrdem("listagemGrupo") }
            TableHeaderCell { visible: root.showOpenListings; label: "LISTAGENS EM ABERTO"; settingsKey: "pagamentos_listagens_abertas"; columnWidth: root.column(root.openListingsWidth); sortable: false; onResized: value=>root.openListingsWidth=value }
            TableHeaderCell { label: "DATA OU PERÍODO"; settingsKey: "pagamentos_data"; columnWidth: root.column(root.dateWidth); sorted: root.ordem==="detectadoIso"; ascending: root.ascendente; onResized: value=>root.dateWidth=value; onSortRequested: root.trocarOrdem("detectadoIso") }
        }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 3; model: root.rowsOrdenadas; focus: visible; keyNavigationEnabled: true
            section.property: root.groupByListing ? "listagemGrupo" : ""
            section.criteria: ViewSection.FullString
            section.delegate: Rectangle {
                required property string section
                width: list.width; height: root.groupByListing ? 28 : 0; visible: root.groupByListing
                radius: 7; color: backend.cores.surface2
                Text {
                    anchors.fill: parent; anchors.leftMargin: root.margin; anchors.rightMargin: root.margin
                    verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                    text: "LISTAGEM MARCADA  ·  " + parent.section
                    color: backend.cores.accent; font.pixelSize: 10; font.weight: Font.Bold
                }
            }
            onCountChanged: if (count > 0 && currentIndex < 0) currentIndex = 0
            onCurrentIndexChanged: root.selectRow(currentIndex)
            onVisibleChanged: if (visible) Qt.callLater(root.forceTableFocus)
            Keys.onReturnPressed: if (currentItem) root.openClient(currentItem.vinculoId)
            Keys.onEnterPressed: if (currentItem) root.openClient(currentItem.vinculoId)
            delegate: Rectangle {
                id: paymentRow
                required property var modelData
                required property int index
                property int pagamentoId: modelData.pagamentoId
                property int vinculoId: modelData.vinculoId
                property int idadeListagemDias: Number(modelData.idadeListagemDias || 0)
                readonly property real nivelAntiguidade: root.nivelAntiguidade(idadeListagemDias)
                readonly property bool selecionada: root.selectedPaymentId === pagamentoId
                readonly property color corInicial: corGradiente(0)
                readonly property color corFinal: corGradiente(1)
                objectName: "paymentRow_" + pagamentoId
                width: list.width; height: backend.alturaLinha; radius: 9
                color: "transparent"
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: paymentRow.corInicial }
                    GradientStop { position: 1.0; color: paymentRow.corFinal }
                }
                border.width: selecionada ? 1 : 0
                border.color: backend.cores.accent
                ToolTip.visible: hover.containsMouse
                ToolTip.delay: 650
                ToolTip.text: "Listagem com " + idadeListagemDias + " dia" + (idadeListagemDias === 1 ? "" : "s") + " de idade"
                    + (modelData.periodo ? "\nPeríodo do relatório: " + modelData.periodo : "")
                    + (modelData.arquivoPeriodo ? "\nArquivo: " + modelData.arquivoPeriodo : "")
                    + (root.correctionMode && modelData.ajusteAte ? "\nAjuste manual disponível até " + modelData.ajusteAte : "")
                Row {
                    anchors.fill: parent; anchors.leftMargin: root.margin; anchors.rightMargin: root.margin; spacing: root.gap
                    Item { width: root.column(root.iconWidth); height: parent.height; StatusIndicators { anchors.centerIn: parent; cliente: modelData } }
                    Text { width: root.column(root.nameWidth); anchors.verticalCenter: parent.verticalCenter; text: modelData.nome; color: backend.cores.text; font.pixelSize: 12; font.weight: Font.DemiBold; elide: Text.ElideRight }
                    Text { width: root.column(root.codeWidth); anchors.verticalCenter: parent.verticalCenter; text: modelData.codigo; color: backend.cores.text; font.pixelSize: 11 }
                    Text { width: root.column(root.cityWidth); anchors.verticalCenter: parent.verticalCenter; text: modelData.cidade; color: backend.cores.muted; font.pixelSize: 11; elide: Text.ElideRight }
                    Text { width: root.column(root.refWidth); anchors.verticalCenter: parent.verticalCenter; text: modelData.listagemExibicao; color: backend.cores.muted; font.pixelSize: 11; elide: Text.ElideRight }
                    Text {
                        visible: root.showOpenListings; width: root.column(root.openListingsWidth)
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.listagensAbertasDescricao
                        color: backend.cores.text; font.pixelSize: 10; elide: Text.ElideRight
                        ToolTip.visible: openListingsHover.hovered
                        ToolTip.text: modelData.listagensAbertasDescricao
                        HoverHandler { id: openListingsHover }
                    }
                    Text { width: root.column(root.dateWidth); anchors.verticalCenter: parent.verticalCenter; text: modelData.periodo || modelData.detectadoEm; color: backend.cores.accent; font.pixelSize: 11; font.weight: Font.DemiBold; elide: Text.ElideRight }
                }
                MouseArea {
                    id: hover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { list.currentIndex=index; root.selectedPaymentId=pagamentoId; root.selectedVinculoId=vinculoId; root.selectedName=modelData.nome }
                    onDoubleClicked: root.openClient(vinculoId)
                }
                function corGradiente(extremidade) {
                    var recente = extremidade ? root.corRecenteFinal : root.corRecenteInicial
                    var antiga = extremidade ? root.corAntigaFinal : root.corAntigaInicial
                    var base = root.misturarCores(recente, antiga, nivelAntiguidade)
                    if (selecionada) return root.misturarCores(base, backend.cores.selected, 0.38)
                    if (hover.containsMouse) return root.misturarCores(base, backend.cores.surface2, 0.24)
                    return base
                }
            }
            ScrollBar.vertical: ScrollBar { }
        }
        GridLayout {
            Layout.fillWidth: true
            columns: root.width >= 900 ? 4 : 2
            ModernButton { Layout.fillWidth: true; text: "Abrir cliente"; enabled: root.selectedPaymentId > 0; onClicked: root.openClient(root.selectedVinculoId); ToolTip.visible: hovered; ToolTip.text: "Abrir cliente selecionado (Enter)" }
            ModernButton { Layout.fillWidth: true; visible: !root.correctionMode; text: "Não realizado"; enabled: root.selectedPaymentId > 0; onClicked: root.classify(root.selectedPaymentId,root.selectedName,"nao_realizado"); ToolTip.visible: hovered; ToolTip.text: "Classificar como não realizado (Alt+N)" }
            ModernButton { Layout.fillWidth: true; text: root.correctionMode ? "Alterar para parcial" : "Pagamento parcial"; enabled: root.selectedPaymentId > 0 && (!root.correctionMode || root.classificacaoSelecionada() !== "parcial"); onClicked: root.classify(root.selectedPaymentId,root.selectedName,"parcial"); ToolTip.visible: hovered; ToolTip.text: root.correctionMode ? "Corrigir a classificação para parcial (Alt+P)" : "Classificar como parcial (Alt+P)" }
            ModernButton { Layout.fillWidth: true; text: root.correctionMode ? "Alterar para total" : "Pagamento total"; enabled: root.selectedPaymentId > 0 && (!root.correctionMode || root.classificacaoSelecionada() !== "total"); fillColor: backend.cores.accent; borderColor: backend.cores.accent; textColor: backend.temaEscuro ? "#10201d" : "white"; onClicked: root.classify(root.selectedPaymentId,root.selectedName,"total"); ToolTip.visible: hovered; ToolTip.text: root.correctionMode ? "Corrigir a classificação para total (Alt+T)" : "Classificar como total (Alt+T)" }
        }
    }
    Shortcut { sequence: "Alt+N"; enabled: root.visible && !root.correctionMode && root.shortcutsEnabled && !backend.centralAberta && root.selectedPaymentId>0; onActivated: root.classify(root.selectedPaymentId,root.selectedName,"nao_realizado") }
    Shortcut { sequence: "Alt+P"; enabled: root.visible && root.shortcutsEnabled && !backend.centralAberta && root.selectedPaymentId>0 && (!root.correctionMode || root.classificacaoSelecionada() !== "parcial"); onActivated: root.classify(root.selectedPaymentId,root.selectedName,"parcial") }
    Shortcut { sequence: "Alt+T"; enabled: root.visible && root.shortcutsEnabled && !backend.centralAberta && root.selectedPaymentId>0 && (!root.correctionMode || root.classificacaoSelecionada() !== "total"); onActivated: root.classify(root.selectedPaymentId,root.selectedName,"total") }
    onRowsOrdenadasChanged: Qt.callLater(root.restoreSelection)
    Component.onCompleted: if (visible) Qt.callLater(root.forceTableFocus)

    function selectRow(index) {
        if (index < 0 || index >= root.rowsOrdenadas.length) {
            root.selectedPaymentId = 0
            root.selectedVinculoId = 0
            root.selectedName = ""
            return
        }
        var row = root.rowsOrdenadas[index]
        root.selectedPaymentId = row.pagamentoId
        root.selectedVinculoId = row.vinculoId
        root.selectedName = row.nome
    }
    function restoreSelection() {
        if (!root.rowsOrdenadas.length) {
            list.currentIndex = -1
            root.selectRow(-1)
            return
        }
        var index = 0
        for (var i = 0; i < root.rowsOrdenadas.length; ++i) {
            if (root.rowsOrdenadas[i].pagamentoId === root.selectedPaymentId) {
                index = i
                break
            }
        }
        list.currentIndex = index
        root.selectRow(index)
    }
    function forceTableFocus() {
        if (!visible) return
        if (list.count > 0 && list.currentIndex < 0) list.currentIndex = 0
        root.selectRow(list.currentIndex)
        list.forceActiveFocus()
    }
    function column(value) {
        var minimo = root.width < 520 ? 34 : root.width < 760 ? 44 : 54
        return Math.max(minimo, Math.round(value * root.tableScale))
    }
    function classificacaoSelecionada() {
        for (var i = 0; i < root.rowsOrdenadas.length; ++i)
            if (root.rowsOrdenadas[i].pagamentoId === root.selectedPaymentId)
                return root.rowsOrdenadas[i].classificacao || ""
        return ""
    }
    function misturarCores(inicial, final, proporcao) {
        var a = Qt.color(inicial), b = Qt.color(final)
        var t = Math.max(0, Math.min(1, proporcao))
        return Qt.rgba(a.r + (b.r-a.r)*t, a.g + (b.g-a.g)*t,
                       a.b + (b.b-a.b)*t, a.a + (b.a-a.a)*t)
    }
    function nivelAntiguidade(dias) {
        return Math.max(0, Math.min(1, Number(dias || 0) / 180))
    }
    function compararLinhas(a, b) {
        var valorA = String(a[root.ordem] || "").toLocaleLowerCase()
        var valorB = String(b[root.ordem] || "").toLocaleLowerCase()
        if (valorA !== valorB)
            return valorA < valorB ? (root.ascendente ? -1 : 1) : (root.ascendente ? 1 : -1)

        // Em empates, mantém cada cliente agrupado e suas listagens da mais antiga para a mais nova.
        var clienteA = String(a.codigo || "") + "\u0000" + String(a.nome || "").toLocaleLowerCase()
        var clienteB = String(b.codigo || "") + "\u0000" + String(b.nome || "").toLocaleLowerCase()
        if (clienteA !== clienteB)
            return clienteA < clienteB ? -1 : 1

        var referenciaA = String(a.referenciaIso || "")
        var referenciaB = String(b.referenciaIso || "")
        if (referenciaA !== referenciaB)
            return referenciaA < referenciaB ? -1 : 1

        return Number(a.pagamentoId || 0) - Number(b.pagamentoId || 0)
    }
    function trocarOrdem(chave) { if (ordem===chave) ascendente=!ascendente; else { ordem=chave; ascendente=true } }
}
