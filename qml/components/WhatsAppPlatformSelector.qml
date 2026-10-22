import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    spacing: 8
    Text {
        text: "Abrir no"
        color: backend.cores.muted
    }
    ComboBox {
        objectName: "plataformaWhatsAppCombo"
        Layout.fillWidth: true
        model: ["WhatsApp Web (navegador)", "WhatsApp Desktop (aplicativo)"]
        currentIndex: backend.plataformaWhatsApp === "desktop" ? 1 : 0
        Accessible.name: "Plataforma para enviar a mensagem pelo WhatsApp"
        ToolTip.visible: hovered
        ToolTip.delay: 350
        ToolTip.text: backend.plataformaWhatsApp === "desktop"
            ? "Usa a conta conectada no aplicativo do Windows. Confira o número remetente antes de enviar. A escolha fica salva."
            : "Usa a conta conectada no WhatsApp Web do navegador padrão. Confira o número remetente antes de enviar. A escolha fica salva."
        onActivated: {
            backend.definirPlataformaWhatsApp(currentIndex === 1 ? "desktop" : "web")
            currentIndex = Qt.binding(function() { return backend.plataformaWhatsApp === "desktop" ? 1 : 0 })
        }
    }
}
