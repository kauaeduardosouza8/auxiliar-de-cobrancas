"""Conexão local com a extensão que navega uma aba já aberta do WhatsApp Web."""

import hmac
import json
from secrets import token_hex
from time import time

from PySide6.QtCore import QEventLoop, QObject, QTimer
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketServer
from shiboken6 import isValid


ORIGEM_EXTENSAO = "chrome-extension://gnjbdmcndhindejcagpigicdmlbnhaab"
PORTA = 47983


class WhatsAppChrome(QObject):
    def __init__(self, codigo, parent=None, porta=PORTA):
        super().__init__(parent)
        self._chave = bytes.fromhex(codigo)
        self._porta = porta
        self._cliente = None
        self._servidor = QWebSocketServer("Auxiliar de Cobranças", QWebSocketServer.NonSecureMode, self)
        self._servidor.originAuthenticationRequired.connect(self._validar_origem)
        self._servidor.newConnection.connect(self._receber_conexao)

    def iniciar(self):
        if not self._servidor.isListening() and not self._servidor.listen(QHostAddress.LocalHost, self._porta):
            raise RuntimeError("O canal com a extensão está ocupado. Feche as outras instâncias do Auxiliar e tente novamente.")

    def parar(self):
        self._servidor.close()
        if self._cliente is not None:
            self._cliente.close()

    @staticmethod
    def _validar_origem(requisicao):
        requisicao.setAllowed(requisicao.origin() == ORIGEM_EXTENSAO)

    def _prova(self, lado, desafio):
        return hmac.digest(self._chave, f"{lado}:{desafio}".encode("ascii"), "sha256").hex()

    def _receber_conexao(self):
        cliente = self._servidor.nextPendingConnection()
        cliente.setParent(self)
        cliente.setMaxAllowedIncomingMessageSize(2048)
        desafio = token_hex(16)
        prazo = QTimer(cliente)
        prazo.setSingleShot(True)
        prazo.timeout.connect(cliente.close)

        def desconectar():
            if self._cliente is cliente:
                self._cliente = None
            if isValid(cliente):
                cliente.deleteLater()

        def receber(texto):
            if self._cliente is cliente:
                if texto == "ping":
                    cliente.sendTextMessage("pong")
                return
            esperado = self._prova("extensao", desafio).encode("ascii")
            if (not self._servidor.isListening() or self._cliente is not None
                    or not hmac.compare_digest(esperado, texto.encode("utf-8"))):
                cliente.close()
                return
            prazo.stop()
            self._cliente = cliente
            cliente.sendTextMessage(self._prova("auxiliar", desafio))

        cliente.disconnected.connect(desconectar)
        cliente.textMessageReceived.connect(receber)
        prazo.start(3000)
        cliente.sendTextMessage(desafio)

    def abrir(self, endereco):
        cliente = self._cliente
        if cliente is None or not cliente.isValid():
            raise RuntimeError("Conecte a extensão Auxiliar de Cobranças no Chrome e tente novamente.")

        identificador = token_hex(16)
        resposta = None
        espera = QEventLoop()
        prazo = QTimer()
        prazo.setSingleShot(True)
        prazo.timeout.connect(espera.quit)

        def receber(texto):
            nonlocal resposta
            if texto == "pong":
                return
            try:
                mensagem = json.loads(texto)
            except ValueError:
                return
            if isinstance(mensagem, dict) and mensagem.get("id") == identificador:
                resposta = mensagem.get("resultado")
                espera.quit()

        cliente.textMessageReceived.connect(receber)
        cliente.disconnected.connect(espera.quit)
        try:
            cliente.sendTextMessage(json.dumps({
                "id": identificador, "url": endereco, "ate": int(time() * 1000) + 3000,
            }))
            prazo.start(3000)
            espera.exec(QEventLoop.ExcludeUserInputEvents)
        finally:
            if isValid(cliente):
                cliente.textMessageReceived.disconnect(receber)
                cliente.disconnected.disconnect(espera.quit)

        if resposta == "aberto":
            return
        if resposta == "sem_aba":
            raise RuntimeError("Abra o WhatsApp Web no perfil do Chrome que tem a extensão e tente novamente.")
        raise RuntimeError("O Chrome não confirmou a abertura da conversa. Confira a aba do WhatsApp Web e tente novamente.")
