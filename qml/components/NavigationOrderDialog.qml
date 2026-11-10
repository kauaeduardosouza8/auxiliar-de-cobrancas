import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ResponsiveDialog {
    id: dialogo
    objectName: "ordemAbasDialog"
    title: "Ordem das abas"
    preferredWidth: 450
    preferredHeight: 470
    property bool erro: false

    ListModel { id: rascunho }

    contentItem: ColumnLayout {
        Text {
            Layout.fillWidth: true
            text: "Selecione uma aba e use Subir ou Descer para mudar sua posição na barra lateral."
            color: backend.cores.muted
            wrapMode: Text.WordWrap
        }
        ListView {
            id: lista
            objectName: "listaOrdemAbas"
            Layout.fillWidth: true
            Layout.fillHeight: true
            activeFocusOnTab: true
            keyNavigationEnabled: true
            clip: true
            model: rascunho
            delegate: ItemDelegate {
                id: linha
                required property int index
                required property string rotulo
                width: ListView.view.width - 12
                height: 34
                text: (index + 1) + ". " + rotulo
                highlighted: ListView.isCurrentItem
                onClicked: lista.currentIndex = index
                contentItem: Text {
                    text: linha.text
                    color: backend.cores.text
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                background: Rectangle {
                    radius: 6
                    color: linha.highlighted ? backend.cores.selected : linha.hovered ? backend.cores.surface2 : "transparent"
                }
            }
            ScrollBar.vertical: ScrollBar { }
        }
        RowLayout {
            Layout.fillWidth: true
            ModernButton {
                objectName: "subirAba"
                Layout.fillWidth: true
                text: "Subir"
                enabled: lista.currentIndex > 0
                onClicked: dialogo.mover(-1)
            }
            ModernButton {
                objectName: "descerAba"
                Layout.fillWidth: true
                text: "Descer"
                enabled: lista.currentIndex >= 0 && lista.currentIndex < rascunho.count - 1
                onClicked: dialogo.mover(1)
            }
            ModernButton {
                objectName: "restaurarOrdemAbas"
                Layout.fillWidth: true
                text: "Restaurar padrão"
                onClicked: dialogo.carregar(backend.paginasPadrao)
            }
        }
        Text {
            Layout.fillWidth: true
            visible: dialogo.erro
            text: "Não foi possível salvar a ordem das abas."
            color: backend.cores.danger
            wrapMode: Text.WordWrap
        }
    }
    footer: DialogButtonBox {
        standardButtons: DialogButtonBox.Cancel
        Button {
            objectName: "salvarOrdemAbas"
            text: "Salvar"
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: dialogo.salvar()
        }
    }
    onAboutToShow: carregar(backend.paginas)
    onOpened: lista.forceActiveFocus()

    function carregar(paginas) {
        erro = false
        rascunho.clear()
        for (var pagina of paginas)
            rascunho.append({chave: pagina.key, rotulo: pagina.label})
        lista.currentIndex = paginas.findIndex(pagina => pagina.key === backend.chavePaginaAtual)
    }
    function mover(delta) {
        var atual = lista.currentIndex
        var destino = atual + delta
        rascunho.move(atual, destino, 1)
        lista.currentIndex = destino
    }
    function salvar() {
        var chaves = []
        for (var indice = 0; indice < rascunho.count; indice++)
            chaves.push(rascunho.get(indice).chave)
        if (backend.salvarOrdemAbas(chaves)) accept()
        else erro = true
    }
}
