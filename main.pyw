"""Entrada oficial do Auxiliar de Cobranças em PySide6 + Qt Quick/QML."""
import ctypes
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, QUrl, Qt
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMessageBox

from app_paths import caminho_recurso, preparar_pastas_dados
from database import Banco
from qml_backend import InterfaceBackend
from backups_automaticos import BackupsAutomaticos

WINDOWS_APP_ID = "AuxiliarCobrancas.Desktop"
APP_TITLE = "Auxiliar de Cobranças"


def configurar_identidade_windows():
    """Define uma identidade estável antes de o Windows criar a janela da barra de tarefas."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    except (AttributeError, OSError):
        pass


def main():
    teste_inicializacao = "--smoke-test" in sys.argv
    criar_banco = "--criar-banco" in sys.argv
    argumentos_qt = [argumento for argumento in sys.argv if argumento not in {"--smoke-test", "--criar-banco"}]
    limite_smoke = None
    if teste_inicializacao:
        # Impede que um pacote defeituoso bloqueie indefinidamente a publicação.
        # O código 3 indica que a interface não concluiu a carga no prazo.
        limite_smoke = threading.Timer(20.0, lambda: os._exit(3))
        limite_smoke.daemon = True
        limite_smoke.start()
    configurar_identidade_windows()

    QQuickStyle.setStyle("FluentWinUI3")
    app = QApplication(argumentos_qt)
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName("AuxiliarCobrancas")
    caminho_icone = caminho_recurso("assets", "app_icon.ico")
    icone_aplicativo = QIcon(str(caminho_icone)) if caminho_icone.exists() else QIcon()
    if not icone_aplicativo.isNull():
        app.setWindowIcon(icone_aplicativo)

    try:
        pasta_dados = preparar_pastas_dados()
        banco = Banco(criar_se_ausente=criar_banco or (teste_inicializacao and bool(os.environ.get('AUXILIAR_COBRANCAS_DADOS'))),
                      backups_em_alteracoes=not teste_inicializacao)
        banco.criar_backup_automatico()
        # O teste de publicação não deve alterar os modelos ou a sessão do operador.
        config = QSettings(str(pasta_dados / "smoke-interface.ini"), QSettings.IniFormat) if teste_inicializacao else None
        backend = InterfaceBackend(banco, config=config)
        if not teste_inicializacao:
            backups = BackupsAutomaticos(banco, app)
            backups.falha.connect(lambda erro: backend.mensagem.emit(
                "Falha na cópia de segurança", "Não foi possível atualizar o backup automático. " + erro, True))
            backups.iniciar()
            app.aboutToQuit.connect(backups.encerrar)
    except Exception as exc:
        if not teste_inicializacao:
            QMessageBox.critical(None, "Erro ao iniciar", f"Não foi possível abrir o banco oficial:\n{exc}")
        return 1

    def atualizar_esquema_nativo():
        esquema = Qt.ColorScheme.Unknown
        if backend.temaVisual != "padrao":
            esquema = Qt.ColorScheme.Dark if backend.temaEscuro else Qt.ColorScheme.Light
        app.styleHints().setColorScheme(esquema)

    backend.temaAlterado.connect(atualizar_esquema_nativo)
    atualizar_esquema_nativo()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    qml_principal = Path(__file__).resolve().parent / "qml" / "Main.qml"
    engine.load(QUrl.fromLocalFile(str(qml_principal)))
    if not engine.rootObjects():
        return 2
    janela_principal = engine.rootObjects()[0]
    if not icone_aplicativo.isNull():
        # QML cria uma QQuickWindow própria; a atribuição direta evita que o
        # Windows perca o ícone ao materializar o botão da barra de tarefas.
        janela_principal.setIcon(icone_aplicativo)
    if teste_inicializacao:
        # Executa um ciclo real do Qt e encerra exclusivamente o processo
        # descartável de smoke test. Em pacotes PyInstaller, alguns plugins QML
        # podem manter o processo vivo durante a limpeza normal, apesar de a
        # interface já ter sido carregada com sucesso.
        QTimer.singleShot(0, lambda: os._exit(0))
        return app.exec()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
