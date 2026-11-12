import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: root
    readonly property var plataformas: ["web", "desktop", "chrome"]
    spacing: 8
    Text {
        text: "Abrir no"
        color: backend.cores.muted
    }
    ComboBox {
        objectName: "plataformaWhatsAppCombo"
        Layout.fillWidth: true
        model: ["WhatsApp Web (nova aba)", "WhatsApp Desktop (aplicativo)", "WhatsApp Web (aba aberta no Chrome)"]
        currentIndex: root.plataformas.indexOf(backend.plataformaWhatsApp)
        Accessible.name: "Plataforma para enviar a mensagem pelo WhatsApp"
        ToolTip.visible: hovered
        ToolTip.delay: 350
        ToolTip.text: backend.plataformaWhatsApp === "desktop"
            ? "Usa a conta conectada no aplicativo do Windows. Confira o número remetente antes de enviar. A escolha fica salva."
            : backend.plataformaWhatsApp === "chrome"
                ? "Requer a extensão Auxiliar de Cobranças e uma aba do WhatsApp Web já aberta no Chrome."
                : "Usa a conta conectada no WhatsApp Web do navegador padrão. Confira o número remetente antes de enviar. A escolha fica salva."
        onActivated: {
            backend.definirPlataformaWhatsApp(root.plataformas[currentIndex])
            currentIndex = Qt.binding(function() { return root.plataformas.indexOf(backend.plataformaWhatsApp) })
        }
    }
    Button {
        objectName: "copiarCodigoWhatsAppChromeButton"
        visible: backend.plataformaWhatsApp === "chrome"
        text: "Copiar código"
        ToolTip.visible: hovered
        ToolTip.text: "Use o código uma vez para conectar a extensão no Chrome."
        onClicked: backend.copiarCodigoWhatsAppChrome()
    }
}
