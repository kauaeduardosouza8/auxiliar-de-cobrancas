import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as Basic
import QtQuick.Layouts
import "../components"

Pane {
    id: root
    padding: 0
    background: null
    palette.window: backend.cores.surface
    palette.windowText: backend.cores.text
    palette.base: backend.cores.surface2
    palette.text: backend.cores.text
    palette.button: backend.cores.surface2
    palette.buttonText: backend.cores.text
    palette.highlight: backend.cores.accent
    palette.highlightedText: backend.cores.text
    palette.mid: backend.cores.border
    palette.dark: backend.cores.border
    palette.light: backend.cores.border
    objectName: "mensagensPage"
    property int aba: 0
    property string modeloId: ""
    property string nomeOriginal: ""
    property string textoOriginal: ""
    property string proximoModelo: ""
    property var regrasRascunho: ({})
    readonly property bool modeloAlterado: nomeModelo.text !== nomeOriginal || editor.text !== textoOriginal
    readonly property bool regrasAlteradas: JSON.stringify(regrasRascunho) !== JSON.stringify(backend.regrasWhatsApp)
    readonly property bool dialogoAberto: descartarModelo.visible || excluirModelo.visible
    readonly property var situacaoExemplo: backend.situacoesWhatsApp[exemplo.currentIndex] || backend.situacoesWhatsApp[0]
    readonly property var previa: backend.previaModeloWhatsApp(editor.text, situacaoExemplo.id)

    function carregarModelo(id) {
        var modelo = backend.modelosWhatsApp.find(function(m) { return m.id === id })
        modeloId = modelo ? modelo.id : ""
        nomeOriginal = modelo ? modelo.nome : ""
        textoOriginal = modelo ? modelo.texto : "Olá, {nome}.\n{listagens_abertas}"
        nomeModelo.text = nomeOriginal
        editor.text = textoOriginal
        seletor.currentIndex = backend.modelosWhatsApp.findIndex(function(m) { return m.id === root.modeloId })
    }
    function solicitarModelo(id) {
        if (id === modeloId && id !== "") return
        if (modeloAlterado) {
            proximoModelo = id
            seletor.currentIndex = backend.modelosWhatsApp.findIndex(function(m) { return m.id === root.modeloId })
            descartarModelo.open()
        } else carregarModelo(id)
    }
    function salvarModelo() {
        if (!backend.salvarModeloWhatsApp(modeloId, nomeModelo.text, editor.text, false)) return false
        var salvo = backend.modelosWhatsApp.find(function(m) { return m.nome === nomeModelo.text.trim() })
        carregarModelo(salvo.id)
        return true
    }
    function atualizarRegra(id, modelo) {
        var copia = Object.assign({}, regrasRascunho)
        copia[id] = modelo
        regrasRascunho = copia
    }
    function confirmarExclusaoModelo(id) {
        if (!backend.excluirModeloWhatsApp(id)) return
        var regras = Object.assign({}, regrasRascunho)
        for (var situacao in regras) {
            if (!backend.modelosWhatsApp.some(function(m) { return m.id === regras[situacao] }))
                regras[situacao] = backend.regrasWhatsApp[situacao]
        }
        regrasRascunho = regras
        carregarModelo(backend.modeloWhatsAppPadrao)
    }
    Component.onCompleted: {
        carregarModelo(backend.modeloWhatsAppPadrao)
        regrasRascunho = Object.assign({}, backend.regrasWhatsApp)
        exemplo.currentIndex = backend.situacoesWhatsApp.findIndex(function(s) { return s.id === "cobranca" })
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        TabBar {
            Layout.fillWidth: true
            currentIndex: root.aba
            onCurrentIndexChanged: root.aba = currentIndex
            TabButton { text: "Modelos" }
            TabButton { objectName: "regrasMensagensTab"; text: "Por situação" }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.aba
            ScrollView {
                id: rolagemEditor
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: rolagemEditor.availableWidth
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Basic.ComboBox {
                            palette.dark: backend.cores.muted
                            background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                            id: seletor
                            objectName: "modeloWhatsAppEditarCombo"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 100
                            model: backend.modelosWhatsApp
                            textRole: "nome"
                            Accessible.name: "Modelo de mensagem para editar"
                            onActivated: root.solicitarModelo(backend.modelosWhatsApp[currentIndex].id)
                        }
                        ModernButton {
                            objectName: "novoModeloWhatsAppButton"
                            text: "Novo modelo"
                            onClicked: root.solicitarModelo("")
                        }
                    }
                    Basic.TextField {
                        background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                        id: nomeModelo
                        objectName: "nomeModeloWhatsAppField"
                        Layout.fillWidth: true
                        maximumLength: 80
                        placeholderText: "Nome do modelo / estilo (ex.: lembrete cordial)"
                        Accessible.name: "Nome do modelo"
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Ajuste o tom e o conteúdo do texto. Em ‘Por situação’, escolha quando cada modelo será usado."
                        color: backend.cores.muted
                        wrapMode: Text.WordWrap
                        font.pixelSize: 12
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Basic.ComboBox {
                            palette.dark: backend.cores.muted
                            background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                            id: campo
                            objectName: "campoMensagemCombo"
                            Layout.fillWidth: true
                            model: backend.camposWhatsApp
                            Accessible.name: "Campo automático para inserir"
                            displayText: "{" + currentText + "}"
                        }
                        ModernButton {
                            objectName: "inserirCampoMensagemButton"
                            text: "Inserir campo"
                            ToolTip.visible: hovered
                            ToolTip.text: "Insere no cursor um campo preenchido com os dados do cliente"
                            onClicked: {
                                editor.insert(editor.cursorPosition, "{" + campo.currentText + "}")
                                editor.forceActiveFocus()
                            }
                        }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: root.width >= 850 ? 2 : 1
                        columnSpacing: 12
                        rowSpacing: 10
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            Text { text: "Texto do modelo"; color: backend.cores.text; font.bold: true }
                            ScrollView {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 220
                                clip: true
                                Basic.TextArea {
                                    background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                                    id: editor
                                    objectName: "mensagemWhatsAppPadraoField"
                                    wrapMode: TextEdit.Wrap
                                    textFormat: TextEdit.PlainText
                                    selectByMouse: true
                                    color: backend.cores.text
                                    Accessible.name: "Texto do modelo de mensagem"
                                }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            Text { text: "Prévia — dados fictícios"; color: backend.cores.text; font.bold: true }
                            ScrollView {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 220
                                clip: true
                                Basic.TextArea {
                                    background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                                    objectName: "previaModeloMensagemField"
                                    text: root.previa.ok ? root.previa.texto : root.previa.erro
                                    color: root.previa.ok ? backend.cores.text : backend.cores.danger
                                    textFormat: TextEdit.PlainText
                                    wrapMode: TextEdit.Wrap
                                    readOnly: true
                                    selectByMouse: true
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Text { text: "Simular situação:"; color: backend.cores.muted }
                        Basic.ComboBox {
                            palette.dark: backend.cores.muted
                            background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                            id: exemplo
                            objectName: "situacaoPreviaMensagemCombo"
                            Layout.fillWidth: true
                            model: backend.situacoesWhatsApp
                            textRole: "nome"
                            Accessible.name: "Situação fictícia para a prévia"
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "{listagens_abertas}: todas as pendências em ordem de data. {vencimento}: próxima parcela aberta, nunca a referência da listagem. {agendamento}: data combinada. {data_carta}: envio registrado. Campos sem informação indicam isso na prévia. Use {{ e }} para chaves literais."
                        wrapMode: Text.WordWrap
                        color: backend.cores.muted
                        font.pixelSize: 11
                    }

                }
            }
            ScrollView {
                id: rolagemRegras
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: rolagemRegras.availableWidth
                    spacing: 10
                    Text {
                        Layout.fillWidth: true
                        text: "Estas regras são usadas quando ainda não há um último modelo de envio salvo. Várias listagens têm prioridade; as demais situações usam a etapa e as datas da listagem selecionada. A prévia lembra a última escolha; selecionar outro modelo atualiza o texto imediatamente."
                        color: backend.cores.muted
                        wrapMode: Text.WordWrap
                        font.pixelSize: 12
                    }
                    Repeater {
                        model: backend.situacoesWhatsApp
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            implicitHeight: regraLayout.implicitHeight + 20
                            color: backend.cores.surface
                            border.color: backend.cores.border
                            radius: Math.round(10 * backend.escalaCantos)
                            GridLayout {
                                id: regraLayout
                                anchors.fill: parent
                                anchors.margins: 10
                                columns: root.width >= 850 ? 2 : 1
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    spacing: 2
                                    Text {
                                        Layout.fillWidth: true
                                        text: (index + 1) + ". " + modelData.nome
                                        color: backend.cores.text
                                        font.bold: true
                                        wrapMode: Text.WordWrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.descricao
                                        color: backend.cores.muted
                                        font.pixelSize: 11
                                        wrapMode: Text.WordWrap
                                    }
                                }
                                Basic.ComboBox {
                                    palette.dark: backend.cores.muted
                                    background: Rectangle { radius: Math.round(8 * backend.escalaCantos); color: backend.cores.fieldPanel; border.color: backend.cores.border }
                                    objectName: "regraMensagem_" + modelData.id
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    model: backend.modelosWhatsApp
                                    textRole: "nome"
                                    Accessible.name: "Modelo para " + modelData.nome
                                    currentIndex: backend.modelosWhatsApp.findIndex(function(m) { return m.id === root.regrasRascunho[modelData.id] })
                                    onActivated: root.atualizarRegra(modelData.id, backend.modelosWhatsApp[currentIndex].id)
                                }
                            }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Para várias listagens, inclua {listagens_abertas} e {meses_pendentes} no modelo escolhido para detalhar todos os meses. Salvar aqui não envia mensagens nem registra cobranças."
                        color: backend.cores.muted
                        wrapMode: Text.WordWrap
                        font.pixelSize: 12
                    }

                }
            }
        }
        Text {
            visible: root.aba === 0
            Layout.fillWidth: true
            text: editor.length + "/1200 caracteres · " + (root.modeloAlterado ? "Alterações não salvas" : (root.modeloId ? "Modelo salvo" : "Novo modelo"))
            color: editor.length > 1200 ? backend.cores.danger : backend.cores.muted
            font.pixelSize: 12
        }
        GridLayout {
            visible: root.aba === 0
            Layout.fillWidth: true
            columns: root.width >= 520 ? 3 : 2
            ModernButton {
                objectName: "salvarModeloMensagemButton"
                text: "Salvar modelo"
                fillColor: backend.cores.accentSoft
                enabled: root.previa.ok && nomeModelo.text.trim().length > 0
                onClicked: root.salvarModelo()
            }
            ModernButton {
                text: "Desfazer alterações"
                enabled: root.modeloAlterado
                onClicked: { root.proximoModelo = root.modeloId; descartarModelo.open() }
            }
            ModernButton {
                objectName: "excluirModeloMensagemButton"
                text: "Excluir modelo"
                textColor: enabled ? backend.cores.danger : backend.cores.muted
                enabled: root.modeloId !== "" && backend.modelosWhatsApp.length > 1
                ToolTip.visible: hovered
                ToolTip.text: root.modeloId === "" ? "Selecione um modelo salvo para excluir"
                    : backend.modelosWhatsApp.length <= 1 ? "Crie outro modelo antes de excluir o último"
                    : "Excluir o modelo salvo, preservando o histórico de cobranças"
                onClicked: excluirModelo.open()
            }
        }
        RowLayout {
            visible: root.aba === 1
            Layout.fillWidth: true
            ModernButton {
                objectName: "salvarRegrasMensagensButton"
                text: "Salvar regras"
                fillColor: backend.cores.accentSoft
                enabled: root.regrasAlteradas
                onClicked: {
                    if (backend.salvarRegrasWhatsApp(root.regrasRascunho))
                        root.regrasRascunho = Object.assign({}, backend.regrasWhatsApp)
                }
            }
            ModernButton {
                text: "Desfazer"
                enabled: root.regrasAlteradas
                onClicked: root.regrasRascunho = Object.assign({}, backend.regrasWhatsApp)
            }
            Text { text: root.regrasAlteradas ? "Não salvas" : "Regras salvas"; color: backend.cores.muted }
        }
    }
    ResponsiveDialog {
        id: excluirModelo
        objectName: "excluirModeloMensagemDialog"
        property string alvoId: ""
        property string alvoNome: ""
        property bool descartaRascunho: false
        title: "Excluir modelo de mensagem?"
        preferredWidth: 480
        standardButtons: Dialog.Yes | Dialog.Cancel
        background: Rectangle {
            color: backend.cores.surface
            border.color: backend.cores.border
            radius: Math.round(12 * backend.escalaCantos)
        }
        contentItem: Text {
            text: "Excluir o modelo ‘" + excluirModelo.alvoNome + "’? Esta ação não pode ser desfeita."
                + "\n\nAs situações que usam este modelo passarão a usar o modelo de cobrança comum. Se ele for excluído, outro modelo disponível assumirá essa função."
                + "\n\nO histórico de cobranças será preservado."
                + (excluirModelo.descartaRascunho ? "\n\nAs alterações não salvas deste modelo também serão descartadas." : "")
            textFormat: Text.PlainText
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAboutToShow: {
            alvoId = root.modeloId
            alvoNome = root.nomeOriginal
            descartaRascunho = root.modeloAlterado
            standardButton(Dialog.Yes).objectName = "confirmarExcluirModeloMensagemButton"
            standardButton(Dialog.Yes).text = "Excluir modelo"
            standardButton(Dialog.Cancel).text = "Cancelar"
            standardButton(Dialog.Cancel).forceActiveFocus()
        }
        onAccepted: root.confirmarExclusaoModelo(alvoId)
    }
    ResponsiveDialog {
        id: descartarModelo
        objectName: "descartarModeloMensagemDialog"
        title: "Descartar alterações do modelo?"
        preferredWidth: 440
        preferredHeight: 190
        standardButtons: Dialog.Discard | Dialog.Cancel
        contentItem: Text {
            text: "O texto editado ainda não foi salvo. Descartar e continuar?"
            color: backend.cores.text
            wrapMode: Text.WordWrap
        }
        onAboutToShow: {
            standardButton(Dialog.Discard).text = "Descartar"
            standardButton(Dialog.Cancel).text = "Continuar editando"
        }
        onDiscarded: { root.carregarModelo(root.proximoModelo); close() }
    }
    Shortcut {
        sequence: "Ctrl+S"
        enabled: root.visible && !root.dialogoAberto
        onActivated: {
            if (root.aba === 0) root.salvarModelo()
            else if (root.regrasAlteradas && backend.salvarRegrasWhatsApp(root.regrasRascunho))
                root.regrasRascunho = Object.assign({}, backend.regrasWhatsApp)
        }
    }
}
