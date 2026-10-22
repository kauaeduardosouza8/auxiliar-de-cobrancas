"""Cópias periódicas fora da thread da interface; cada cópia abre sua conexão SQLite."""
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Signal


class BackupsAutomaticos(QObject):
    falha = Signal(str)

    def __init__(self, banco, parent=None, intervalo_ms=15 * 60 * 1000):
        super().__init__(parent)
        self.banco = banco
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='backup-sqlite')
        self.pendente = None
        self.encerrado = False
        self.timer = QTimer(self)
        self.timer.setInterval(intervalo_ms)
        self.timer.timeout.connect(self.executar_agora)

    def iniciar(self):
        self.timer.start()

    def executar_agora(self):
        if self.encerrado or (self.pendente and not self.pendente.done()):
            return
        self.pendente = self.executor.submit(self.banco.criar_backup_automatico)
        self.pendente.add_done_callback(self._concluido)

    def _concluido(self, resultado):
        try:
            resultado.result()
        except Exception as exc:
            self.falha.emit(str(exc))

    def encerrar(self):
        self.encerrado = True
        self.timer.stop()
        self.executor.shutdown(wait=True)
