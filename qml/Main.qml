import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import QtCore
import "components"
import "pages"

ApplicationWindow {
    id: window
    width: Math.max(640, Math.min(1280, Screen.desktopAvailableWidth - 24))
    height: Math.max(480, Math.min(800, Screen.desktopAvailableHeight - 24))
    minimumWidth: Math.max(480, Math.min(640, window.larguraDisponivel - 24))
    minimumHeight: Math.max(360, Math.min(480, window.alturaDisponivel - 24))
    visible: true
    title: "Auxiliar de Cobranças"
    color: backend.cores.bg
    readonly property bool temaPersonalizado: backend.temaVisual !== "padrao"

    Binding {
        when: window.temaPersonalizado
        window.palette.window: backend.cores.surface
        window.palette.windowText: backend.cores.text
        window.palette.base: backend.cores.field
        window.palette.alternateBase: backend.cores.surface2
        window.palette.text: backend.cores.text
        window.palette.button: backend.cores.surface
        window.palette.buttonText: backend.cores.text
        window.palette.highlight: backend.cores.accent
        window.palette.highlightedText: backend.cores.onAccent
        window.palette.placeholderText: backend.cores.muted
        window.palette.accent: backend.cores.accent
    }

    property bool menuRecolhido: false
    property bool sessaoInicializada: false
    readonly property bool layoutCompacto: width < 1120 || height < 700
    readonly property bool layoutMuitoCompacto: width < 860 || height < 580
    readonly property string chavePagina: backend.chavePaginaAtual
    readonly property int indiceNavegacaoAtual: backend.paginas.findIndex(pagina => pagina.key === window.chavePagina)
    readonly property bool paginaOperacional: ["cartas", "negociacoes", "spc"].includes(chavePagina)
    readonly property bool menuCompacto: menuRecolhido
    readonly property real larguraDisponivel: Screen.desktopAvailableWidth
    readonly property real alturaDisponivel: Screen.desktopAvailableHeight
    readonly property bool dialogoGlobalAberto: feedbackGlobal.visible
        || ajudaAtalhos.visible
        || aparencia.visible
        || ordemAbas.visible
        || backend.centralAberta
        || listagensPage.dialogoAberto
        || pagamentosPage.dialogoAberto
        || cartasPage.dialogoAberto
        || negociacoesPage.dialogoAberto
        || spcPage.dialogoAberto
        || mensagensPage.dialogoAberto

    onScreenChanged: Qt.callLater(window.ajustarNaTelaAtual)
    onXChanged: window.agendarSalvarSessao()
    onYChanged: window.agendarSalvarSessao()
    onWidthChanged: window.agendarSalvarSessao()
    onHeightChanged: window.agendarSalvarSessao()
    onVisibilityChanged: window.agendarSalvarSessao()
    onMenuRecolhidoChanged: window.agendarSalvarSessao()
    onClosing: window.salvarSessao()
    Component.onCompleted: Qt.callLater(window.restaurarSessao)

    Settings {
        id: sessionSettings
        location: backend.arquivoSessaoInterface
        category: "Session"
        property bool hasGeometry: false
        property int windowX: 0
        property int windowY: 0
        property int windowWidth: 1280
        property int windowHeight: 800
        property bool maximized: false
        property int pageIndex: 0
        property string pageKey: ""
        property bool sidebarCollapsed: false
        property int paymentsTab: 0
        property int listingsTab: 0
        property int clientCenterTab: 0
    }

    Timer {
        id: sessionSaveTimer
        interval: 300
        repeat: false
        onTriggered: window.salvarSessao()
    }

    Connections {
        target: window.screen
        ignoreUnknownSignals: true
        function onDesktopAvailableWidthChanged() { Qt.callLater(window.ajustarNaTelaAtual) }
        function onDesktopAvailableHeightChanged() { Qt.callLater(window.ajustarNaTelaAtual) }
        function onDevicePixelRatioChanged() { Qt.callLater(window.ajustarNaTelaAtual) }
    }

    Connections {
        target: backend
        function onPaginaAlterada() { window.agendarSalvarSessao() }
    }

    Rectangle {
        anchors.fill: parent
        color: backend.cores.bg
        Behavior on color { ColorAnimation { duration: 180 } }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: window.layoutCompacto ? 6 : 12
        spacing: window.layoutCompacto ? 6 : 12

        Rectangle {
            id: sidebar
            objectName: "navigationSidebar"
            Layout.fillHeight: true
            Layout.preferredWidth: window.menuCompacto
                ? (window.layoutMuitoCompacto ? 60 : 72)
                : Math.min(244, Math.max(184, window.width * 0.27))
            Layout.minimumWidth: Layout.preferredWidth
            Layout.maximumWidth: Layout.preferredWidth
            radius: Math.round(18 * backend.escalaCantos)
            color: backend.cores.nav
            border.width: 1
            border.color: backend.cores.navBorder
            clip: true
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 5

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 56
                    spacing: 10
                    Rectangle {
                        width: 36; height: 36; radius: Math.round(11 * backend.escalaCantos)
                        color: backend.cores.accent
                        Text { anchors.centerIn: parent; text: "AC"; color: backend.cores.onAccent; font.family: backend.fonteTexto; font.pixelSize: 11; font.weight: Font.Bold }
                    }
                    ColumnLayout {
                        visible: !window.menuCompacto
                        Layout.fillWidth: true
                        spacing: 0
                        Text { text: "Auxiliar"; color: backend.cores.navText; font.family: backend.fonteTitulos; font.pixelSize: 16; font.weight: Font.Bold }
                        Text { text: "COBRANÇAS"; color: backend.cores.navMuted; font.family: backend.fonteTexto; font.pixelSize: 9; font.weight: Font.DemiBold }
                    }
                    ModernButton {
                        Layout.preferredWidth: 34
                        visible: !window.menuCompacto
                        text: "‹"
                        textColor: backend.cores.navText
                        borderColor: backend.cores.navBorder
                        hoverColor: backend.cores.navButtonHover
                        leftPadding: 0; rightPadding: 0
                        onClicked: window.menuRecolhido = true
                    }
                }

                Text {
                    visible: !window.menuCompacto
                    Layout.leftMargin: 10
                    Layout.topMargin: 8
                    Layout.bottomMargin: 3
                    text: "NAVEGAÇÃO"
                    color: backend.cores.navMuted
                    font.family: backend.fonteTexto
                    font.pixelSize: 9
                    font.weight: Font.Bold
                }

                ListView {
                    id: navigationList
                    objectName: "navigationList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    readonly property int totalItens: backend.paginas.length
                    readonly property real espacamentoOrganico: totalItens > 1
                        ? Math.max(3, Math.min(10, (height - totalItens * 50) / (totalItens - 1)))
                        : 0
                    readonly property real alturaItemOrganica: totalItens > 0
                        ? Math.max(window.layoutMuitoCompacto ? 36 : 46,
                                   Math.min(window.layoutMuitoCompacto ? 52 : 58,
                                            (height - espacamentoOrganico * (totalItens - 1)) / totalItens))
                        : 46
                    spacing: espacamentoOrganico
                    clip: true
                    model: backend.paginas
                    activeFocusOnTab: true
                    keyNavigationEnabled: true
                    currentIndex: window.indiceNavegacaoAtual
                    Keys.onReturnPressed: function(event) {
                        window.abrirPaginaDaNavegacao(navigationList.currentIndex)
                        event.accepted = true
                    }
                    Keys.onEnterPressed: function(event) {
                        window.abrirPaginaDaNavegacao(navigationList.currentIndex)
                        event.accepted = true
                    }
                    Keys.onSpacePressed: function(event) {
                        window.abrirPaginaDaNavegacao(navigationList.currentIndex)
                        event.accepted = true
                    }
                    delegate: NavItem {
                        required property var modelData
                        required property int index
                        width: ListView.view.width
                        height: navigationList.alturaItemOrganica
                        label: modelData.label
                        shortLabel: modelData.short
                        iconKey: modelData.key
                        compact: window.menuCompacto
                        selected: backend.paginaAtual === modelData.index
                        keyboardCurrent: navigationList.activeFocus && navigationList.currentIndex === index
                        onActivated: backend.selecionarPagina(modelData.index)
                    }
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                }

                ModernButton {
                    objectName: "abrirAparencia"
                    Layout.fillWidth: true
                    text: window.menuCompacto ? "AP" : "Aparência"
                    textColor: backend.cores.navText
                    borderColor: backend.cores.navBorder
                    hoverColor: backend.cores.navButtonHover
                    onClicked: aparencia.open()
                    ToolTip.visible: hovered && window.menuCompacto
                    ToolTip.text: "Personalizar interface"
                }
                ModernButton {
                    objectName: "expandNavigationButton"
                    visible: window.menuCompacto
                    Layout.fillWidth: true
                    text: "›"
                    textColor: backend.cores.navText
                    borderColor: backend.cores.navBorder
                    hoverColor: backend.cores.navButtonHover
                    onClicked: window.menuRecolhido = false
                    ToolTip.visible: hovered
                    ToolTip.text: "Expandir menu"
                }
                Text {
                    visible: !window.menuCompacto
                    Layout.fillWidth: true
                    Layout.margins: 8
                    text: "Banco oficial · dados locais"
                    color: backend.cores.navMuted
                    font.family: backend.fonteTexto
                    font.pixelSize: 9
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            radius: Math.round(18 * backend.escalaCantos)
            color: backend.cores.surface2
            border.width: 1
            border.color: backend.cores.border

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: window.layoutCompacto ? 9 : 18
                spacing: window.layoutCompacto || window.paginaOperacional ? 8 : 14

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: window.paginaOperacional ? 38 : window.layoutCompacto ? 48 : 58
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 1
                        Text {
                            Layout.fillWidth: true
                            objectName: "tituloPagina"
                            text: backend.tituloAtual
                            color: backend.cores.title
                            font.family: backend.fonteTitulos
                            font.pixelSize: 22
                            font.weight: Font.Bold
                            elide: Text.ElideRight
                            HoverHandler { id: tituloHover }
                            ToolTip.visible: window.paginaOperacional && tituloHover.hovered
                            ToolTip.delay: 400
                            ToolTip.text: backend.subtituloAtual
                        }
                        Text {
                            visible: !window.layoutMuitoCompacto && !window.paginaOperacional
                            text: backend.subtituloAtual
                            color: backend.cores.muted
                            font.family: backend.fonteTexto
                            font.pixelSize: 12
                        }
                    }
                    ModernButton { text: window.layoutMuitoCompacto ? "Atualizar" : "Atualizar  Ctrl+R"; onClicked: window.atualizarDados() }
                    Rectangle {
                        width: 36; height: 36; radius: Math.round(11 * backend.escalaCantos)
                        visible: !window.layoutMuitoCompacto
                        color: backend.cores.accentSoft
                        border.width: 1; border.color: backend.cores.accent
                        Text { anchors.centerIn: parent; text: "Q"; color: backend.cores.accent; font.pixelSize: 13; font.weight: Font.Bold }
                        ToolTip.visible: perfil.containsMouse
                        ToolTip.text: "Interface do Auxiliar de Cobranças"
                        MouseArea { id: perfil; anchors.fill: parent; hoverEnabled: true }
                    }
                }

                Rectangle { Layout.fillWidth: true; height: 1; color: window.temaPersonalizado ? backend.cores.accent : backend.cores.border }

                StackLayout {
                    id: paginas
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    currentIndex: backend.paginaAtual

                    ListagensPage { id: listagensPage; onAbaClientesChanged: window.agendarSalvarSessao() }
                    PagamentosPage { id: pagamentosPage; objectName: "pagamentosPage"; onAbaChanged: window.agendarSalvarSessao() }
                    OperationalPage { id: cartasPage; moduleKey: "cartas" }
                    OperationalPage { id: negociacoesPage; moduleKey: "negociacoes" }
                    OperationalPage { id: spcPage; moduleKey: "spc" }
                    ClientesPage { }
                    IndicatorsPage { }
                    MensagensPage { id: mensagensPage }
                }
            }
        }
    }

    AppearancePanel {
        id: aparencia
        onReordenarAbas: {
            aparencia.close()
            ordemAbas.open()
        }
    }
    NavigationOrderDialog { id: ordemAbas }
    ClientCenter { id: clientCenter; objectName: "clientCenter"; onAbaChanged: window.agendarSalvarSessao() }

    ResponsiveDialog {
        id: feedbackGlobal
        objectName: "feedbackGlobal"
        preferredWidth: 450
        title: "Informação"
        property string messageText: ""
        contentItem: Text {
            text: feedbackGlobal.messageText
            color: backend.cores.text
            wrapMode: Text.WordWrap
            font.pixelSize: 12
        }
        standardButtons: Dialog.Ok
    }

    Connections {
        target: backend
        function onMensagem(titulo, texto, erro) {
            feedbackGlobal.title = titulo
            feedbackGlobal.messageText = texto
            feedbackGlobal.open()
        }
    }

    ResponsiveDialog {
        id: ajudaAtalhos
        objectName: "ajudaAtalhos"
        preferredWidth: 720
        preferredHeight: 610
        title: "Ajuda e atalhos de teclado"
        standardButtons: Dialog.Close
        contentItem: ScrollView {
            clip: true
            contentWidth: availableWidth
            Text {
                width: ajudaAtalhos.availableWidth
                textFormat: Text.RichText
                text: "<b>GERAL</b><br>" +
                      "F1 — abrir esta ajuda<br>" +
                      "Ctrl+B — recolher ou expandir a navegação<br>" +
                      "Ctrl+R — atualizar os dados<br>" +
                      "Ctrl+↑ / Ctrl+↓ — mudar de área<br>" +
                      "Alt+1 a Alt+8 — abrir a área na posição correspondente da barra lateral<br>" +
                      "Ctrl+S — salvar modelo ou regras em Mensagens<br>" +
                      "F6 / Shift+F6 — percorrer os controles<br><br>" +
                      "<b>LISTAS E PESQUISA</b><br>" +
                      "↑ / ↓ — selecionar a linha anterior ou seguinte<br>" +
                      "Enter — abrir ou executar a ação principal da linha<br>" +
                      "Ctrl+F — focar a pesquisa da área atual<br>" +
                      "Alt+← / Alt+→ — trocar filtros ou subabas<br>" +
                      "Insert / Delete — incluir ou excluir quando permitido<br>" +
                      "Shift+Enter — registrar cobrança na listagem<br>" +
                      "Ctrl+T — marcar ou retirar Sem número<br>" +
                      "Na listagem: Enter — situação; Espaço — Central do Cliente<br>" +
                      "Alt+N / Alt+P / Alt+T — classificar pagamento<br><br>" +
                      "<b>CENTRAL DE AÇÕES</b><br>" +
                      "Ctrl+PgUp / Ctrl+PgDown — trocar abas<br>" +
                      "Na aba Promessas: Insert — nova promessa<br>" +
                      "Na aba Parcelas: Espaço — pagar ou reabrir<br>" +
                      "Alt+P — nova promessa; Alt+C — carta<br>" +
                      "Alt+S — SPC; Alt+R — renegociação; Alt+E — editar cadastro<br><br>" +
                      "<b>DIÁLOGOS</b><br>" +
                      "Enter — confirmar janelas de confirmação<br>" +
                      "Esc — voltar, cancelar ou fechar"
                color: backend.cores.text
                wrapMode: Text.WordWrap
                lineHeight: 1.35
                font.pixelSize: 13
            }
        }
    }

    DialogEnterHandler {
        dialogs: [feedbackGlobal, ordemAbas]
        actions: [null, function() { ordemAbas.salvar() }]
    }

    Shortcut { sequence: "Ctrl+B"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.menuRecolhido = !window.menuRecolhido }
    Shortcut { sequence: "Ctrl+R"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.atualizarDados() }
    Shortcut { sequence: "Ctrl+Up"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto && !window.focoEhEditor(); onActivated: window.percorrerNavegacao(-1) }
    Shortcut { sequence: "Ctrl+Down"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto && !window.focoEhEditor(); onActivated: window.percorrerNavegacao(1) }
    Shortcut { sequence: "F6"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.ciclarFoco(true) }
    Shortcut { sequence: "Shift+F6"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.ciclarFoco(false) }
    Shortcut { sequence: "F1"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirAjuda() }
    Shortcut { sequence: "Alt+1"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(0) }
    Shortcut { sequence: "Alt+2"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(1) }
    Shortcut { sequence: "Alt+3"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(2) }
    Shortcut { sequence: "Alt+4"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(3) }
    Shortcut { sequence: "Alt+5"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(4) }
    Shortcut { sequence: "Alt+6"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(5) }
    Shortcut { sequence: "Alt+7"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(6) }
    Shortcut { sequence: "Alt+8"; context: Qt.ApplicationShortcut; enabled: !window.dialogoGlobalAberto; onActivated: window.abrirPaginaDaNavegacao(7) }
    function ciclarFoco(frente) {
        var atual = window.activeFocusItem
        if (!atual) {
            var pagina = paginas.itemAt(backend.paginaAtual)
            if (pagina) pagina.forceActiveFocus()
            return
        }
        var proximo = atual.nextItemInFocusChain(frente)
        if (proximo) proximo.forceActiveFocus()
    }
    function abrirPaginaDaNavegacao(indice) {
        if (indice < 0 || indice >= backend.paginas.length) return
        backend.selecionarPagina(backend.paginas[indice].index)
    }
    function percorrerNavegacao(delta) {
        var total = backend.paginas.length
        window.abrirPaginaDaNavegacao((window.indiceNavegacaoAtual + delta + total) % total)
    }
    function atualizarDados() {
        var listagemId = window.chavePagina === "listagens" && listagensPage.detalhe ? Number(backend.listagemAberta.id || 0) : 0
        listagensPage.preservarPosicaoAoAtualizar(function() {
            backend.atualizarTudo()
            if (listagemId > 0) backend.abrirListagem(listagemId)
        })
    }
    function focoEhEditor() {
        var item = window.activeFocusItem
        if (!item) return false
        var tipo = String(item)
        return tipo.indexOf("TextInput") >= 0 || tipo.indexOf("TextEdit") >= 0 || tipo.indexOf("TextField") >= 0 || tipo.indexOf("TextArea") >= 0 || tipo.indexOf("SpinBox") >= 0 || tipo.indexOf("ComboBox") >= 0
    }
    function abrirAjuda() {
        if (!ajudaAtalhos.visible) ajudaAtalhos.open()
    }
    function agendarSalvarSessao() {
        if (window.sessaoInicializada) sessionSaveTimer.restart()
    }
    function salvarSessao() {
        if (!window.sessaoInicializada) return
        sessionSettings.pageKey = window.chavePagina
        sessionSettings.sidebarCollapsed = window.menuRecolhido
        sessionSettings.paymentsTab = pagamentosPage.aba
        sessionSettings.listingsTab = listagensPage.abaClientes
        sessionSettings.clientCenterTab = clientCenter.aba

        if (window.visibility === Window.Maximized) {
            sessionSettings.maximized = true
        } else if (window.visibility === Window.Windowed) {
            sessionSettings.maximized = false
            sessionSettings.hasGeometry = true
            sessionSettings.windowX = Math.round(window.x)
            sessionSettings.windowY = Math.round(window.y)
            sessionSettings.windowWidth = Math.round(window.width)
            sessionSettings.windowHeight = Math.round(window.height)
        }
        sessionSettings.sync()
    }
    function restaurarSessao() {
        var larguraMaxima = Math.max(480, Screen.desktopAvailableWidth - 16)
        var alturaMaxima = Math.max(360, Screen.desktopAvailableHeight - 16)
        if (sessionSettings.hasGeometry) {
            window.width = Math.max(window.minimumWidth, Math.min(sessionSettings.windowWidth, larguraMaxima))
            window.height = Math.max(window.minimumHeight, Math.min(sessionSettings.windowHeight, alturaMaxima))
            window.x = sessionSettings.windowX
            window.y = sessionSettings.windowY
        }

        window.menuRecolhido = sessionSettings.sidebarCollapsed
        pagamentosPage.aba = Math.max(0, Math.min(4, sessionSettings.paymentsTab))
        listagensPage.abaClientes = Math.max(0, Math.min(2, sessionSettings.listingsTab))
        clientCenter.aba = Math.max(0, Math.min(4, sessionSettings.clientCenterTab))
        // O índice antigo incluía Visão geral e Atualizações.
        var paginasAntigas = ["listagens", "listagens", "pagamentos", "cartas", "negociacoes", "spc",
                              "clientes", "indicadores", "listagens", "mensagens"]
        backend.selecionarPaginaPorChave(sessionSettings.pageKey || paginasAntigas[sessionSettings.pageIndex] || "listagens")
        window.sessaoInicializada = true

        Qt.callLater(function() {
            window.ajustarNaTelaAtual()
            if (sessionSettings.maximized) window.showMaximized()
        })
    }
    function ajustarNaTelaAtual() {
        if (!window.screen || window.visibility === Window.Maximized || window.visibility === Window.FullScreen) return
        var margem = 8
        var areaX = Screen.virtualX
        var areaY = Screen.virtualY
        var areaWidth = Screen.desktopAvailableWidth
        var areaHeight = Screen.desktopAvailableHeight
        var larguraMaxima = Math.max(480, areaWidth - margem * 2)
        var alturaMaxima = Math.max(360, areaHeight - margem * 2)
        window.width = Math.min(window.width, larguraMaxima)
        window.height = Math.min(window.height, alturaMaxima)
        window.x = Math.max(areaX + margem, Math.min(window.x, areaX + areaWidth - window.width - margem))
        window.y = Math.max(areaY + margem, Math.min(window.y, areaY + areaHeight - window.height - margem))
    }
}
