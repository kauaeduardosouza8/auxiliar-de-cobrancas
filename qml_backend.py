"""Ponte segura entre as regras Python/SQLite e a interface QML."""
from __future__ import annotations

from datetime import date, datetime
import math
import json
import re
from secrets import token_hex
from string import Formatter
from uuid import uuid4
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication

from importers import (
    ErroPlanilha, data_pagamento_do_arquivo, importar_listagem, importar_pagamentos,
    ler_planilha, validar_periodo_pagamentos,
)
from whatsapp_chrome import WhatsAppChrome


class InterfaceBackend(QObject):
    dadosAlterados = Signal()
    paginaAlterada = Signal()
    ordemAbasAlterada = Signal()
    temaAlterado = Signal()
    personalizacaoAlterada = Signal()
    largurasAlteradas = Signal()
    listagemAbertaAlterada = Signal()
    listagemRecarregando = Signal()
    importacaoListagemPreparadaAlterada = Signal()
    clientesAlterados = Signal()
    clienteSelecionadoAlterado = Signal()
    pagamentosAlterados = Signal()
    importacaoPreparadaAlterada = Signal()
    mensagem = Signal(str, str, bool)
    centralAlterada = Signal()
    centralRecarregando = Signal()
    centralVisibilidadeAlterada = Signal()
    operacionalAlterada = Signal()
    indicadoresAlterados = Signal()
    atualizacoesAlteradas = Signal()
    motivosAlterados = Signal()
    mensagemWhatsAppPadraoAlterada = Signal()
    plataformaWhatsAppAlterada = Signal()
    dddPadraoAlterado = Signal()

    MENSAGEM_WHATSAPP_PADRAO = (
        "{saudacao}, {nome}. Tudo bem? Estamos entrando em contato para conversarmos "
        "sobre seu cadastro. Quando puder, por favor, responda a esta mensagem."
    )
    MODELO_PENDENCIAS = (
        "{saudacao}, {nome}. Tudo bem? Identificamos pendências na listagem {listagem} "
        "(referência {referencia}) e nas listagens anteriores abaixo, quando houver:\n\n"
        "{listagens_anteriores}\n\n"
        "Podemos conversar sobre a regularização? Se já realizou o pagamento, "
        "por favor, nos avise para conferirmos."
    )
    MODELO_MULTIPLAS_LISTAGENS = (
        "{saudacao}, {nome}. Tudo bem? Identificamos pendências no seu cadastro "
        "referentes a {meses_pendentes}.\n\n"
        "Estas são as listagens em aberto:\n{listagens_abertas}\n\n"
        "Podemos conversar sobre a regularização de todos os meses pendentes? "
        "Se já realizou algum pagamento, por favor, nos avise para conferirmos."
    )
    CAMPOS_WHATSAPP = {
        "saudacao", "nome", "nome_completo", "codigo", "cidade", "listagem", "referencia",
        "vencimento", "listagens_anteriores", "listagens_abertas", "quantidade_anteriores",
        "meses_pendentes", "datas_em_aberto", "quantidade_listagens",
        "agendamento", "data_carta", "situacao",
        "numero_parcela", "valor_parcela", "quantidade_parcelas", "data_negociacao",
    }
    LIMITE_MENSAGEM_WHATSAPP = 20000
    # A ordem também documenta a prioridade da escolha automática.
    SITUACOES_WHATSAPP = [
        {"id": "multiplas", "nome": "Várias listagens em aberto", "descricao": "Prioridade sobre as demais situações; reúne todos os meses pendentes."},
        {"id": "spc", "nome": "SPC / Advocacia", "descricao": "Uma listagem em aberto, na etapa SPC / Advocacia."},
        {"id": "negociacao_vencida", "nome": "Parcela em atraso", "descricao": "Negociação com parcela aberta vencida antes de hoje."},
        {"id": "negociacao", "nome": "Em negociação", "descricao": "Negociação sem parcela aberta em atraso."},
        {"id": "carta_enviada", "nome": "Carta enviada", "descricao": "Uma listagem na etapa Carta enviada."},
        {"id": "agendamento_vencido", "nome": "Pagamento agendado em atraso", "descricao": "Cobrança comum com agendamento anterior a hoje."},
        {"id": "agendado", "nome": "Pagamento agendado", "descricao": "Cobrança comum com agendamento para hoje ou para o futuro."},
        {"id": "cobranca", "nome": "Cobrança comum", "descricao": "Uma listagem, sem as situações anteriores; usa o modelo padrão."},
        {"id": "parcela_selecionada", "nome": "Parcela selecionada na Central", "descricao": "Modelo exclusivo do botão Enviar cobrança na aba Parcelas; usa a parcela selecionada."},
    ]
    MODELOS_SITUACOES_WHATSAPP = [
        {"id": "parcela_selecionada", "nome": "Lembrete da parcela selecionada", "texto": "Olá, {nome}. Tudo bem? Passando para lembrar da parcela nº {numero_parcela} do parcelamento realizado em {data_negociacao}, no valor de {valor_parcela}, com vencimento em {vencimento}, que consta em aberto. Se já realizou o pagamento, por favor, nos avise para conferirmos. Estamos à disposição."},
        {"id": "spc", "nome": "Contato sobre SPC / Advocacia", "texto": "Olá, {nome}. Gostaríamos de conversar sobre a pendência da listagem {listagem}, encaminhada ao SPC / Advocacia. Podemos verificar as opções de regularização? Se já realizou o pagamento, por favor, nos avise para conferirmos."},
        {"id": "negociacao_vencida", "nome": "Acompanhamento de parcela em atraso", "texto": "Olá, {nome}. Consta uma parcela em aberto da negociação referente à listagem {listagem}, com vencimento em {vencimento}. Podemos conferir a situação? Se já pagou, por favor, nos avise para verificarmos."},
        {"id": "negociacao", "nome": "Lembrete de negociação", "texto": "Olá, {nome}. Entramos em contato para acompanhar a negociação referente à listagem {listagem}. Vencimento da próxima parcela em aberto: {vencimento}. Se precisar conversar sobre o acordo, estamos à disposição."},
        {"id": "carta_enviada", "nome": "Retorno após carta enviada", "texto": "Olá, {nome}. Estamos entrando em contato sobre a carta enviada em {data_carta}, referente à listagem {listagem}. Podemos conversar sobre a regularização? Se já realizou o pagamento, por favor, nos avise para conferirmos."},
        {"id": "agendamento_vencido", "nome": "Retorno sobre pagamento agendado", "texto": "Olá, {nome}. Gostaríamos de conferir o pagamento agendado para {agendamento}, referente à listagem {listagem}. Você conseguiu realizá-lo? Se precisar ajustar a data, por favor, fale conosco."},
        {"id": "agendado", "nome": "Lembrete de pagamento agendado", "texto": "Olá, {nome}. Passando para lembrar do pagamento agendado para {agendamento}, referente à listagem {listagem}. Se já realizou o pagamento, por favor, nos avise para conferirmos. Obrigado!"},
    ]

    def _telefones_do_registro(self, registro):
        return [
            telefone for telefone in self.banco.normalizar_telefones(
                registro.get("telefone"), registro.get("telefone_2"),
                registro.get("telefone_3")
            ) if telefone
        ]

    def _indicadores_telefone(self, registro):
        telefones = self._telefones_do_registro(registro)
        # Anatel: fixos têm oito dígitos e começam com 2, 3, 4 ou 5 (com ou sem DDD).
        # É uma identificação pelo formato, sem inferir uso residencial ou WhatsApp.
        return {
            "semTelefone": not bool(telefones),
            "somenteTelefoneFixo": bool(telefones) and all(
                re.fullmatch(r"(?:[1-9]{2})?[2-5][0-9]{7}", telefone) is not None
                for telefone in telefones
            ),
        }

    PAGINAS = [
        {"key": "listagens", "label": "Listagens", "short": "LI", "index": 0},
        {"key": "pagamentos", "label": "Pagamentos", "short": "PG", "index": 1},
        {"key": "cartas", "label": "Cartas enviadas", "short": "CT", "index": 2},
        {"key": "negociacoes", "label": "Negociações", "short": "NG", "index": 3},
        {"key": "spc", "label": "SPC / Advocacia", "short": "SP", "index": 4},
        {"key": "clientes", "label": "Clientes", "short": "CL", "index": 5},
        {"key": "indicadores", "label": "Indicadores", "short": "IN", "index": 6},
        {"key": "mensagens", "label": "Mensagens", "short": "MS", "index": 7},
    ]

    SUBTITULOS = {
        "listagens": "Consulte as carteiras mensais e seus clientes",
        "pagamentos": "Conferência e classificação de pagamentos",
        "cartas": "Sugestões de envio, cartas registradas e prazos para SPC",
        "negociacoes": "Acordos, parcelas e vencimentos",
        "spc": "Sugestões e encaminhamentos para SPC e advocacia",
        "clientes": "Cadastro e histórico consolidado",
        "indicadores": "Evolução da operação de cobrança",
        "mensagens": "Modelos de mensagem e escolha automática por situação do cliente",
    }
    ETAPAS_SUGESTOES = {"cartas": "carta_enviada", "spc": "spc"}
    TEMAS_VISUAIS = {
        "padrao": {"nome": "Padrão"},
        "distrito_neon": {
            "nome": "Distrito Neon", "escuro": True, "fonte": "Consolas", "cantos": 0.12,
            "cores": {
                "bg": "#10121b", "surface": "#171820", "surface2": "#171820",
                "field": "#242829", "border": "#455234", "text": "#f0f2de",
                "muted": "#b0b5a6", "accent": "#c9fc62", "selected": "#455234",
                "danger": "#ff969f", "success": "#b4dc91", "nav": "#15151b",
                "onAccent": "#10121b", "title": "#c9fc62",
                "header": "#c9fc62", "headerText": "#10121b", "headerSorted": "#10121b",
                "rowAlternate": "#242829",
            },
        },
        "codice_real": {
            "nome": "Códice Real", "escuro": False, "fonte": "Georgia", "cantos": 0.32,
            "cores": {
                "bg": "#f3ead8", "surface": "#fffaee", "surface2": "#f3ead8",
                "field": "#f0e1c4", "border": "#cbbba6", "text": "#2c221b",
                "muted": "#645447", "accent": "#78392e", "selected": "#e9d5c4",
                "danger": "#962f37", "success": "#306447", "nav": "#392725",
                "navText": "#fffaee", "navMuted": "#e0cdbc", "navAccent": "#f0c8a9",
                "navBorder": "#775d54", "navHover": "#503832", "navSelected": "#78392e",
                "navButtonHover": "#503832",
                "onAccent": "#fffaee", "header": "#f0e1c4",
                "headerText": "#564437", "headerSorted": "#78392e",
                "rowSelected": "#78392e", "onRowSelected": "#fffaee", "rowAlternate": "#f0e1c4",
            },
        },
    }

    def __init__(self, banco, parent=None, config=None, abrir_url=None):
        super().__init__(parent)
        self.banco = banco
        self.config = config if config is not None else QSettings("AuxiliarCobrancasQML", "Interface")
        self._abrir_url = abrir_url
        self._whatsapp_chrome = None
        plataforma = str(self.config.value("whatsapp/plataforma", "web"))
        self._plataforma_whatsapp = plataforma if plataforma in ("web", "desktop", "chrome") else "web"
        self._pagina = 0
        self._paginas_ordenadas = self._ordenar_paginas(self.config.value("ordem_abas"))
        self._escuro = self.config.value("tema_escuro", True, type=bool)
        tema_visual = self.config.value("tema_visual", "padrao", type=str)
        self._tema_visual = tema_visual if tema_visual in self.TEMAS_VISUAIS else "padrao"
        self._destaque = self.config.value("cor_destaque", "#74c7b2")
        self._densidade = self.config.value("densidade", "compacta")
        self._mensagem_whatsapp_padrao = str(
            self.config.value("whatsapp/mensagem_padrao", self.MENSAGEM_WHATSAPP_PADRAO)
            or self.MENSAGEM_WHATSAPP_PADRAO
        ).strip()
        self._modelos_whatsapp = [
            {"id": "padrao", "nome": "Mensagem padrão", "texto": self._mensagem_whatsapp_padrao},
            {"id": "anteriores", "nome": "Cobrança com listagens anteriores", "texto": self.MODELO_PENDENCIAS},
            {"id": "multiplas", "nome": "Cobrança de todos os meses em aberto", "texto": self.MODELO_MULTIPLAS_LISTAGENS},
        ]
        self._modelos_whatsapp.extend(dict(m) for m in self.MODELOS_SITUACOES_WHATSAPP)
        # Atualiza apenas os textos originais; modelos personalizados continuam intactos.
        originais = {m["id"]: m["texto"] for m in self._modelos_whatsapp}
        originais["padrao"] = self.MENSAGEM_WHATSAPP_PADRAO
        salvos = self.config.value("whatsapp/modelos", "")
        if salvos:
            try:
                salvos = json.loads(str(salvos))
            except (ValueError, TypeError):
                salvos = []
            for modelo in salvos if isinstance(salvos, list) else []:
                try:
                    self._validar_modelo_whatsapp(modelo["texto"])
                    if not modelo.get("id") or not modelo.get("nome"):
                        continue
                    self._modelos_whatsapp = [m for m in self._modelos_whatsapp if m["id"] != modelo["id"]]
                    self._modelos_whatsapp.append({k: str(modelo[k]) for k in ("id", "nome", "texto")})
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue  # Um modelo inválido não descarta os demais textos salvos.
        for modelo in self._modelos_whatsapp:
            original = originais.get(modelo["id"], "")
            if modelo["texto"] in (original, original.replace("{saudacao}", "Olá")):
                modelo["texto"] = re.sub(r"^Olá(?=,)", "{saudacao}", original)
        try:
            excluidos = json.loads(str(self.config.value("whatsapp/modelos_excluidos", "[]")))
        except (ValueError, TypeError):
            excluidos = []
        self._modelos_whatsapp_excluidos = {m for m in excluidos if isinstance(m, str)} if isinstance(excluidos, list) else set()
        ativos = [m for m in self._modelos_whatsapp if m["id"] not in self._modelos_whatsapp_excluidos]
        # A interface impede excluir o último modelo. Recupera um padrão se a configuração estiver corrompida.
        self._modelos_whatsapp = ativos or self._modelos_whatsapp[:1]
        self._modelos_whatsapp_excluidos.difference_update(m["id"] for m in self._modelos_whatsapp)
        ids = {m["id"] for m in self._modelos_whatsapp}
        inicial = "padrao" if self.config.contains("whatsapp/mensagem_padrao") else "anteriores"
        if inicial not in ids:
            inicial = self._modelos_whatsapp[0]["id"]
        self._modelo_whatsapp_padrao = str(self.config.value("whatsapp/modelo_padrao", inicial))
        if not any(m["id"] == self._modelo_whatsapp_padrao for m in self._modelos_whatsapp):
            self._modelo_whatsapp_padrao = inicial
        self._mensagem_whatsapp_padrao = next(m["texto"] for m in self._modelos_whatsapp if m["id"] == self._modelo_whatsapp_padrao)
        self._regras_whatsapp = {s["id"]: s["id"] if s["id"] in ids else self._modelo_whatsapp_padrao
                                for s in self.SITUACOES_WHATSAPP if s["id"] != "cobranca"}
        try:
            regras = json.loads(str(self.config.value("whatsapp/regras_situacao", "{}")))
            ids = {m["id"] for m in self._modelos_whatsapp}
            if isinstance(regras, dict):
                self._regras_whatsapp.update({k: v for k, v in regras.items()
                                             if k in self._regras_whatsapp and isinstance(v, str) and v in ids})
        except (ValueError, TypeError):
            pass
        self._whatsapp_pendente = None
        self._whatsapp_previa = None
        self._whatsapp_parcela_previa = None
        self._whatsapp_parcela_pendente = None
        self._listagens = []
        self._metricas = {}
        self._clientes_listagem = []
        self._listagem_aberta = {}
        self._preview_importacao_listagem = {}
        self._registros_clientes = {}
        self._clientes = []
        self._ultimo_termo_clientes = ""
        self._cliente_selecionado = {}
        self._vinculos_cliente = []
        self._pagamentos_pendentes = []
        self._pagamentos_especiais = []
        self._pagamentos_classificados = []
        self._pagamentos_totais = []
        self._inicio_liberacoes = ""
        self._importacoes_pagamentos = []
        self._preview_importacao = {}
        self._registros_pagamentos = {}
        self._registros_pagamentos_classificados = {}
        self._central_aberta = False
        self._central_cliente = {}
        self._central_cobrancas = []
        self._central_eventos = []
        self._central_promessas = []
        self._central_negociacao = {}
        self._central_parcelas = []
        self._central_resumo_exclusao = {}
        self._operacional_chave = ""
        self._operacional_registros = []
        self._operacional_sugestoes = []
        self._operacional_metricas = {}
        self._indicadores_completos = {}
        self._indicadores_listagens = []
        self._indicadores_serie = []
        self._atualizacoes_data = ""
        self._atualizacoes_registros = []
        self._atualizacoes_metricas = {}
        self.atualizar()
        self.buscarClientes("")
        self.atualizarPagamentos()
        if self._plataforma_whatsapp == "chrome":
            try:
                self._iniciar_whatsapp_chrome()
            except RuntimeError:
                pass  # A abertura da conversa tenta novamente e exibe a falha, se persistir.

    @Property("QVariantList", notify=ordemAbasAlterada)
    def paginas(self):
        return self._paginas_ordenadas

    @Property("QVariantList", constant=True)
    def paginasPadrao(self):
        return self.PAGINAS

    @Property(str, notify=paginaAlterada)
    def chavePaginaAtual(self):
        return self.PAGINAS[self._pagina]["key"]

    @Property(int, notify=paginaAlterada)
    def paginaAtual(self):
        return self._pagina

    @Property(str, notify=paginaAlterada)
    def tituloAtual(self):
        return self.PAGINAS[self._pagina]["label"]

    @Property(str, notify=paginaAlterada)
    def subtituloAtual(self):
        return self.SUBTITULOS[self.PAGINAS[self._pagina]["key"]]

    @Property(bool, notify=temaAlterado)
    def temaEscuro(self):
        return self.TEMAS_VISUAIS[self._tema_visual].get("escuro", self._escuro)

    @Property("QVariantList", constant=True)
    def temasVisuais(self):
        return [{"id": chave, "nome": tema["nome"]} for chave, tema in self.TEMAS_VISUAIS.items()]

    @Property(str, notify=temaAlterado)
    def temaVisual(self):
        return self._tema_visual

    @Property(str, notify=temaAlterado)
    def fonteTitulos(self):
        return self.TEMAS_VISUAIS[self._tema_visual].get("fonte", "Segoe UI Variable Display")

    @Property(str, notify=temaAlterado)
    def fonteTexto(self):
        return "Segoe UI Variable" if self._tema_visual == "padrao" else "Segoe UI"

    @Property(float, notify=temaAlterado)
    def escalaCantos(self):
        return self.TEMAS_VISUAIS[self._tema_visual].get("cantos", 1.0)

    @Property("QVariantMap", notify=personalizacaoAlterada)
    def cores(self):
        escuro = self.temaEscuro
        if escuro:
            paleta = {
                "bg": "#0d1119", "surface": "#151b26", "surface2": "#1b2331",
                "border": "#293346", "text": "#f4f7fb", "muted": "#9aa7bd",
                "selected": "#243449",
                "danger": "#ff8b96", "success": "#79d5a7", "shadow": "#70000000",
            }
        else:
            paleta = {
                "bg": "#edf1f6", "surface": "#ffffff", "surface2": "#f5f7fa",
                "border": "#d8dee9", "text": "#202735", "muted": "#68758a",
                "selected": "#e3ebf3",
                "danger": "#b42334", "success": "#257a51", "shadow": "#24000000",
            }
        personalizadas = self.TEMAS_VISUAIS[self._tema_visual].get("cores", {})
        paleta["accent"] = QColor(self._destaque).name()
        paleta.update(personalizadas)
        suave = QColor(paleta["accent"])
        suave.setAlpha(48 if escuro else 32)
        return {
            "accentSoft": suave.name(QColor.NameFormat.HexArgb),
            "onAccent": "#10201d" if escuro else "#ffffff",
            "title": paleta["text"], "field": paleta["surface2"],
            "nav": paleta["surface"], "navText": paleta["text"], "navMuted": paleta["muted"],
            "navAccent": paleta["accent"], "navBorder": paleta["border"],
            "navHover": paleta["surface2"], "navSelected": paleta["selected"],
            "navButtonHover": paleta["selected"],
            "header": "transparent", "headerText": paleta["muted"], "headerSorted": paleta["accent"],
            "rowSelected": paleta["selected"], "onRowSelected": "", "rowAlternate": "transparent",
            **paleta,
            "fieldPanel": paleta.get("field", paleta["surface"]),
        }

    @Property("QVariantList", notify=dadosAlterados)
    def listagens(self):
        return self._listagens

    @Property("QVariantMap", notify=dadosAlterados)
    def metricas(self):
        return self._metricas

    @Property("QVariantList", notify=listagemAbertaAlterada)
    def clientesListagem(self):
        return self._clientes_listagem

    @Property("QVariantMap", notify=listagemAbertaAlterada)
    def listagemAberta(self):
        return self._listagem_aberta

    @Property("QVariantMap", notify=importacaoListagemPreparadaAlterada)
    def previewImportacaoListagem(self):
        return self._preview_importacao_listagem

    @Property("QVariantList", notify=motivosAlterados)
    def motivosExclusao(self):
        return self.banco.motivos()

    @Property(str, notify=mensagemWhatsAppPadraoAlterada)
    def mensagemWhatsAppPadrao(self):
        return self._mensagem_whatsapp_padrao

    @Property(str, notify=plataformaWhatsAppAlterada)
    def plataformaWhatsApp(self):
        return self._plataforma_whatsapp

    @Slot(str, result=bool)
    def definirPlataformaWhatsApp(self, plataforma):
        try:
            if plataforma not in ("web", "desktop", "chrome"):
                raise ValueError("Selecione uma das opções do WhatsApp.")
            if plataforma == "chrome":
                self._iniciar_whatsapp_chrome()
            self._gravar_configuracao_whatsapp({"whatsapp/plataforma": plataforma})
            if plataforma != "chrome" and self._whatsapp_chrome is not None:
                self._whatsapp_chrome.parar()
            self._plataforma_whatsapp = plataforma
            self.plataformaWhatsAppAlterada.emit()
            return True
        except Exception as exc:
            if self._plataforma_whatsapp != "chrome" and self._whatsapp_chrome is not None:
                self._whatsapp_chrome.parar()
            self.mensagem.emit("Não foi possível salvar a plataforma", str(exc), True)
            return False

    def _iniciar_whatsapp_chrome(self):
        chave = "whatsapp/codigo_extensao_chrome"
        codigo = self.config.value(chave, "", type=str)
        if self._whatsapp_chrome is None:
            if not re.fullmatch(r"[0-9a-f]{48}", codigo):
                codigo = token_hex(24)
                self._gravar_configuracao_whatsapp({chave: codigo})
            self._whatsapp_chrome = WhatsAppChrome(codigo, self)
        self._whatsapp_chrome.iniciar()
        return codigo

    @Slot()
    def copiarCodigoWhatsAppChrome(self):
        try:
            codigo = self._iniciar_whatsapp_chrome()
            QGuiApplication.clipboard().setText(codigo)
            self.mensagem.emit("Código copiado", "Cole o código na extensão Auxiliar de Cobranças no Chrome.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível conectar ao Chrome", str(exc), True)

    def _abrir_conversa_whatsapp(self, numero, texto):
        plataforma = self._plataforma_whatsapp
        parametros = f"phone={numero}&text={quote(texto, safe='')}"
        if plataforma == "chrome":
            self._iniciar_whatsapp_chrome()
            self._whatsapp_chrome.abrir(f"https://web.whatsapp.com/send?{parametros}")
            return plataforma
        if plataforma == "web":
            endereco = f"https://web.whatsapp.com/send?{parametros}"
            erro = "Não foi possível abrir o WhatsApp Web. Verifique o navegador padrão do Windows."
        elif plataforma == "desktop":
            endereco = f"whatsapp://send?{parametros}"
            erro = ("Não foi possível abrir o WhatsApp Desktop. Instale o aplicativo e confira "
                    "se o Windows o associou aos links WHATSAPP em Aplicativos padrão. "
                    "A plataforma não foi trocada automaticamente.")
        else:
            raise ValueError("Selecione uma das opções do WhatsApp.")
        abrir_url = self._abrir_url or QDesktopServices.openUrl
        if not abrir_url(QUrl.fromEncoded(endereco.encode("ascii"))):
            raise RuntimeError(erro)
        return plataforma

    @Property("QVariantList", notify=mensagemWhatsAppPadraoAlterada)
    def modelosWhatsApp(self):
        return self._modelos_whatsapp

    @Property(str, notify=mensagemWhatsAppPadraoAlterada)
    def modeloWhatsAppPadrao(self):
        return self._modelo_whatsapp_padrao

    @Property("QVariantList", constant=True)
    def situacoesWhatsApp(self):
        return self.SITUACOES_WHATSAPP

    @Property("QVariantMap", notify=mensagemWhatsAppPadraoAlterada)
    def regrasWhatsApp(self):
        return dict(self._regras_whatsapp, cobranca=self._modelo_whatsapp_padrao)

    @Property("QStringList", constant=True)
    def camposWhatsApp(self):
        return sorted(self.CAMPOS_WHATSAPP)

    @Property(int, constant=True)
    def limiteMensagemWhatsApp(self):
        return self.LIMITE_MENSAGEM_WHATSAPP

    @Property(QUrl, constant=True)
    def arquivoSessaoInterface(self):
        # Testes e smoke usam INI isolado; a execução normal mantém o registro do Windows.
        return QUrl.fromLocalFile(self.config.fileName()) if self.config.format() == QSettings.IniFormat else QUrl()

    @Property("QVariantList", notify=clientesAlterados)
    def clientes(self):
        return self._clientes

    @Property("QVariantMap", notify=clienteSelecionadoAlterado)
    def clienteSelecionado(self):
        return self._cliente_selecionado

    @Property("QVariantList", notify=clienteSelecionadoAlterado)
    def vinculosCliente(self):
        return self._vinculos_cliente

    @Property("QVariantList", notify=pagamentosAlterados)
    def pagamentosPendentes(self):
        return self._pagamentos_pendentes

    @Property("QVariantList", notify=pagamentosAlterados)
    def pagamentosEspeciais(self):
        return self._pagamentos_especiais

    @Property("QVariantList", notify=pagamentosAlterados)
    def pagamentosClassificados(self):
        return self._pagamentos_classificados

    @Property("QVariantList", notify=pagamentosAlterados)
    def pagamentosTotais(self):
        return self._pagamentos_totais

    @Property(str, notify=pagamentosAlterados)
    def pagamentosTotaisInicio(self):
        return self._inicio_liberacoes

    @Property("QVariantList", notify=pagamentosAlterados)
    def importacoesPagamentos(self):
        return self._importacoes_pagamentos

    @Property("QVariantMap", notify=importacaoPreparadaAlterada)
    def previewImportacao(self):
        return self._preview_importacao

    @Property(bool, notify=centralVisibilidadeAlterada)
    def centralAberta(self):
        return self._central_aberta

    @Property("QVariantMap", notify=centralAlterada)
    def centralCliente(self):
        return self._central_cliente

    @Property("QVariantList", notify=centralAlterada)
    def centralCobrancas(self):
        return self._central_cobrancas

    @Property("QVariantList", notify=centralAlterada)
    def centralEventos(self):
        return self._central_eventos

    @Property("QVariantList", notify=centralAlterada)
    def centralPromessas(self):
        return self._central_promessas

    @Property("QVariantMap", notify=centralAlterada)
    def centralNegociacao(self):
        return self._central_negociacao

    @Property("QVariantList", notify=centralAlterada)
    def centralParcelas(self):
        return self._central_parcelas

    @Property("QVariantMap", notify=centralAlterada)
    def centralResumoExclusao(self):
        return self._central_resumo_exclusao

    @Property(str, notify=operacionalAlterada)
    def operacionalChave(self):
        return self._operacional_chave

    @Property("QVariantList", notify=operacionalAlterada)
    def operacionalRegistros(self):
        return self._operacional_registros

    @Property("QVariantList", notify=operacionalAlterada)
    def operacionalSugestoes(self):
        return self._operacional_sugestoes

    @Property(int, constant=True)
    def prazoCartaSpcPadrao(self):
        return self.banco.PRAZO_CARTA_SPC_DIAS

    @Property("QVariantMap", notify=operacionalAlterada)
    def operacionalMetricas(self):
        return self._operacional_metricas

    @Property("QVariantMap", notify=indicadoresAlterados)
    def indicadoresCompletos(self):
        return self._indicadores_completos

    @Property("QVariantList", notify=indicadoresAlterados)
    def indicadoresListagens(self):
        return self._indicadores_listagens

    @Property("QVariantList", notify=indicadoresAlterados)
    def indicadoresSerie(self):
        return self._indicadores_serie

    @Property(str, notify=atualizacoesAlteradas)
    def atualizacoesData(self):
        return self._atualizacoes_data

    @Property("QVariantList", notify=atualizacoesAlteradas)
    def atualizacoesRegistros(self):
        return self._atualizacoes_registros

    @Property("QVariantMap", notify=atualizacoesAlteradas)
    def atualizacoesMetricas(self):
        return self._atualizacoes_metricas

    @Property(str, notify=personalizacaoAlterada)
    def corDestaque(self):
        return self.cores["accent"]

    @Property(str, notify=personalizacaoAlterada)
    def densidade(self):
        return self._densidade

    @Property(str, notify=dddPadraoAlterado)
    def dddPadrao(self):
        return self.banco.ddd_padrao

    @Slot(str, result=bool)
    def definirDddPadrao(self, ddd):
        try:
            anterior = self.banco.ddd_padrao
            novo = self.banco.definir_ddd_padrao(ddd)
            if novo != anterior:
                self.dddPadraoAlterado.emit()
                self._recarregar_listagem_aberta()
                self.atualizarPagamentos()
                self.buscarClientes(self._ultimo_termo_clientes)
                if self._cliente_selecionado.get("id"):
                    self.selecionarCliente(int(self._cliente_selecionado["id"]))
                if self._operacional_chave:
                    self.carregarEtapaOperacional(self._operacional_chave)
                if self._central_aberta and self._central_cliente.get("vinculoId"):
                    self._carregar_central(int(self._central_cliente["vinculoId"]))
            resumo = (
                f"Telefones de 8 ou 9 dígitos usarão o DDD {novo}."
                if novo else "Nenhum DDD automático será adicionado a telefones sem código de área."
            )
            self.mensagem.emit("DDD padrão atualizado", resumo, False)
            return True
        except Exception as exc:
            self.mensagem.emit("DDD padrão inválido", str(exc), True)
            return False

    @Property(int, notify=personalizacaoAlterada)
    def alturaLinha(self):
        return {"compacta": 44, "padrao": 52, "ampla": 60}.get(self._densidade, 44)

    @Slot(str, int, result=int)
    def larguraColuna(self, chave, padrao):
        return max(50, int(self.config.value(f"colunas/{chave}", padrao)))

    @Slot(str, int)
    def definirLarguraColuna(self, chave, largura):
        largura = max(50, min(900, int(largura)))
        self.config.setValue(f"colunas/{chave}", largura)
        self.config.sync()
        self.largurasAlteradas.emit()

    @Slot(int)
    def selecionarPagina(self, indice):
        if 0 <= indice < len(self.PAGINAS) and indice != self._pagina:
            self._pagina = indice
            self.paginaAlterada.emit()
            self._atualizar_contexto_pagina()

    @Slot(str)
    def selecionarPaginaPorChave(self, chave):
        pagina = next((pagina for pagina in self.PAGINAS if pagina["key"] == chave), None)
        if pagina is not None:
            self.selecionarPagina(pagina["index"])

    def _ordenar_paginas(self, chaves):
        restantes = {pagina["key"]: pagina for pagina in self.PAGINAS}
        ordenadas = []
        if isinstance(chaves, list):
            for chave in chaves:
                if isinstance(chave, str) and chave in restantes:
                    ordenadas.append(restantes.pop(chave))
        return ordenadas + list(restantes.values())

    @Slot("QStringList", result=bool)
    def salvarOrdemAbas(self, chaves):
        paginas = self._ordenar_paginas(chaves)
        if chaves != [pagina["key"] for pagina in paginas]:
            return False
        if paginas == self._paginas_ordenadas:
            return True
        anterior = self.config.value("ordem_abas")
        self.config.setValue("ordem_abas", chaves)
        self.config.sync()
        if self.config.status() != QSettings.Status.NoError:
            if anterior is None:
                self.config.remove("ordem_abas")
            else:
                self.config.setValue("ordem_abas", anterior)
            return False
        self._paginas_ordenadas = paginas
        self.ordemAbasAlterada.emit()
        return True

    @Slot()
    def alternarTema(self):
        if self._tema_visual != "padrao":
            return
        self._escuro = not self._escuro
        self.config.setValue("tema_escuro", self._escuro)
        self.config.sync()
        self.temaAlterado.emit()
        self.personalizacaoAlterada.emit()

    @Slot(str)
    def definirTemaVisual(self, tema):
        if tema not in self.TEMAS_VISUAIS or tema == self._tema_visual:
            return
        self._tema_visual = tema
        self.config.setValue("tema_visual", tema)
        self.config.sync()
        self.temaAlterado.emit()
        self.personalizacaoAlterada.emit()

    @Slot(str)
    def definirCorDestaque(self, cor):
        if self._tema_visual != "padrao":
            return
        escolhida = QColor(cor)
        if not escolhida.isValid():
            return
        self._destaque = escolhida.name()
        self.config.setValue("cor_destaque", self._destaque)
        self.config.sync()
        self.personalizacaoAlterada.emit()

    @Slot(str)
    def definirDensidade(self, densidade):
        if densidade not in {"compacta", "padrao", "ampla"}:
            return
        self._densidade = densidade
        self.config.setValue("densidade", densidade)
        self.config.sync()
        self.personalizacaoAlterada.emit()

    @Slot(str, result=bool)
    def salvarMensagemWhatsAppPadrao(self, mensagem):
        return self.salvarModeloWhatsApp("padrao", "Mensagem padrão", mensagem, True)

    @classmethod
    def _validar_modelo_whatsapp(cls, texto):
        if not str(texto or "").strip():
            raise ValueError("Escreva o texto do modelo.")
        if len(texto) > 1200:
            raise ValueError("O modelo deve ter no máximo 1.200 caracteres antes do preenchimento.")
        for _, campo, formato, conversao in Formatter().parse(texto):
            if campo is not None and (campo not in cls.CAMPOS_WHATSAPP or formato or conversao):
                raise ValueError("Campo inválido: {" + campo + "}. Use os campos apresentados na tela.")

    @Slot(str, str, str, bool, result=bool)
    def salvarModeloWhatsApp(self, modelo_id, nome, texto, padrao):
        try:
            texto, nome = str(texto or "").strip(), str(nome or "").strip()
            self._validar_modelo_whatsapp(texto)
            if not nome or len(nome) > 80:
                raise ValueError("Informe um nome para o modelo com até 80 caracteres.")
            if modelo_id and not any(m["id"] == modelo_id for m in self._modelos_whatsapp):
                raise ValueError("Modelo não encontrado. Reabra a configuração.")
            if any(m["nome"].casefold() == nome.casefold() and m["id"] != modelo_id for m in self._modelos_whatsapp):
                raise ValueError("Já existe um modelo com esse nome.")
            modelo_id = modelo_id or uuid4().hex
            modelos = [dict(m) for m in self._modelos_whatsapp]
            modelo = next((m for m in modelos if m["id"] == modelo_id), None)
            if modelo is None:
                modelo = {"id": modelo_id}
                modelos.append(modelo)
            modelo.update(nome=nome, texto=texto)
            valores = {"whatsapp/modelos": json.dumps(modelos, ensure_ascii=False)}
            if padrao:
                valores["whatsapp/modelo_padrao"] = modelo_id
            if padrao or modelo_id == self._modelo_whatsapp_padrao:
                valores["whatsapp/mensagem_padrao"] = texto
            self._gravar_configuracao_whatsapp(valores)
            self._modelos_whatsapp = modelos
            if padrao:
                self._modelo_whatsapp_padrao = modelo_id
            if padrao or modelo_id == self._modelo_whatsapp_padrao:
                self._mensagem_whatsapp_padrao = texto
            self.mensagemWhatsAppPadraoAlterada.emit()
            self.mensagem.emit("Modelo salvo", "O modelo está disponível nas próximas cobranças.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível salvar o modelo", str(exc), True)
            return False

    @Slot(str, result=bool)
    def excluirModeloWhatsApp(self, modelo_id):
        try:
            if not any(m["id"] == modelo_id for m in self._modelos_whatsapp):
                raise ValueError("Modelo não encontrado. Selecione um modelo salvo.")
            if len(self._modelos_whatsapp) <= 1:
                raise ValueError("Mantenha pelo menos um modelo de mensagem. Crie outro antes de excluir este.")
            modelos = [dict(m) for m in self._modelos_whatsapp if m["id"] != modelo_id]
            padrao = self._modelo_whatsapp_padrao
            if padrao == modelo_id:
                padrao = next((m["id"] for m in modelos if m["id"] == "padrao"), modelos[0]["id"])
            texto = next(m["texto"] for m in modelos if m["id"] == padrao)
            regras = {k: padrao if v == modelo_id else v for k, v in self._regras_whatsapp.items()}
            excluidos = self._modelos_whatsapp_excluidos | {modelo_id}
            valores = {
                "whatsapp/modelos": json.dumps(modelos, ensure_ascii=False),
                # Os modelos iniciais são mesclados aos salvos; memorize exclusões para não recriá-los.
                "whatsapp/modelos_excluidos": json.dumps(sorted(excluidos), ensure_ascii=False),
                "whatsapp/modelo_padrao": padrao,
                "whatsapp/mensagem_padrao": texto,
                "whatsapp/regras_situacao": json.dumps(regras, ensure_ascii=False),
            }
            if self.config.value("whatsapp/ultimo_modelo_envio", "") == modelo_id:
                valores["whatsapp/ultimo_modelo_envio"] = ""
            self._gravar_configuracao_whatsapp(valores)
            self._modelos_whatsapp = modelos
            self._modelos_whatsapp_excluidos = excluidos
            self._modelo_whatsapp_padrao = padrao
            self._mensagem_whatsapp_padrao = texto
            self._regras_whatsapp = regras
            if self._whatsapp_previa and self._whatsapp_previa["modeloId"] == modelo_id:
                self._whatsapp_previa = None
            # O envio pendente e o histórico guardam snapshots, independentes do modelo salvo.
            self.mensagemWhatsAppPadraoAlterada.emit()
            self.mensagem.emit("Modelo excluído", "O modelo foi excluído. O histórico de cobranças foi preservado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir o modelo", str(exc), True)
            return False

    def _gravar_configuracao_whatsapp(self, valores):
        anteriores = {k: (self.config.contains(k), self.config.value(k)) for k in valores}
        try:
            for chave, valor in valores.items():
                self.config.setValue(chave, valor)
            self.config.sync()
            if self.config.status() != QSettings.Status.NoError:
                raise RuntimeError("Não foi possível gravar a configuração das mensagens.")
        except Exception:
            # Evita que um salvamento recusado permaneça no cache e seja gravado ao sair.
            for chave, (existia, valor) in anteriores.items():
                if existia:
                    self.config.setValue(chave, valor)
                else:
                    self.config.remove(chave)
            self.config.sync()
            raise

    @Slot("QVariantMap", result=bool)
    def salvarRegrasWhatsApp(self, regras):
        try:
            esperadas = {s["id"] for s in self.SITUACOES_WHATSAPP}
            ids = {m["id"] for m in self._modelos_whatsapp}
            if set(regras) != esperadas or any(not isinstance(v, str) or v not in ids for v in regras.values()):
                raise ValueError("Selecione um modelo válido para cada situação.")
            padrao = regras["cobranca"]
            texto = next(m["texto"] for m in self._modelos_whatsapp if m["id"] == padrao)
            especificas = {k: v for k, v in regras.items() if k != "cobranca"}
            # Salvar o padrão legado não deve alterar o texto do modelo de id 'padrao'.
            self._gravar_configuracao_whatsapp({
                "whatsapp/modelos": json.dumps(self._modelos_whatsapp, ensure_ascii=False),
                "whatsapp/regras_situacao": json.dumps(especificas, ensure_ascii=False),
                "whatsapp/modelo_padrao": padrao,
                "whatsapp/mensagem_padrao": texto,
            })
            self._regras_whatsapp = especificas
            self._modelo_whatsapp_padrao = padrao
            self._mensagem_whatsapp_padrao = texto
            self.mensagemWhatsAppPadraoAlterada.emit()
            self.mensagem.emit("Regras salvas", "A escolha por situação será usada quando não houver um último modelo de envio salvo.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível salvar as regras", str(exc), True)
            return False

    def _situacao_whatsapp(self, registro):
        if len(registro["listagens_abertas"]) > 1:
            return "multiplas"
        etapa = registro.get("etapa_cobranca")
        if etapa == "spc":
            return "spc"
        if etapa == "negociacao":
            atual = next(r for r in registro["listagens_abertas"] if r["vinculo_id"] == registro["vinculo_id"])
            return "negociacao_vencida" if atual.get("vencimento") and atual["vencimento"] < date.today().isoformat() else "negociacao"
        if etapa == "carta_enviada":
            return "carta_enviada"
        agendado = registro.get("agendado_para")
        if agendado:
            return "agendamento_vencido" if agendado < date.today().isoformat() else "agendado"
        return "cobranca"

    @Slot(str, str, result="QVariantMap")
    def previaModeloWhatsApp(self, texto, situacao):
        """Prévia fictícia: não consulta clientes nem prepara/registra um envio."""
        try:
            self._validar_modelo_whatsapp(texto)
            rotulo = next(s["nome"] for s in self.SITUACOES_WHATSAPP if s["id"] == situacao)
            multiplas = situacao == "multiplas"
            campos = {
                "saudacao": self._saudacao_whatsapp(),
                "nome": "Maria", "nome_completo": "MARIA EXEMPLO", "codigo": "EXEMPLO-001",
                "cidade": "Cidade de exemplo", "listagem": "Agosto / 2026", "referencia": "01/08/2026",
                "vencimento": "20/08/2026" if situacao.startswith("negociacao") else "não informado",
                "agendamento": "25/08/2026" if situacao in ("agendado", "agendamento_vencido") else "não informado",
                "data_carta": "10/08/2026" if situacao == "carta_enviada" else "não informada",
                "situacao": rotulo, "quantidade_anteriores": "1" if multiplas else "0",
                "quantidade_listagens": "2" if multiplas else "1",
                "meses_pendentes": "julho/2026 e agosto/2026" if multiplas else "agosto/2026",
                "datas_em_aberto": "01/07/2026, 01/08/2026" if multiplas else "01/08/2026",
                "listagens_anteriores": "• Julho / 2026 — referência 01/07/2026" if multiplas else "Nenhuma listagem anterior em aberto.",
                "listagens_abertas": ("• Julho / 2026 — referência 01/07/2026\n" if multiplas else "") + "• Agosto / 2026 — referência 01/08/2026",
                "numero_parcela": "2", "valor_parcela": "R$ 100,00",
                "quantidade_parcelas": "4", "data_negociacao": "05/08/2026",
            }
            if situacao == "parcela_selecionada":
                campos["vencimento"] = "20/08/2026"
            return {"ok": True, "texto": texto.format_map(campos), "erro": ""}
        except (ValueError, TypeError, KeyError, StopIteration) as exc:
            return {"ok": False, "texto": "", "erro": str(exc) or "Selecione uma situação válida."}

    @staticmethod
    def _saudacao_whatsapp():
        hora = datetime.now().hour
        if 8 <= hora < 12:
            return "Bom dia"
        if 12 <= hora < 18:
            return "Boa tarde"
        return "Olá"

    @staticmethod
    def _campos_whatsapp_estaveis(preparacao):
        # A troca de período não invalida os dados conferidos pelo operador.
        return {k: v for k, v in preparacao["campos"].items() if k != "saudacao"}

    @staticmethod
    def _saudacao_no_envio(texto, previa, atual):
        if (previa and previa["modeloId"] == atual["modeloId"]
                and atual["modelo_texto"].startswith("{saudacao}")):
            anterior = previa["campos"]["saudacao"]
            if texto.startswith(anterior) and texto[len(anterior):len(anterior) + 1] in (",", ".", "!", " "):
                return atual["campos"]["saudacao"] + texto[len(anterior):]
        return texto

    def _anteriores_whatsapp(self, registro):
        return [r for r in registro.get("listagens_abertas", [])
                if r["data_referencia"] < registro["data_referencia"]]

    def _resumo_listagens_whatsapp(self, registros):
        return "\n".join(
            f"• {r['nome_listagem']} — referência {self._data_br(r['data_referencia'])}"
            + (f"; vencimento {self._data_br(r['vencimento'])}" if r.get("vencimento") else "")
            for r in registros
        )

    @staticmethod
    def _meses_pendentes_whatsapp(registros):
        nomes = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
                 "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
        meses = sorted({r["data_referencia"][:7] for r in registros})
        rotulos = [f"{nomes[int(mes[5:7]) - 1]}/{mes[:4]}" for mes in meses]
        return ", ".join(rotulos[:-1]) + " e " + rotulos[-1] if len(rotulos) > 1 else "".join(rotulos)

    @Slot()
    def atualizar(self):
        listagens = self.banco.listar_listagens()
        self._listagens = [{
            "id": int(item["id"]),
            "nome": item["nome_listagem"],
            "referencia": self._data_br(item["data_referencia"]),
            "dataIso": item["data_referencia"],
            "abertos": int(item.get("abertos") or 0),
            "excluidos": int(item.get("excluidos") or 0),
            "total": int(item.get("total_clientes") or 0),
            "cobrados": int(item.get("cobrados") or 0),
            "detectados": int(item.get("pagamentos_detectados") or 0),
            "pagamentosTotais": int(item.get("pagamentos_totais") or 0),
        } for item in listagens]
        painel = self.banco.painel_indicadores()
        operacao = self.banco.indicadores()
        self._metricas = {
            "clientesAbertos": int(painel["clientes_abertos"]),
            "totalClientes": self.banco.total_clientes(),
            "pagamentosDetectados": int(painel["pagamentos_detectados"]),
            "negociacoesAtivas": int(operacao["negociacoes"]),
            "cobrancasHoje": int(operacao["cobrancas_hoje"]),
            "listagens": len(self._listagens),
            "atualizadoEm": datetime.now().strftime("%H:%M"),
        }
        self.dadosAlterados.emit()

    @Slot()
    def atualizarTudo(self):
        """Recarrega os dados sem alterar filtros ou a navegação atual."""
        self.atualizar()
        self.atualizarPagamentos()
        self.buscarClientes(self._ultimo_termo_clientes)
        self._atualizar_contexto_pagina()

    def _atualizar_contexto_pagina(self):
        chave = self.chavePaginaAtual
        if chave in {"cartas", "negociacoes", "spc"}:
            self.carregarEtapaOperacional(chave)
        elif chave == "indicadores":
            self.carregarIndicadores()

    @Slot(str)
    def carregarEtapaOperacional(self, chave):
        mapa_etapas = {**self.ETAPAS_SUGESTOES, "negociacoes": "negociacao"}
        etapa = mapa_etapas.get(chave)
        if not etapa:
            return
        dados = self.banco.painel_acompanhamento(etapa, incluir_arquivadas=chave == "negociacoes")
        acordos_por_cliente = {}
        if chave == "negociacoes":
            for item in dados:
                if item.get("negociacao_status") == "ativa":
                    acordos_por_cliente[item["cliente_id"]] = acordos_por_cliente.get(item["cliente_id"], 0) + 1
        hoje = datetime.now().date()
        registros = []
        for item in dados:
            referencia = item.get("data_referencia") or hoje.isoformat()
            try:
                atraso_dias = max(0, (hoje - datetime.fromisoformat(referencia).date()).days)
            except ValueError:
                atraso_dias = 0
            etapa_item = item.get("etapa_cobranca") or "cobranca"
            parcela_esperada_data = item.get("parcela_esperada_data") or ""
            parcela_esperada_descricao = "Nenhuma parcela em aberto."
            if parcela_esperada_data:
                parcela_esperada_descricao = (f'{item["parcela_esperada_numero"]}ª parcela · '
                    f'Pagamento esperado: {self._data_br(parcela_esperada_data)}')
                if item.get("parcela_esperada_agendamento"):
                    parcela_esperada_descricao += (f' (agendado) · Vencimento original: '
                        f'{self._data_br(item["parcela_esperada_vencimento"])}')
            if chave == "cartas":
                detalhe1 = self._data_br(item.get("carta_enviada_em"))
                detalhe2 = self._data_br(item.get("encaminhar_spc_em"))
                detalhe3 = item.get("agendamento_observacao") or ""
                detalhe1_ordem = item.get("carta_enviada_em") or ""
                detalhe2_ordem = item.get("encaminhar_spc_em") or ""
            elif chave == "negociacoes":
                detalhe1 = self._data_br(item.get("data_negociacao"))
                detalhe2 = self._moeda(item.get("valor_total"))
                parcelas_vencidas = int(item.get("parcelas_vencidas_abertas") or 0)
                detalhe3 = f'{int(item.get("parcelas_pagas") or 0)} paga(s) / {int(item.get("parcelas_pendentes") or 0)} aberta(s)'
                if parcelas_vencidas:
                    detalhe3 += f' · {parcelas_vencidas} vencida(s)'
                if item.get("agendado_para"):
                    detalhe3 += f' · Agendado: {self._data_br(item["agendado_para"])}'
                if item.get("negociacao_status") == "arquivada":
                    detalhe3 = "Arquivada · " + detalhe3
                elif acordos_por_cliente.get(item["cliente_id"], 0) > 1:
                    detalhe3 = "Conferir duplicidade · " + detalhe3
                detalhe1_ordem = item.get("data_negociacao") or ""
                detalhe2_ordem = float(item.get("valor_total") or 0)
            elif chave == "spc":
                meses = int(item.get("meses_atraso") or 0)
                detalhe1 = f'{meses} {"mês" if meses == 1 else "meses"}'
                detalhe2 = self._data_br(item.get("spc_incluido_em"))
                detalhe3 = item.get("agendamento_observacao") or ""
                detalhe1_ordem = meses
                detalhe2_ordem = item.get("spc_incluido_em") or ""
            registros.append({
                "vinculoId": int(item["vinculo_id"]), "clienteId": int(item["cliente_id"]),
                "nome": item.get("nome") or "", "codigo": item.get("codigo_erp") or "",
                "cpf": item.get("cpf") or "", "cidade": item.get("cidade") or "Não informada",
                "telefone": item.get("telefone") or "", "telefone2": item.get("telefone_2") or "",
                "telefone3": item.get("telefone_3") or "", "telefones": self._telefones_do_registro(item),
                "referencia": self._data_br(referencia),
                "referenciaIso": referencia,
                "listagem": item.get("nome_listagem") or "",
                "listagemArquivada": bool(item.get("listagem_arquivada")),
                "negociacaoId": int(item.get("negociacao_id") or 0),
                "negociacaoStatus": item.get("negociacao_status") or "",
                "possivelDuplicidade": acordos_por_cliente.get(item["cliente_id"], 0) > 1,
                "atrasoDias": atraso_dias, "etapa": etapa_item,
                "detalhe1": detalhe1, "detalhe2": detalhe2, "detalhe3": detalhe3,
                "detalhe1Ordem": detalhe1_ordem, "detalhe2Ordem": detalhe2_ordem,
                "parcelaEsperadaId": int(item.get("parcela_esperada_id") or 0),
                "parcelaEsperadaIso": parcela_esperada_data,
                "parcelaEsperadaBr": self._data_br(parcela_esperada_data) if parcela_esperada_data else "—",
                "parcelaEsperadaDescricao": parcela_esperada_descricao,
                "agendadoIso": item.get("agendado_para") or "",
                "statusCodigo": item.get("status") or "em_aberto",
                "statusListagem": "Excluído" if item.get("status") == "excluido" else "Em aberto",
                "motivoExclusao": item.get("motivo_exclusao") or "",
                "prazoSpcIso": item.get("encaminhar_spc_em") or "",
                "spcIncluidoIso": item.get("spc_incluido_em") or "",
                "flagCor": item.get("flag_cor") or "", "flagDescricao": item.get("flag_descricao") or "",
                "spc": bool(item.get("em_spc")), "negociacao": bool(item.get("em_negociacao")),
                "cartaEnviada": bool(item.get("em_carta")),
                "telefoneInvalido": bool(item.get("telefone_invalido_em")),
                **self._indicadores_telefone(item),
                "observacao": item.get("observacao") or "",
                "parcelasVencidasAbertas": int(item.get("parcelas_vencidas_abertas") or 0),
                "parcelaVencidaEmAberto": bool(item.get("parcelas_vencidas_abertas")),
                "vencimentoAbertoMaisAntigo": self._data_br(
                    item.get("vencimento_aberto_mais_antigo")
                ),
            })
        hoje_iso = hoje.isoformat()
        self._operacional_chave = chave
        self._operacional_registros = registros
        self._operacional_sugestoes = self._sugestoes_operacionais(chave, hoje)
        ativos = [item for item in registros if item["negociacaoStatus"] != "arquivada"]
        self._operacional_metricas = {
            "total": len(ativos),
            "clientes": len({item["clienteId"] for item in ativos}),
            "arquivadas": len(registros) - len(ativos),
            "duplicados": sum(qtd > 1 for qtd in acordos_por_cliente.values()),
            "semTelefone": sum(item["semTelefone"] for item in ativos),
            "prontosSpc": sum(bool(item["prazoSpcIso"] and item["prazoSpcIso"] <= hoje_iso and not item["spcIncluidoIso"]) for item in registros),
            "parcelasVencidasAbertas": sum(
                item["parcelasVencidasAbertas"] for item in ativos
            ),
        }
        self.operacionalAlterada.emit()

    def _sugestoes_operacionais(self, chave, hoje):
        etapa = self.ETAPAS_SUGESTOES.get(chave)
        if etapa is None:
            return []
        registros = []
        for item in self.banco.sugestoes_cobranca(etapa, hoje):
            referencia = item["data_referencia"]
            detalhe1 = item["carta_enviada_em"] if chave == "spc" else item["nome_listagem"]
            detalhe2 = item["prazo_spc"] if chave == "spc" else item["elegivel_em"]
            registros.append({
                "vinculoId": item["vinculo_id"], "clienteId": item["cliente_id"],
                "nome": item["nome"], "codigo": item["codigo_erp"], "cpf": item["cpf"] or "",
                "cidade": item["cidade"] or "Não informada", "listagem": item["nome_listagem"],
                "referencia": self._data_br(referencia), "referenciaIso": referencia,
                "detalhe1": self._data_br(detalhe1) if chave == "spc" else detalhe1,
                "detalhe1Ordem": detalhe1,
                "detalhe2": self._data_br(detalhe2), "detalhe2Ordem": detalhe2,
                "detalhe3": item["nome_listagem"] if chave == "spc" else item["observacao"] or "",
                "observacao": item["observacao"] or "",
                "statusCodigo": "em_aberto", "statusListagem": "Em aberto",
                "cartaEnviada": chave == "spc",
                **self._indicador_cobranca_outra_listagem(item),
                **self._indicadores_telefone(item),
            })
        return registros

    @Slot(str, int, str, int, result=bool)
    def registrarSugestaoCobranca(self, chave, vinculo_id, data_br, prazo_dias):
        try:
            try:
                data_iso = datetime.strptime(data_br.strip(), "%d/%m/%Y").date().isoformat()
            except ValueError as exc:
                raise ValueError("Informe uma data válida no formato dd/mm/aaaa.") from exc
            prazo = self.banco.resolver_sugestao_cobranca(
                self.ETAPAS_SUGESTOES[chave], vinculo_id, data_registro=data_iso, prazo_dias=prazo_dias)
            self._recarregar_listagem_aberta()
            self.atualizar()
            self.carregarEtapaOperacional(chave)
            if chave == "cartas":
                self.mensagem.emit("Carta registrada", f"Prazo para SPC: {self._data_br(prazo)}.", False)
            else:
                self.mensagem.emit("Encaminhamento registrado", "O cliente foi movido para SPC / Advocacia.", False)
            return True
        except Exception as exc:
            self.carregarEtapaOperacional(chave)
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot(str, int, result=bool)
    def descartarSugestaoCobranca(self, chave, vinculo_id):
        try:
            self.banco.resolver_sugestao_cobranca(self.ETAPAS_SUGESTOES[chave], vinculo_id)
            self.carregarEtapaOperacional(chave)
            return True
        except Exception as exc:
            self.carregarEtapaOperacional(chave)
            self.mensagem.emit("Não foi possível excluir a sugestão", str(exc), True)
            return False

    @Slot(int, str, result=bool)
    def arquivarNegociacaoOperacional(self, vinculo_id, motivo):
        return self._alterar_arquivamento_negociacao(vinculo_id, motivo)

    @Slot(int, result=bool)
    def restaurarNegociacaoOperacional(self, vinculo_id):
        return self._alterar_arquivamento_negociacao(vinculo_id, None)

    def _alterar_arquivamento_negociacao(self, vinculo_id, motivo):
        try:
            if motivo is None:
                self.banco.restaurar_negociacao(vinculo_id)
            else:
                self.banco.arquivar_negociacao(vinculo_id, motivo)
            self.atualizar(); self._recarregar_listagem_aberta(); self.atualizarPagamentos()
            self.buscarClientes(self._ultimo_termo_clientes)
            self.carregarEtapaOperacional("negociacoes")
            if int(self._central_cliente.get("vinculoId") or 0) == vinculo_id:
                self._carregar_central(vinculo_id)
            self.mensagem.emit("Negociação restaurada" if motivo is None else "Negociação arquivada",
                               "Cadastro, presença nas listagens, parcelas e pagamentos foram preservados.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível alterar a negociação", str(exc), True)
            return False

    @Slot(int, str, result=bool)
    def retirarClienteCartas(self, vinculo_id, motivo):
        try:
            self.banco.retirar_de_cartas_enviadas(vinculo_id, motivo)
            self.atualizar(); self._recarregar_listagem_aberta(); self.atualizarPagamentos()
            self.buscarClientes(self._ultimo_termo_clientes)
            self.carregarEtapaOperacional(self._operacional_chave or "cartas")
            if int(self._central_cliente.get("vinculoId") or 0) == vinculo_id:
                self._carregar_central(vinculo_id)
            self.mensagem.emit("Cliente retirado de Cartas enviadas",
                               "O registro selecionado voltou para Cobrança. Cadastro, histórico, data da carta "
                               "e situação nas listagens foram preservados.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível retirar de Cartas enviadas", str(exc), True)
            return False

    @staticmethod
    def _resumo_retirada_spc_qml(resumo):
        registros = resumo.get("registros_spc") or []
        return {
            "devePerguntar": bool(resumo.get("deve_perguntar")),
            "vinculoOrigem": int(resumo.get("vinculo_origem") or 0),
            "clienteId": int(resumo.get("cliente_id") or 0),
            "nome": resumo.get("nome") or "",
            "listagemOrigem": resumo.get("listagem_origem") or "",
            "referenciaOrigem": InterfaceBackend._data_br(resumo.get("referencia_origem")),
            "origemEmSpc": bool(resumo.get("origem_em_spc")),
            "quantidadeSpc": int(resumo.get("quantidade_spc") or 0),
            "listagensSpc": ", ".join(item.get("nome_listagem") or "Listagem sem nome"
                                      for item in registros),
        }

    @Slot(int, result="QVariantMap")
    def prepararRetiradaSpcAposBaixa(self, vinculo_id):
        try:
            return self._resumo_retirada_spc_qml(
                self.banco.resumo_retirada_spc(vinculo_id)
            )
        except Exception as exc:
            self.mensagem.emit("Não foi possível conferir o SPC", str(exc), True)
            return {}

    @Slot(int, result="QVariantMap")
    def prepararRetiradaSpcPagamento(self, pagamento_id):
        registro = (self._registros_pagamentos.get(pagamento_id)
                    or self._registros_pagamentos_classificados.get(pagamento_id))
        if not registro:
            return {}
        try:
            return self._resumo_retirada_spc_qml(
                self.banco.resumo_retirada_spc(int(registro["vinculo_id"]))
            )
        except Exception as exc:
            self.mensagem.emit("Não foi possível conferir o SPC", str(exc), True)
            return {}

    @Slot(int, str, bool, result=bool)
    def retirarClienteSpc(self, vinculo_origem, motivo, baixa_por_pagamento=False):
        try:
            resultado = self.banco.retirar_cliente_do_spc(
                vinculo_origem, motivo, baixa_por_pagamento
            )
            self.atualizar(); self._recarregar_listagem_aberta(); self.atualizarPagamentos()
            self.buscarClientes(self._ultimo_termo_clientes)
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            if int(self._central_cliente.get("vinculoId") or 0) == vinculo_origem:
                self._carregar_central(vinculo_origem)
            quantidade = int(resultado.get("quantidade") or 0)
            complemento = (f" {quantidade} registros foram atualizados."
                           if quantidade > 1 else "")
            self.mensagem.emit(
                "Cliente retirado do SPC / Advocacia",
                "O acompanhamento voltou para Cobrança; cadastro, histórico e data de inclusão "
                f"no SPC foram preservados.{complemento}",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível retirar do SPC / Advocacia", str(exc), True)
            return False

    @Slot(int, result=bool)
    def cancelarRetiradaSpcCentral(self, evento_id):
        try:
            vinculo = int(self._central_cliente.get("vinculoId") or 0)
            cliente = int(self._central_cliente.get("clienteId") or 0)
            self.banco.cancelar_retirada_spc(evento_id, cliente)
            self.atualizar(); self._recarregar_listagem_aberta(); self.atualizarPagamentos()
            self.buscarClientes(self._ultimo_termo_clientes)
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self._carregar_central(vinculo)
            self.mensagem.emit("Retirada do SPC cancelada", "O vínculo voltou ao SPC / Advocacia. "
                               "Pagamentos e histórico foram preservados.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível cancelar a retirada do SPC", str(exc), True)
            return False

    @Slot(int, str, str, result=bool)
    def excluirClienteOperacional(self, vinculo_id, motivo, observacao):
        if not motivo.strip():
            self.mensagem.emit("Informe o motivo", "Selecione ou digite um motivo de exclusão.", True)
            return False
        try:
            if motivo.strip() not in self.banco.motivos():
                self.banco.adicionar_motivo(motivo.strip())
                self.motivosAlterados.emit()
            excluido = self.banco.excluir_da_listagem(vinculo_id, motivo.strip(), observacao)
            if not excluido:
                self.mensagem.emit("Cliente já está excluído", "Nenhuma alteração foi necessária.", True)
                return False
            self.carregarEtapaOperacional(self._operacional_chave)
            self.atualizar(); self._recarregar_listagem_aberta()
            self.mensagem.emit(
                "Cliente excluído da listagem",
                "O acompanhamento em Carta enviada, SPC ou Negociação foi preservado.",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)
            return False

    @Slot(int, result=bool)
    def restaurarClienteOperacional(self, vinculo_id):
        try:
            restaurado = self.banco.restaurar_na_listagem(vinculo_id)
            if not restaurado:
                self.mensagem.emit("Cliente já está em aberto", "Nenhuma alteração foi necessária.", True)
                return False
            self.carregarEtapaOperacional(self._operacional_chave)
            self.atualizar(); self._recarregar_listagem_aberta()
            self.mensagem.emit(
                "Cliente restaurado",
                "O cliente voltou para Em aberto e permaneceu na etapa de acompanhamento.",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível restaurar", str(exc), True)
            return False

    @Slot()
    def carregarIndicadores(self):
        painel = self.banco.painel_indicadores()
        operacao = self.banco.indicadores()
        cobrados_whatsapp, pagamentos_apos_whatsapp = self.banco.pagamentos_apos_whatsapp()
        self._indicadores_completos = {
            "clientesAbertos": int(painel["clientes_abertos"]),
            "clientesQuitados": int(painel["clientes_quitados"]),
            "pagamentosParciais": int(painel["pagamentos_parciais"]),
            "pagamentosDetectados": int(painel["pagamentos_detectados"]),
            "valorPagoMes": self._moeda(painel["valor_pago_mes"]),
            "cobrancasMes": int(operacao["cobrancas_mes"]),
            "clientesCobradosWhatsApp": cobrados_whatsapp,
            "clientesComPagamentoAposWhatsApp": pagamentos_apos_whatsapp,
            "percentualPagamentoAposWhatsApp": (
                100 * pagamentos_apos_whatsapp / cobrados_whatsapp if cobrados_whatsapp else None
            ),
            "contatosMes": int(operacao["contatos_mes"]),
            "promessasAbertas": int(operacao["promessas_abertas"]),
            "promessasCumpridas": int(operacao["promessas_cumpridas"]),
            "negociacoes": int(operacao["negociacoes"]),
            "valorRenegociado": self._moeda(operacao["renegociado"]),
        }
        self._indicadores_listagens = [{
            "id": int(item["listagem_id"]), "mes": self._mes_ano_br(item.get("mes")),
            "mesIso": item.get("mes") or "", "nome": item.get("nome_listagem") or "",
            "clientes": int(item.get("clientes") or 0),
        } for item in reversed(painel["clientes_abertos_por_mes"])]
        self._indicadores_serie = [{
            "mes": self._mes_ano_br(item.get("mes")), "mesIso": item.get("mes") or "",
            "valor": float(item.get("valor") or 0), "valorTexto": self._moeda(item.get("valor") or 0),
        } for item in painel["serie_valores_pagos"]]
        self.indicadoresAlterados.emit()

    @Slot(str)
    def carregarAtualizacoes(self, data_iso):
        try:
            resultado = self.banco.atualizacoes_do_dia(data_iso or None)
            registros = resultado["atualizacoes"]
            self._atualizacoes_data = resultado["data"]
            self._atualizacoes_registros = [{
                "momentoIso": item.get("momento") or "",
                "horario": (item.get("momento") or "")[11:16] if len(item.get("momento") or "") >= 16 else "—",
                "tipo": item.get("tipo") or "—", "nome": item.get("nome") or "—",
                "listagem": ((item.get("listagem") or "—") + (f' · {self._data_br(item.get("data_referencia"))}' if item.get("listagem") and item.get("data_referencia") else "")),
                "descricao": item.get("descricao") or "—",
            } for item in registros]
            self._atualizacoes_metricas = {
                "total": len(registros),
                "clientes": len({item.get("nome") for item in registros if item.get("nome")}),
                "tipos": len({item.get("tipo") for item in registros if item.get("tipo")}),
            }
            self.atualizacoesAlteradas.emit()
        except Exception as exc:
            self.mensagem.emit("Data inválida", str(exc), True)

    @Slot(int)
    def abrirListagem(self, listagem_id):
        registro = next((item for item in self._listagens if item["id"] == listagem_id), None)
        if not registro:
            return
        clientes = self.banco.clientes_da_listagem(listagem_id)
        self._registros_clientes = {int(item["vinculo_id"]): item for item in clientes}
        self._listagem_aberta = registro
        self._clientes_listagem = [{
            "id": int(item["cliente_id"]), "vinculoId": int(item["vinculo_id"]),
            "nome": item.get("nome") or "", "cidade": item.get("cidade") or "Não informada",
            "codigo": item.get("codigo_erp") or "—", "telefone": item.get("telefone") or "—",
            "telefone2": item.get("telefone_2") or "", "telefone3": item.get("telefone_3") or "",
            "telefones": self._telefones_do_registro(item),
            "status": "Excluído" if item.get("status") == "excluido" else "Em aberto",
            "spc": bool(item.get("em_spc")), "negociacao": bool(item.get("em_negociacao")),
            "flagCor": item.get("flag_cor") or "", "flagDescricao": item.get("flag_descricao") or "",
            "pagamentoDetectado": bool(item.get("pagamento_detectado_em")),
            "pagamentoParcial": bool(item.get("teve_pagamento_parcial")),
            "telefoneInvalido": bool(item.get("telefone_invalido_em")),
            "telefoneInvalidoEm": self._data_hora_br(item.get("telefone_invalido_em")),
            "cartaEnviada": bool(item.get("ultima_carta_enviada_em") or item.get("carta_enviada_em")),
            "totalCobrancas": int(item.get("total_cobrancas") or 0),
            "ultimaCobrancaIso": item.get("ultima_cobranca") or "",
            "ultimaCobranca": self._data_hora_br(item.get("ultima_cobranca")),
            **self._indicador_cobranca_outra_listagem(item),
            "ultimoResultado": item.get("ultimo_resultado") or "",
            "ultimoResultadoIso": item.get("ultimo_resultado_em") or "",
            "agendadoIso": item.get("agendado_para") or "",
            "agendadoBr": self._data_br(item.get("agendado_para")),
            "agendamentoObservacao": item.get("agendamento_observacao") or "",
            "agendamentoDesconsiderado": bool(item.get("agendamento_desconsiderado")),
            "acompanhamento": self._situacao_acompanhamento(item),
            **self._indicadores_telefone(item),
            "motivoExclusao": item.get("motivo_exclusao") or "",
            "dataExclusaoIso": item.get("data_exclusao") or "",
            "dataExclusao": self._data_br((item.get("data_exclusao") or "")[:10]),
            "dataExclusaoCompleta": self._data_hora_br(item.get("data_exclusao")),
            "origemExclusaoCodigo": item.get("origem_exclusao") or "",
            "origemExclusao": {
                "controle_pagamento": "Controle de pagamento", "manual": "Exclusão manual",
            }.get(item.get("origem_exclusao"), "Não informada"),
            "observacao": item.get("observacao") or "",
        } for item in clientes]
        self.listagemAbertaAlterada.emit()

    def _indicador_cobranca_outra_listagem(self, registro):
        enviada_em = registro.get("cobranca_outra_listagem_em")
        return {
            "cobrancaOutraListagemIso": enviada_em or "",
            "cobrancaOutraListagemEm": self._data_hora_br(enviada_em),
            "cobrancaOutraListagemNome": registro.get("cobranca_outra_listagem_nome") or "",
        }

    def _recarregar_listagem_aberta(self):
        listagem_id = int(self._listagem_aberta.get("id") or 0)
        if listagem_id:
            self.listagemRecarregando.emit()
        self.atualizar()
        if listagem_id:
            self.abrirListagem(listagem_id)

    @staticmethod
    def _normalizar_telefone_whatsapp(telefone):
        texto = str(telefone or "").strip()
        if not texto:
            raise ValueError("O cliente não possui telefone cadastrado.")

        digitos = re.sub(r"\D", "", texto)
        if digitos.startswith("00"):
            digitos = digitos[2:]

        if len(digitos) in (10, 11):
            nacional = digitos
        elif digitos.startswith("55") and len(digitos) in (12, 13):
            nacional = digitos[2:]
        else:
            raise ValueError(
                "O telefone deve conter um único número brasileiro com DDD. "
                "Corrija o cadastro antes de abrir o WhatsApp."
            )

        ddd, numero = nacional[:2], nacional[2:]
        if ddd.startswith("0") or len(numero) not in (8, 9) or numero.startswith("0"):
            raise ValueError(
                "O telefone cadastrado não possui um DDD e número válidos para o WhatsApp."
            )
        return f"55{nacional}"

    def _preparacao_whatsapp(self, vinculo_id, telefone="", modelo_id=""):
        vinculo_id = int(vinculo_id or 0)
        registro = self.banco.contexto_whatsapp(vinculo_id)
        if not registro or registro.get("status") != "em_aberto":
            raise ValueError("Selecione um cliente em aberto para iniciar a cobrança.")
        if registro.get("telefone_invalido_em"):
            raise ValueError(
                "Este cliente está marcado como Sem número. "
                "Retire a marcação ou corrija o cadastro antes de continuar."
            )

        telefones = self._telefones_do_registro(registro)
        if not telefones:
            raise ValueError("O cliente não possui telefone cadastrado.")
        escolhido = self.banco.normalizar_telefone_cliente(telefone) if telefone else telefones[0]
        if escolhido not in telefones:
            raise ValueError("Selecione um dos telefones cadastrados para este cliente.")
        numero = self._normalizar_telefone_whatsapp(escolhido)
        nome = str(registro.get("nome") or "Cliente").strip()
        primeiro_nome = nome.split()[0].capitalize() if nome else "Cliente"
        contexto = registro["listagens_abertas"]
        # A cobrança deve abranger o cliente inteiro, mesmo quando aberta por um mês antigo.
        situacao = self._situacao_whatsapp(registro)
        modelo_id = modelo_id or self.regrasWhatsApp[situacao]
        modelo = next((m for m in self._modelos_whatsapp if m["id"] == modelo_id), None)
        if not modelo:
            raise ValueError("Selecione um modelo de mensagem válido.")
        anteriores = self._anteriores_whatsapp(registro)
        atual = next(r for r in registro["listagens_abertas"] if r["vinculo_id"] == vinculo_id)
        campos = {
            "saudacao": self._saudacao_whatsapp(),
            "nome": primeiro_nome, "nome_completo": nome, "codigo": registro["codigo_erp"],
            "cidade": registro.get("cidade") or "não informada",
            "listagem": registro["nome_listagem"], "referencia": self._data_br(registro["data_referencia"]),
            "vencimento": self._data_br(atual["vencimento"]) if atual.get("vencimento") else "não informado",
            "agendamento": self._data_br(registro["agendado_para"]) if registro.get("agendado_para") else "não informado",
            "data_carta": self._data_br(registro["carta_enviada_em"]) if registro.get("carta_enviada_em") else "não informada",
            "situacao": next(s["nome"] for s in self.SITUACOES_WHATSAPP if s["id"] == situacao),
            "listagens_anteriores": self._resumo_listagens_whatsapp(anteriores) or "Nenhuma listagem anterior em aberto.",
            "listagens_abertas": self._resumo_listagens_whatsapp(contexto),
            "quantidade_anteriores": str(len(anteriores)),
            "quantidade_listagens": str(len(contexto)),
            "meses_pendentes": self._meses_pendentes_whatsapp(contexto),
            "datas_em_aberto": ", ".join(self._data_br(data) for data in sorted({r["data_referencia"] for r in contexto})),
        }
        campos_parcela = {"numero_parcela", "valor_parcela", "quantidade_parcelas", "data_negociacao"}
        if any(campo in campos_parcela for _, campo, _, _ in Formatter().parse(modelo["texto"])):
            raise ValueError("Este modelo exige uma parcela selecionada. Use Enviar cobrança na aba Parcelas da Central.")
        self._validar_modelo_whatsapp(modelo["texto"])
        mensagem = modelo["texto"].format_map(campos)
        return {
            "ok": True,
            "telefone": escolhido,
            "telefones": telefones,
            "numero": numero,
            "mensagem": mensagem,
            "modeloId": modelo_id, "modelo_nome": modelo["nome"],
            "modelo_texto": modelo["texto"],
            "situacaoId": situacao, "situacao": campos["situacao"],
            "campos": campos,
            "cliente_id": registro["cliente_id"], "listagem_id": registro["listagem_id"],
            "vinculo_id": vinculo_id, "nome": nome, "listagens": contexto,
        }

    @Slot(int, result="QVariantMap")
    def prepararUltimaMensagemWhatsAppListagem(self, vinculo_id):
        """Reabre a prévia com o último modelo, preenchendo os dados atuais."""
        modelo_id = str(self.config.value("whatsapp/ultimo_modelo_envio", "") or "")
        if not any(m["id"] == modelo_id for m in self._modelos_whatsapp):
            modelo_id = ""  # Sem seleção válida, usa as regras por situação.
        return self.prepararWhatsAppListagem(vinculo_id, modelo_id)

    @Slot(int, result="QVariantMap")
    @Slot(int, str, result="QVariantMap")
    def prepararWhatsAppListagem(self, vinculo_id, modelo_id=""):
        try:
            previa = self._preparacao_whatsapp(vinculo_id, modelo_id=modelo_id)
            if self.config.value("whatsapp/ultimo_modelo_envio", "") != previa["modeloId"]:
                self._gravar_configuracao_whatsapp({"whatsapp/ultimo_modelo_envio": previa["modeloId"]})
            self._whatsapp_previa = previa
            return self._whatsapp_previa
        except Exception as exc:
            self.mensagem.emit("Não foi possível preparar a cobrança", str(exc), True)
            return {}

    @Slot(int, str, result=bool)
    @Slot(int, str, str, result=bool)
    @Slot(int, str, str, str, result=bool)
    def abrirWhatsAppListagem(self, vinculo_id, mensagem, telefone="", modelo_id=""):
        self._whatsapp_pendente = None
        try:
            preparacao = self._preparacao_whatsapp(vinculo_id, telefone, modelo_id)
            previa = self._whatsapp_previa
            if previa and previa["vinculo_id"] == vinculo_id and (any(
                previa[campo] != preparacao[campo]
                for campo in ("listagens", "nome", "telefones")
            ) or self._campos_whatsapp_estaveis(previa) != self._campos_whatsapp_estaveis(preparacao)):
                raise ValueError("Os dados mudaram desde a prévia. Selecione o modelo novamente e confira o texto.")
            texto = str(mensagem or "").strip()
            texto = self._saudacao_no_envio(texto, previa if previa and previa["vinculo_id"] == vinculo_id else None, preparacao)
            if not texto:
                raise ValueError("Escreva uma mensagem antes de abrir o WhatsApp.")
            if len(texto) > self.LIMITE_MENSAGEM_WHATSAPP:
                raise ValueError("A mensagem excede 20.000 caracteres. Revise o texto; nenhuma listagem foi cortada.")

            plataforma = self._abrir_conversa_whatsapp(preparacao['numero'], texto)
            self._whatsapp_pendente = dict(preparacao, mensagem=texto, plataforma=plataforma, token=uuid4().hex)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível abrir o WhatsApp", str(exc), True)
            return False

    @Slot(int, result=bool)
    def confirmarEnvioWhatsAppListagem(self, vinculo_id):
        try:
            pendente = self._whatsapp_pendente
            if not pendente or pendente["vinculo_id"] != vinculo_id:
                raise ValueError("Não há envio preparado para confirmar para este cliente.")
            self.banco.marcar_cobranca_enviada(vinculo_id, whatsapp=pendente)
            self._whatsapp_pendente = None
            self._recarregar_listagem_aberta()
            if self._central_aberta:
                self._carregar_central(self._central_cliente["vinculoId"])
            self.mensagem.emit("Cobrança registrada", "Confirmação manual e texto preparado incluídos no histórico.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot()
    def cancelarEnvioWhatsAppListagem(self):
        self._whatsapp_pendente = None

    def _preparacao_whatsapp_parcela(self, parcela_id, telefone=""):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        if not self._central_aberta or not vinculo_id:
            raise ValueError("Abra a Central do cliente e selecione uma parcela.")
        registro = self.banco.contexto_whatsapp_parcela(vinculo_id, parcela_id)
        if registro.get("telefone_invalido_em"):
            raise ValueError("O cliente está marcado como Sem número. Corrija o cadastro antes de continuar.")
        telefones = self._telefones_do_registro(registro)
        if not telefones:
            raise ValueError("O cliente não possui telefone cadastrado.")
        escolhido = self.banco.normalizar_telefone_cliente(telefone) if telefone else telefones[0]
        if escolhido not in telefones:
            raise ValueError("Selecione um dos telefones cadastrados para este cliente.")
        numero = self._normalizar_telefone_whatsapp(escolhido)
        parcela = registro["parcela"]
        modelo_id = self.regrasWhatsApp["parcela_selecionada"]
        modelo = next(m for m in self._modelos_whatsapp if m["id"] == modelo_id)
        nome = str(registro["nome"] or "Cliente").strip()
        campos = {campo: "não informado" for campo in self.CAMPOS_WHATSAPP}
        contexto = [{"vinculo_id": vinculo_id, "listagem_id": registro["listagem_id"],
                     "nome_listagem": registro["nome_listagem"], "data_referencia": registro["data_referencia"],
                     "vencimento": parcela["vencimento"], "parcela": parcela}]
        campos.update({
            "saudacao": self._saudacao_whatsapp(),
            "nome": nome.split()[0].capitalize(), "nome_completo": nome,
            "codigo": registro["codigo_erp"], "cidade": registro["cidade"] or "não informada",
            "listagem": registro["nome_listagem"], "referencia": self._data_br(registro["data_referencia"]),
            "numero_parcela": str(parcela["numero"]), "valor_parcela": self._moeda(parcela["valor"]),
            "quantidade_parcelas": str(parcela["quantidade_parcelas"]),
            "data_negociacao": self._data_br(parcela["data_negociacao"]),
            "vencimento": self._data_br(parcela["vencimento"]), "situacao": "Parcela selecionada na Central",
            "agendamento": self._data_br(parcela.get("agendado_para")) if parcela.get("agendado_para") else "não informado",
            "quantidade_listagens": "1", "quantidade_anteriores": "0",
            "listagens_anteriores": "Não se aplica ao lembrete da parcela selecionada.",
            "listagens_abertas": self._resumo_listagens_whatsapp(contexto),
            "meses_pendentes": self._meses_pendentes_whatsapp(contexto),
            "datas_em_aberto": self._data_br(parcela["vencimento"]),
        })
        self._validar_modelo_whatsapp(modelo["texto"])
        return {"ok": True, "vinculo_id": vinculo_id, "cliente_id": registro["cliente_id"],
                "listagem_id": registro["listagem_id"], "nome": nome, "parcela": parcela,
                "campos": campos, "listagens": contexto, "telefone": escolhido, "telefones": telefones,
                "numero": numero, "modeloId": modelo_id, "modelo_nome": modelo["nome"],
                "modelo_texto": modelo["texto"],
                "mensagem": modelo["texto"].format_map(campos)}

    @Slot(int, result="QVariantMap")
    def prepararCobrancaParcelaCentral(self, parcela_id):
        self._whatsapp_parcela_previa = None
        self._whatsapp_parcela_pendente = None
        try:
            previa = self._preparacao_whatsapp_parcela(parcela_id)
            self._whatsapp_parcela_previa = previa
            return previa
        except Exception as exc:
            self.mensagem.emit("Não foi possível preparar a cobrança", str(exc), True)
            return {}

    @Slot(int, str, str, result=bool)
    def abrirWhatsAppParcelaCentral(self, parcela_id, mensagem, telefone):
        self._whatsapp_parcela_pendente = None
        try:
            atual = self._preparacao_whatsapp_parcela(parcela_id, telefone)
            previa = self._whatsapp_parcela_previa
            if not previa or previa["vinculo_id"] != atual["vinculo_id"] or any(
                    previa[campo] != atual[campo]
                    for campo in ("parcela", "nome", "telefones", "modeloId", "modelo_texto")) \
                    or self._campos_whatsapp_estaveis(previa) != self._campos_whatsapp_estaveis(atual):
                raise ValueError("Os dados da parcela ou do modelo mudaram. Reaplique o modelo e confira o texto.")
            texto = str(mensagem or "").strip()
            texto = self._saudacao_no_envio(texto, previa, atual)
            if not texto or len(texto) > self.LIMITE_MENSAGEM_WHATSAPP:
                raise ValueError("Escreva uma mensagem com até 20.000 caracteres.")
            plataforma = self._abrir_conversa_whatsapp(atual['numero'], texto)
            self._whatsapp_parcela_pendente = dict(atual, mensagem=texto, plataforma=plataforma, token=uuid4().hex)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível abrir o WhatsApp", str(exc), True)
            return False

    @Slot(int, result=bool)
    def confirmarEnvioWhatsAppParcelaCentral(self, parcela_id):
        try:
            pendente = self._whatsapp_parcela_pendente
            if not self._central_aberta or not pendente or pendente["parcela"]["id"] != parcela_id \
                    or pendente["vinculo_id"] != int(self._central_cliente.get("vinculoId") or 0):
                raise ValueError("Não há envio preparado para esta parcela nesta Central.")
            self.banco.marcar_cobranca_enviada(pendente["vinculo_id"], whatsapp=pendente)
            self._whatsapp_parcela_pendente = None
            self._whatsapp_parcela_previa = None
            self._carregar_central(pendente["vinculo_id"])
            self._recarregar_listagem_aberta(); self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Cobrança da parcela registrada",
                               "Confirmação manual, parcela e texto preparado incluídos no histórico.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot()
    def cancelarEnvioWhatsAppParcelaCentral(self):
        self._whatsapp_parcela_previa = None
        self._whatsapp_parcela_pendente = None

    @Slot(int)
    def registrarCobrancaListagem(self, vinculo_id):
        vinculo_id = int(vinculo_id or 0)
        registro = self._registros_clientes.get(vinculo_id)
        if not registro or registro.get("status") != "em_aberto":
            self.mensagem.emit("Selecione um cliente", "A cobrança só pode ser registrada para um cliente em aberto.", True)
            return
        try:
            self.banco.marcar_cobranca_enviada(vinculo_id)
            nome = registro.get("nome") or "Cliente"
            self._recarregar_listagem_aberta()
            self.mensagem.emit("Cobrança registrada", f"A cobrança de {nome} foi incluída no histórico.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)

    @Slot(int, bool, result=bool)
    def definirTelefoneInvalidoListagem(self, vinculo_id, invalido):
        vinculo_id = int(vinculo_id or 0)
        registro = self._registros_clientes.get(vinculo_id)
        if not registro or registro.get("status") != "em_aberto":
            self.mensagem.emit(
                "Selecione um cliente",
                "A marcação de telefone inválido só pode ser alterada para um cliente em aberto.",
                True,
            )
            return False
        try:
            alterado = self.banco.definir_telefone_invalido(vinculo_id, bool(invalido))
            nome = registro.get("nome") or "Cliente"
            self._recarregar_listagem_aberta()
            if invalido:
                titulo = "Cliente marcado como Sem número"
                texto = f"{nome} continua em aberto, recebeu destaque e foi contabilizado como cobrado."
            else:
                titulo = "Marcação removida"
                texto = f"O destaque Sem número de {nome} foi retirado."
            self.mensagem.emit(titulo, texto, False)
            return alterado
        except Exception as exc:
            self.mensagem.emit("Não foi possível atualizar o telefone", str(exc), True)
            return False

    @Slot(int, str, str, str, str, result=bool)
    def salvarAcompanhamentoListagem(self, vinculo_id, data_agendada, resultado, observacao, valor_texto):
        vinculo_id = int(vinculo_id or 0)
        registro = self._registros_clientes.get(vinculo_id)
        if not registro or registro.get("status") != "em_aberto":
            self.mensagem.emit("Selecione um cliente", "O acompanhamento só pode ser alterado para um cliente em aberto.", True)
            return False
        try:
            if resultado == "Prometeu pagamento":
                if not data_agendada:
                    raise ValueError("Uma promessa de pagamento precisa de uma data combinada.")
                datetime.strptime(data_agendada, "%Y-%m-%d")
            else:
                data_agendada = ""
                valor_texto = ""
            valor = self._numero_monetario(valor_texto)
            if valor is not None and valor <= 0:
                raise ValueError("O valor prometido deve ser maior que zero.")
            etapa = registro.get("etapa_cobranca") or "cobranca"
            with self.banco.conexao() as con:
                self.banco.atualizar_acompanhamento(
                    vinculo_id, etapa, data_agendada or None, observacao, _con=con
                )
                if resultado:
                    self.banco.registrar_resultado_contato(
                        vinculo_id, resultado, observacao, _con=con
                    )
                if resultado == "Prometeu pagamento":
                    self.banco.salvar_promessa(
                        vinculo_id, data_agendada, valor, observacao, _con=con
                    )
            self._recarregar_listagem_aberta()
            self.mensagem.emit("Acompanhamento atualizado", "A situação do cliente foi salva.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível atualizar", str(exc), True)
            return False

    @Slot(int, result=bool)
    def limparAcompanhamentoListagem(self, vinculo_id):
        vinculo_id = int(vinculo_id or 0)
        registro = self._registros_clientes.get(vinculo_id)
        if not registro:
            return False
        try:
            etapa = registro.get("etapa_cobranca") or "cobranca"
            resultado = self.banco.atualizar_acompanhamento(vinculo_id, etapa, None, "")
            self._recarregar_listagem_aberta()
            texto = "A data e a observação atuais foram removidas."
            if resultado.get("promessa_preservada"):
                texto = "A promessa aguardando foi preservada e continua no calendário."
            self.mensagem.emit("Acompanhamento atualizado", texto, False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível limpar", str(exc), True)
            return False

    @Slot(str)
    def criarListagem(self, data_referencia):
        try:
            data = datetime.strptime(data_referencia, "%Y-%m-%d")
            listagem_id = self.banco.criar_listagem(data.strftime("%d/%m/%Y"), data_referencia)
            self.atualizar()
            self.abrirListagem(listagem_id)
            self.mensagem.emit("Listagem criada", "A nova listagem está pronta para receber clientes.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível criar", str(exc), True)

    @Slot(int, result=bool)
    def excluirListagem(self, listagem_id):
        try:
            resultado = self.banco.excluir_listagem(listagem_id)
            if not resultado:
                self.mensagem.emit("Listagem não encontrada", "Atualize a tela e tente novamente.", True)
                return False
            if int(self._listagem_aberta.get("id") or 0) == listagem_id:
                self.fecharListagem()
            self._recarregar_listagem_aberta()
            self.mensagem.emit(
                "Listagem arquivada",
                "Clientes, vínculos, cobranças, negociações e históricos foram preservados.",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível arquivar", str(exc), True)
            return False

    @Slot(str)
    def prepararImportacaoListagem(self, url):
        try:
            if not self._listagem_aberta:
                raise ValueError("Abra uma listagem antes de importar a planilha.")
            caminho = QUrl(url).toLocalFile() if str(url).startswith("file:") else str(url)
            itens = list(ler_planilha(caminho))
            validos = [item for item in itens if item.get("codigo")]
            self._preview_importacao_listagem = {
                "caminho": caminho,
                "arquivo": Path(caminho).name,
                "quantidade": len(itens),
                "validos": len(validos),
                "semCodigo": len(itens) - len(validos),
                "amostra": "\n".join(f'{item.get("codigo") or "—"} — {item.get("nome") or ""}' for item in itens[:6]),
            }
            self.importacaoListagemPreparadaAlterada.emit()
        except Exception as exc:
            self._preview_importacao_listagem = {}
            self.importacaoListagemPreparadaAlterada.emit()
            self.mensagem.emit("Planilha inválida", str(exc), True)

    @Slot()
    def confirmarImportacaoListagem(self):
        caminho = self._preview_importacao_listagem.get("caminho")
        listagem_id = int(self._listagem_aberta.get("id") or 0)
        if not caminho or not listagem_id:
            return
        try:
            resumo = importar_listagem(self.banco, listagem_id, caminho)
            self._preview_importacao_listagem = {}
            self.importacaoListagemPreparadaAlterada.emit()
            self._recarregar_listagem_aberta()
            texto = (f"{resumo.importados} cliente(s) importado(s), "
                     f"{resumo.duplicados} duplicado(s) e "
                     f"{resumo.ignorados_sem_codigo} linha(s) sem código. "
                     f"{resumo.cadastros_preservados} cadastro(s) existente(s) foram preservados; "
                     f"{resumo.cadastros_completados} cadastro(s) tiveram campos vazios preenchidos; "
                     f"{resumo.telefones_atualizados} cadastro(s) receberam telefone(s) novo(s).")
            self.mensagem.emit("Importação concluída", texto, False)
        except Exception as exc:
            self.mensagem.emit("Erro na importação", str(exc), True)

    @Slot(int)
    def adicionarClienteListagem(self, cliente_id):
        listagem_id = int(self._listagem_aberta.get("id") or 0)
        if not listagem_id:
            return
        try:
            if not self.banco.adicionar_cliente_listagem(listagem_id, cliente_id):
                self.mensagem.emit("Cliente já incluído", "Esse cliente já pertence à listagem.", True)
                return
            self._recarregar_listagem_aberta()
            self.mensagem.emit("Cliente adicionado", "O cliente foi incluído na listagem.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível adicionar", str(exc), True)

    @Slot(int, str, str, result=bool)
    def excluirClienteListagem(self, vinculo_id, motivo, observacao):
        if not motivo.strip():
            self.mensagem.emit("Informe o motivo", "Selecione ou cadastre um motivo de exclusão.", True)
            return False
        try:
            if motivo.strip() not in self.banco.motivos():
                self.banco.adicionar_motivo(motivo.strip())
                self.motivosAlterados.emit()
            excluido = self.banco.excluir_da_listagem(vinculo_id, motivo.strip(), observacao)
            if not excluido:
                self.mensagem.emit("Cliente já está excluído", "Nenhuma alteração foi necessária.", True)
                return False
            self._recarregar_listagem_aberta()
            self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit(
                "Cliente excluído da listagem",
                "O cadastro e o acompanhamento em Carta enviada, SPC ou Negociação foram preservados.",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)
            return False

    @Slot(int)
    def restaurarClienteListagem(self, vinculo_id):
        try:
            restaurado = self.banco.restaurar_na_listagem(vinculo_id)
            if not restaurado:
                self.mensagem.emit("Cliente já está em aberto", "Nenhuma alteração foi necessária.", True)
                return
            self._recarregar_listagem_aberta()
            self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit(
                "Cliente restaurado",
                "O cliente voltou para os registros em aberto; a etapa de acompanhamento foi mantida.",
                False,
            )
        except Exception as exc:
            self.mensagem.emit("Não foi possível restaurar", str(exc), True)

    @Slot()
    def fecharListagem(self):
        self._clientes_listagem = []
        self._listagem_aberta = {}
        self._registros_clientes = {}
        self.listagemAbertaAlterada.emit()

    @Slot(str)
    def buscarClientes(self, termo):
        self._ultimo_termo_clientes = termo
        registros = self.banco.buscar_clientes(termo)
        self._clientes = [{"id": int(item["id"]), "nome": item.get("nome") or "",
                           "codigo": item.get("codigo_erp") or "—", "cpf": item.get("cpf") or "—",
                           "telefone": item.get("telefone") or "—",
                           "telefone2": item.get("telefone_2") or "",
                           "telefone3": item.get("telefone_3") or "",
                           "telefones": self._telefones_do_registro(item),
                           **self._indicadores_telefone(item),
                           "cidade": item.get("cidade") or "Não informada"}
                          for item in registros]
        self.clientesAlterados.emit()

    @Slot(int)
    def selecionarCliente(self, cliente_id):
        cliente = self.banco.cliente(cliente_id)
        if not cliente:
            return
        registros = self.banco.vinculos_cliente_para_central(cliente_id)
        self._cliente_selecionado = {"id": int(cliente["id"]), "nome": cliente.get("nome") or "",
                                     "codigo": cliente.get("codigo_erp") or "—", "cpf": cliente.get("cpf") or "—",
                                     "telefone": cliente.get("telefone") or "—",
                                     "telefone2": cliente.get("telefone_2") or "",
                                     "telefone3": cliente.get("telefone_3") or "",
                                     "telefones": self._telefones_do_registro(cliente),
                                     **self._indicadores_telefone(cliente),
                                     "cidade": cliente.get("cidade") or "Não informada"}
        self._registros_clientes.update({int(item["vinculo_id"]): item for item in registros})
        self._vinculos_cliente = [{"vinculoId": int(item["vinculo_id"]), "listagem": item.get("nome_listagem") or "",
                                   "referencia": self._data_br(item.get("data_referencia")),
                                   "status": "Excluído" if item.get("status") == "excluido" else "Em aberto",
                                   "etapa": {"spc":"SPC", "negociacao":"Negociação", "carta_enviada":"Carta enviada"}.get(item.get("etapa_cobranca"), "Cobrança")}
                                  for item in registros]
        self.clienteSelecionadoAlterado.emit()

    @Slot()
    def fecharCliente(self):
        self._cliente_selecionado = {}
        self._vinculos_cliente = []
        self.clienteSelecionadoAlterado.emit()

    @Slot()
    def atualizarPagamentos(self):
        registros = self.banco.pagamentos_pendentes()
        self._registros_pagamentos = {int(item["pagamento_id"]): item for item in registros}
        self._registros_clientes.update({int(item["vinculo_id"]): item for item in registros})
        convertidos = [self._pagamento_qml(item) for item in registros]
        self._pagamentos_especiais = [item for item in convertidos if item["especial"]]
        self._pagamentos_pendentes = [item for item in convertidos if not item["especial"]]
        classificados = self.banco.pagamentos_classificados()
        self._registros_pagamentos_classificados = {
            int(item["pagamento_id"]): item for item in classificados
        }
        self._pagamentos_classificados = [self._pagamento_qml(item) for item in classificados]
        self._inicio_liberacoes = self._data_br(self.banco.inicio_controle_liberacoes())
        self._pagamentos_totais = [{
            "clienteId": int(item["cliente_id"]), "nome": item["nome"],
            "codigo": item.get("codigo_erp") or "—",
            "confirmadoIso": item["confirmado_em"],
            "estadoPagamentos": item["estado_pagamentos"],
            "listagens": [{
                "vinculoId": int(listagem["vinculo_id"]),
                "nome": listagem["nome_listagem"],
                "referencia": self._data_br(listagem["data_referencia"]),
                "confirmadoIso": listagem["confirmado_em"] or "",
                "confirmadoEm": self._data_hora_br(listagem["confirmado_em"]) if listagem["confirmado_em"] else "Não informada",
            } for listagem in item["listagens"]],
        } for item in self.banco.pagamentos_totais()]
        self._importacoes_pagamentos = [{"id": int(item["id"]),
                                         "data": self._periodo_br(item) or self._data_br(item.get("data_pagamento")),
                                         "arquivo": Path(item.get("origem_importacao") or "").name,
                                         "origem": item.get("origem_importacao") or "",
                                         "quantidade": int(item.get("quantidade") or 0),
                                         "semCorrespondencia": int(item.get("sem_correspondencia") or 0)}
                                        for item in self.banco.listar_importacoes()]
        self.pagamentosAlterados.emit()

    @Slot(int, str, result=bool)
    def marcarCreditoLiberado(self, cliente_id, estado_esperado):
        try:
            registrado = self.banco.marcar_credito_liberado(cliente_id, estado_esperado)
            self.atualizarPagamentos()
            if self._central_cliente.get('clienteId') == cliente_id:
                self._carregar_central(self._central_cliente['vinculoId'])
            return registrado
        except Exception as exc:
            self.atualizarPagamentos()
            self.mensagem.emit('Liberação não registrada', str(exc), True)
            return False

    def _pagamento_qml(self, item):
        referencia = self._data_br(item.get("data_referencia"))
        nome_listagem = item.get("nome_listagem") or "Listagem sem nome"
        listagem_exibicao = f"{nome_listagem} · {referencia}"
        listagens_abertas = [{
            "vinculoId": int(listagem["vinculo_id"]),
            "nome": listagem.get("nome_listagem") or "Listagem sem nome",
            "referencia": self._data_br(listagem.get("data_referencia")),
            "etapa": {
                "spc": "SPC", "negociacao": "Negociação", "carta_enviada": "Carta enviada"
            }.get(listagem.get("etapa_cobranca"), "Cobrança"),
            "atual": int(listagem["vinculo_id"]) == int(item["vinculo_id"]),
        } for listagem in item.get("listagens_abertas") or []]
        listagens_abertas_descricao = " · ".join(
            f'{listagem["nome"]} ({listagem["referencia"]}; {listagem["etapa"]})'
            for listagem in listagens_abertas
        ) or "Nenhuma listagem em aberto"
        competencia_aberta, competencia_descricao = self._competencia_conta_aberta(
            item.get("data_referencia")
        )
        return {"pagamentoId": int(item["pagamento_id"]), "vinculoId": int(item["vinculo_id"]),
                "nome": item.get("nome") or "", "codigo": item.get("codigo_erp") or "—",
                "cidade": item.get("cidade") or "Não informada", "referencia": referencia,
                "referenciaIso": item.get("data_referencia") or "",
                "listagemNome": nome_listagem, "listagemExibicao": listagem_exibicao,
                "listagemGrupo": listagem_exibicao, "listagensAbertas": listagens_abertas,
                "listagensAbertasDescricao": listagens_abertas_descricao,
                "detectadoEm": self._data_br((item.get("detectado_em") or "")[:10]),
                "detectadoIso": item.get("detectado_em") or "", "flagCor": item.get("flag_cor") or "",
                "periodo": self._periodo_br(item), "arquivoPeriodo": item.get("arquivo_periodo") or "",
                "flagDescricao": item.get("flag_descricao") or "", "spc": bool(item.get("em_spc")),
                "negociacao": bool(item.get("em_negociacao")), "cartaEnviada": bool(item.get("em_carta")),
                "pagamentoDetectado": (item.get("classificacao") or "detectado") == "detectado",
                **self._indicadores_telefone(item),
                "especial": bool(item.get("em_spc") or item.get("em_negociacao") or item.get("em_carta")),
                "competenciaAberta": competencia_aberta,
                "competenciaDescricao": competencia_descricao,
                "idadeListagemDias": self._idade_listagem_dias(item.get("data_referencia")),
                "classificacao": item.get("classificacao") or "detectado",
                "alteracaoManual": bool(item.get("alterado_manualmente_em")),
                "alteradoManualmenteEm": self._data_hora_br(
                    item.get("alterado_manualmente_em")
                ),
                "ajusteAte": self._data_hora_br(item.get("ajuste_ate"))}

    @staticmethod
    def _idade_listagem_dias(data_referencia, hoje=None):
        hoje = hoje or datetime.now().date()
        try:
            referencia = datetime.fromisoformat(str(data_referencia)).date()
        except (TypeError, ValueError):
            return 0
        return max(0, (hoje - referencia).days)

    @staticmethod
    def _competencia_conta_aberta(data_referencia, hoje=None):
        """Classifica a referência aberta em relação ao mês da análise."""
        hoje = hoje or datetime.now().date()
        try:
            referencia = datetime.fromisoformat(str(data_referencia)).date()
        except (TypeError, ValueError):
            return "sem_referencia", "Conta em aberto sem mês de referência"

        mes_referencia = (referencia.year, referencia.month)
        mes_analise = (hoje.year, hoje.month)
        if mes_referencia == mes_analise:
            return "mes_atual", "Conta em aberto no mês atual"
        if mes_referencia < mes_analise:
            return "mes_anterior", "Conta em aberto de mês anterior"
        return "mes_futuro", "Conta em aberto de mês futuro"

    @Slot(int, str, result=bool)
    def classificarPagamento(self, pagamento_id, classificacao):
        registro = self._registros_pagamentos.get(pagamento_id)
        if not registro:
            self.mensagem.emit("Pagamento não encontrado", "Atualize a tela e tente novamente.", True); return False
        try:
            if self.banco.classificar_pagamento_central(pagamento_id, classificacao):
                self.atualizarPagamentos(); self.atualizar(); self._recarregar_listagem_aberta()
                self.buscarClientes(self._ultimo_termo_clientes)
                self._atualizar_contexto_pagina()
                self.mensagem.emit("Pagamento classificado", f'A ocorrência de {registro["nome"]} foi atualizada.', False)
                return True
            return False
        except Exception as exc:
            self.mensagem.emit("Não foi possível classificar", str(exc), True)
            return False

    @Slot(int, str, result=bool)
    def reclassificarPagamento(self, pagamento_id, classificacao):
        registro = self._registros_pagamentos_classificados.get(pagamento_id)
        if not registro:
            self.mensagem.emit("Pagamento não encontrado", "Atualize a tela e tente novamente.", True); return False
        try:
            if self.banco.reclassificar_pagamento_central(pagamento_id, classificacao):
                self.atualizarPagamentos(); self.atualizar(); self._recarregar_listagem_aberta()
                self.buscarClientes(self._ultimo_termo_clientes)
                self._atualizar_contexto_pagina()
                self.mensagem.emit("Pagamento corrigido", f'A classificação de {registro["nome"]} foi ajustada e auditada.', False)
                return True
            return False
        except Exception as exc:
            self.mensagem.emit("Não foi possível corrigir", str(exc), True)
            return False

    @Slot(int)
    def excluirImportacaoPagamento(self, importacao_id):
        try:
            resultado = self.banco.excluir_importacao_pagamentos(importacao_id)
            if resultado:
                self.atualizarPagamentos(); self.atualizar()
                self.mensagem.emit("Importação excluída", "O lote e suas sinalizações exclusivas foram removidos.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)

    @Slot(str, str, result=str)
    def erroPeriodoImportacaoPagamento(self, inicio, fim):
        try:
            validar_periodo_pagamentos(inicio, fim)
        except ErroPlanilha as exc:
            return str(exc)
        return ""

    @Slot(str)
    @Slot(str, str, str)
    def prepararImportacaoPagamento(self, url, inicio=None, fim=None):
        try:
            caminho = QUrl(url).toLocalFile() if str(url).startswith("file:") else str(url)
            if inicio is None and fim is None:
                inicio, fim = "", data_pagamento_do_arquivo(caminho)
            else:
                inicio, fim = validar_periodo_pagamentos(inicio, fim)
            itens = list(ler_planilha(caminho))
            self._preview_importacao = {"caminho": caminho, "arquivo": Path(caminho).name,
                                        "data": self._data_br(fim), "quantidade": len(itens),
                                        "periodo_inicio": inicio, "periodo_fim": fim,
                                        "periodo": self._periodo_br({"periodo_inicio": inicio, "periodo_fim": fim}),
                                        "amostra": "\n".join(f'{item.get("codigo") or "—"} — {item.get("nome") or ""}' for item in itens[:6])}
            self.importacaoPreparadaAlterada.emit()
        except Exception as exc:
            self.cancelarImportacaoPagamento()
            self.mensagem.emit("Planilha inválida", str(exc), True)

    @Slot()
    def cancelarImportacaoPagamento(self):
        self._preview_importacao = {}
        self.importacaoPreparadaAlterada.emit()

    @Slot()
    def confirmarImportacaoPagamento(self):
        previa = self._preview_importacao
        caminho = previa.get("caminho")
        if not caminho:
            return
        try:
            periodo = (previa["periodo_inicio"], previa["periodo_fim"]) if previa["periodo_inicio"] else None
            _importacao_id, resumo = importar_pagamentos(self.banco, caminho, periodo=periodo)
            self.atualizarPagamentos(); self.atualizar()
            self.mensagem.emit(
                "Importação concluída",
                "Os pagamentos foram cruzados com as listagens em aberto. "
                f"{resumo.cadastros_completados} cadastro(s) tiveram campos vazios preenchidos e "
                f"{resumo.telefones_atualizados} receberam telefone(s) novo(s), sem substituir dados existentes.",
                False,
            )
        except Exception as exc:
            self.mensagem.emit("Erro na importação", str(exc), True)
        finally:
            self.cancelarImportacaoPagamento()

    @Slot(int)
    def abrirCentralAcoes(self, vinculo_id):
        if not self._carregar_central(vinculo_id):
            self.mensagem.emit("Cliente não encontrado", "Atualize a tela e tente novamente.", True)
            return
        self._central_aberta = True
        self.centralVisibilidadeAlterada.emit()

    def _carregar_central(self, vinculo_id):
        registros = self.banco.painel_acompanhamento(vinculo_id=vinculo_id)
        registro = registros[0] if registros else None
        if not registro:
            return False
        cliente = self.banco.cliente(registro["cliente_id"]) or {}
        historico = self.banco.historico_cobrancas(registro["cliente_id"])
        eventos = self.banco.linha_tempo(registro["cliente_id"])
        promessas = self.banco.promessas_cliente(registro["cliente_id"])
        negociacao = self.banco.negociacao(vinculo_id) or {}
        parcelas = self.banco.parcelas_negociacao(vinculo_id) if negociacao else []
        self.centralRecarregando.emit()
        self._central_cliente = {
            "clienteId": int(registro["cliente_id"]),
            "vinculoId": int(registro["vinculo_id"]),
            "nome": registro.get("nome") or "",
            "codigo": registro.get("codigo_erp") or "",
            "cpf": cliente.get("cpf") or "",
            "telefone": registro.get("telefone") or "",
            "telefone2": registro.get("telefone_2") or "",
            "telefone3": registro.get("telefone_3") or "",
            "telefones": self._telefones_do_registro(registro),
            **self._indicadores_telefone(registro),
            "cidade": registro.get("cidade") or "",
            "referencia": self._data_br(registro.get("data_referencia")),
            "dataReferenciaIso": registro.get("data_referencia") or "",
            "listagem": registro.get("nome_listagem") or "",
            "status": registro.get("status") or "",
            "etapa": registro.get("etapa_cobranca") or "cobranca",
            "agendadoPara": registro.get("agendado_para") or "",
            "agendadoParaBr": self._data_br(registro.get("agendado_para")),
            "agendamentoObservacao": registro.get("agendamento_observacao") or "",
            "flagCor": registro.get("flag_cor") or "",
            "flagDescricao": registro.get("flag_descricao") or "",
            "telefoneInvalido": bool(registro.get("telefone_invalido_em")),
            "telefoneInvalidoEm": self._data_hora_br(registro.get("telefone_invalido_em")),
            "cartaEnviadaEm": registro.get("ultima_carta_enviada_em") or registro.get("carta_enviada_em") or "",
            "prazoSpc": registro.get("prazo_spc_ultima_carta") or registro.get("encaminhar_spc_em") or "",
            "spcIncluidoEm": registro.get("spc_incluido_em") or "",
            "atrasoInicio": registro.get("atraso_inicio_efetivo") or registro.get("data_referencia") or "",
            "mesesAtraso": int(registro.get("meses_atraso") or 0),
            "totalCobrancas": len(historico),
        }
        self._central_cobrancas = [{
            "id": int(item["id"]),
            "momento": self._data_hora_br(item.get("enviada_em")),
            "referencia": self._data_br(item.get("data_referencia")),
            "tipo": "Sem número"
                if item.get("tipo_registro") == "telefone_invalido"
                else "WhatsApp confirmado" if item.get("canal") == "whatsapp" else "Cobrança enviada",
            "listagem": item.get("nome_listagem") or "",
            "mensagem": item.get("mensagem") or "",
            "telefone": item.get("telefone") or "",
            "modelo": item.get("modelo_nome") or "",
            "contexto": item.get("listagens_contexto") or "",
        } for item in historico]
        self._central_eventos = [{
            "eventoId": int(item.get("evento_id") or 0),
            "podeCancelarRetiradaSpc": bool(item.get("pode_cancelar_retirada_spc")),
            "retiradaSpcCancelada": bool(item.get("retirada_spc_cancelada")),
            "momento": self._data_hora_br(item.get("ocorrido_em")),
            "tipo": item.get("tipo") or "",
            "listagem": item.get("listagem") or "",
            "descricao": item.get("descricao") or "",
        } for item in eventos]
        self._central_promessas = [{
            "id": int(item["id"]),
            "data": self._data_br(item.get("data_prometida")),
            "dataIso": item.get("data_prometida") or "",
            "valor": self._moeda(item.get("valor")),
            "status": item.get("status") or "aguardando",
            "observacao": item.get("observacao") or "",
        } for item in promessas]
        self._central_negociacao = ({
            "id": int(negociacao["id"]),
            "status": negociacao.get("status") or "ativa",
            "valorTotal": self._moeda(negociacao.get("valor_total")),
            "valorTotalNumero": negociacao.get("valor_total") or 0,
            "valorParcela": self._moeda(negociacao.get("valor_parcela")),
            "quantidade": int(negociacao.get("quantidade_parcelas") or 0),
            "primeiroVencimento": negociacao.get("primeiro_vencimento") or "",
            "primeiroVencimentoBr": self._data_br(negociacao.get("primeiro_vencimento")),
            "dataNegociacao": negociacao.get("data_negociacao") or "",
            "dataNegociacaoBr": self._data_br(negociacao.get("data_negociacao")),
            "parcelasAbertas": negociacao.get("parcelas_abertas") or "",
            "pagamentos": negociacao.get("pagamentos") or "",
        } if negociacao else {})
        self._central_parcelas = [{
            "id": int(item["id"]),
            "estadoExclusao": self.banco.assinatura_parcela(item),
            "numero": int(item.get("numero") or 0),
            "valor": self._moeda(item.get("valor")),
            "valorNumero": item.get("valor") or 0,
            "vencimento": self._data_br(item.get("vencimento")),
            "vencimentoIso": item.get("vencimento") or "",
            "status": item.get("status") or "aberta",
            "pagamento": self._data_br(item.get("pagamento_em")) if item.get("pagamento_em") else "—",
            "pagamentoIso": item.get("pagamento_em") or "",
            "agendadoIso": item.get("agendado_para") or "",
            "agendadoBr": self._data_br(item.get("agendado_para")) if item.get("agendado_para") else "",
            "agendamentoObservacao": item.get("agendamento_observacao") or "",
            "detectado": bool(item.get("pagamento_detectado_em")),
        } for item in parcelas]
        self._central_resumo_exclusao = {}
        self.centralAlterada.emit()
        return True

    @Slot()
    def fecharCentralAcoes(self):
        self.cancelarEnvioWhatsAppParcelaCentral()
        self._central_aberta = False
        self.centralVisibilidadeAlterada.emit()

    @Slot()
    def registrarCobrancaCentral(self):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        if not vinculo_id:
            return
        try:
            self.banco.marcar_cobranca_enviada(vinculo_id)
            self._carregar_central(vinculo_id)
            self._recarregar_listagem_aberta()
            self.mensagem.emit("Cobrança registrada", "O envio foi incluído no histórico do cliente.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)

    @Slot(int, result=bool)
    def excluirCobrancaCentral(self, cobranca_id):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            if self.banco.excluir_cobranca(cobranca_id):
                self._carregar_central(vinculo_id)
                self._recarregar_listagem_aberta()
                self.mensagem.emit("Cobrança excluída", "O histórico foi atualizado.", False)
                return True
            self.mensagem.emit("Cobrança não encontrada", "Atualize a Central e tente novamente.", True)
            return False
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)
            return False

    @Slot(str, str, str, str, result=bool)
    def salvarAcompanhamentoCentral(self, data_agendada, resultado, observacao, valor_texto):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        if not vinculo_id:
            return False
        try:
            if resultado == "Prometeu pagamento":
                if not data_agendada:
                    raise ValueError("Uma promessa de pagamento precisa de uma data combinada.")
                datetime.strptime(data_agendada, "%Y-%m-%d")
            else:
                data_agendada = ""
                valor_texto = ""
            valor = self._numero_monetario(valor_texto)
            if valor is not None and valor <= 0:
                raise ValueError("O valor prometido deve ser maior que zero.")
            etapa = self._central_cliente.get("etapa") or "cobranca"
            with self.banco.conexao() as con:
                self.banco.atualizar_acompanhamento(
                    vinculo_id, etapa, data_agendada or None, observacao, _con=con
                )
                if resultado:
                    self.banco.registrar_resultado_contato(
                        vinculo_id, resultado, observacao, _con=con
                    )
                if resultado == "Prometeu pagamento":
                    self.banco.salvar_promessa(
                        vinculo_id, data_agendada, valor, observacao, _con=con
                    )
            self._carregar_central(vinculo_id)
            self._recarregar_listagem_aberta()
            self.mensagem.emit("Acompanhamento atualizado", "O próximo passo foi salvo.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível atualizar", str(exc), True)
            return False

    @Slot(result=bool)
    def limparAcompanhamentoCentral(self):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        if not vinculo_id:
            return False
        try:
            etapa = self._central_cliente.get("etapa") or "cobranca"
            resultado = self.banco.atualizar_acompanhamento(vinculo_id, etapa, None, "")
            self._carregar_central(vinculo_id)
            self._recarregar_listagem_aberta()
            texto = "O acompanhamento atual foi limpo."
            if resultado.get("promessa_preservada"):
                texto = "A promessa aguardando foi preservada e continua no calendário."
            self.mensagem.emit("Acompanhamento atualizado", texto, False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível limpar", str(exc), True)
            return False

    @Slot(int, str)
    def atualizarPromessaCentral(self, promessa_id, status):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            self.banco.atualizar_promessa(promessa_id, status)
            self._carregar_central(vinculo_id)
            self._recarregar_listagem_aberta()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Promessa atualizada", "A situação foi registrada na linha do tempo.", False)
        except Exception as exc:
            self.mensagem.emit("Não foi possível atualizar", str(exc), True)

    @Slot(str, str, str, result=bool)
    def salvarPromessaCentral(self, data_prometida, valor_texto, observacao):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            if not vinculo_id:
                raise ValueError("Abra a Central de um cliente antes de registrar a promessa.")
            if not data_prometida:
                raise ValueError("Informe uma data válida para a promessa de pagamento.")
            datetime.strptime(data_prometida, "%Y-%m-%d")
            valor = self._numero_monetario(valor_texto)
            if valor is not None and valor <= 0:
                raise ValueError("O valor prometido deve ser maior que zero.")
            self.banco.salvar_promessa(vinculo_id, data_prometida, valor, observacao)
            self._carregar_central(vinculo_id)
            self._recarregar_listagem_aberta()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit(
                "Promessa registrada",
                "O compromisso foi incluído na Central e no acompanhamento do cliente.",
                False,
            )
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot(str, str, str, str, str, result=bool)
    @Slot(str, str, str, str, str, str, str, result=bool)
    def salvarCadastroCentral(self, codigo, nome, cpf, telefone, cidade,
                              telefone_2="", telefone_3=""):
        cliente_id = int(self._central_cliente.get("clienteId") or 0)
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            self.banco.atualizar_cliente(
                cliente_id, codigo, nome, cpf, telefone, cidade, telefone_2, telefone_3
            )
            self._carregar_central(vinculo_id)
            self.buscarClientes("")
            self._recarregar_listagem_aberta()
            self.atualizarPagamentos()
            self._atualizar_contexto_pagina()
            if self._cliente_selecionado.get("id") == cliente_id:
                self.selecionarCliente(cliente_id)
            self.mensagem.emit("Cadastro atualizado", "Os dados do cliente foram salvos.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Cadastro inválido", str(exc), True)
            return False

    @Slot()
    def prepararExclusaoClienteCentral(self):
        cliente_id = int(self._central_cliente.get("clienteId") or 0)
        resumo = self.banco.resumo_exclusao_listagens_cliente(cliente_id) or {}
        mes_atual = (date.today().year, date.today().month)
        possui_listagem_atrasada = False
        for item in resumo.get("listagens") or []:
            try:
                referencia = date.fromisoformat(item.get("data_referencia") or "")
                if (referencia.year, referencia.month) < mes_atual:
                    possui_listagem_atrasada = True
                    break
            except ValueError:
                continue
        self._central_resumo_exclusao = {
            "nome": resumo.get("nome") or "",
            "totalListagens": len(resumo.get("listagens") or []),
            "emSpc": bool(resumo.get("em_spc")),
            "emNegociacao": bool(resumo.get("em_negociacao")),
            "emCarta": bool(resumo.get("em_carta")),
            "sugerirRetiradaSpc": bool(resumo.get("em_spc") and possui_listagem_atrasada),
            "listagens": [{
                "vinculoId": int(item["vinculo_id"]),
                "nome": item.get("nome_listagem") or "",
                "referencia": self._data_br(item.get("data_referencia")),
                "etapa": item.get("etapa_cobranca") or "cobranca",
            } for item in resumo.get("listagens") or []],
        }
        self.centralAlterada.emit()

    @Slot(result=bool)
    def excluirClienteCentral(self):
        cliente_id = int(self._central_cliente.get("clienteId") or 0)
        try:
            resultado = self.banco.excluir_cliente_de_todas_listagens(cliente_id)
            if resultado:
                self.fecharCentralAcoes()
                self.atualizar(); self.buscarClientes(""); self.atualizarPagamentos()
                if self._operacional_chave:
                    self.carregarEtapaOperacional(self._operacional_chave)
                if self._listagem_aberta:
                    self.abrirListagem(int(self._listagem_aberta["id"]))
                quantidade = int(resultado.get("listagens") or 0)
                if quantidade:
                    self.mensagem.emit("Cliente excluído das listagens",
                        f'{resultado["nome"]} foi excluído de {quantidade} listagem(ns). '
                        "Cadastro, histórico, Carta enviada, SPC e Negociação foram preservados.", False)
                else:
                    self.mensagem.emit("Nenhuma listagem aberta",
                        f'{resultado["nome"]} não estava presente em nenhuma listagem aberta.', False)
                return True
            return False
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)
            return False

    @Slot(str, int, result=bool)
    def registrarCartaCentral(self, data_envio, prazo_dias):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            datetime.strptime(data_envio, "%Y-%m-%d")
            prazo = self.banco.registrar_carta(vinculo_id, data_envio, prazo_dias)
            self._carregar_central(vinculo_id); self._recarregar_listagem_aberta(); self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Carta registrada", f"Prazo calculado para SPC: {self._data_br(prazo)}.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot(str, result=bool)
    def registrarSpcCentral(self, data_inclusao):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            datetime.strptime(data_inclusao, "%Y-%m-%d")
            self.banco.registrar_spc(vinculo_id, data_inclusao)
            self._carregar_central(vinculo_id); self._recarregar_listagem_aberta(); self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Encaminhamento registrado", "O cliente foi movido para SPC / Advocacia.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot(str, result=bool)
    def definirInicioAtrasoCentral(self, inicio_atraso):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            self.banco.definir_inicio_atraso(vinculo_id, inicio_atraso)
            self._carregar_central(vinculo_id)
            self.mensagem.emit("Início do atraso atualizado", "O cálculo de meses foi recalculado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Mês inválido", str(exc), True)
            return False

    @staticmethod
    def _numero_monetario(texto):
        valor = str(texto or "").strip().replace("R$", "").replace(" ", "")
        if not valor:
            return None
        if "," in valor:
            valor = valor.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+", valor):
            valor = valor.replace(".", "")
        numero = float(valor)
        if not math.isfinite(numero):
            raise ValueError("Informe um valor numérico finito.")
        return numero

    @Slot(str, result="QVariantList")
    def buscarClientesNovaNegociacao(self, termo):
        return [{"id": int(item["id"]), "nome": item["nome"],
                 "codigo": item.get("codigo_erp") or "—", "cpf": item.get("cpf") or "—"}
                for item in self.banco.buscar_clientes_para_negociacao(termo)]

    @Slot(int, result="QVariantMap")
    def prepararNovaNegociacao(self, cliente_id):
        cliente = self.banco.cliente(cliente_id)
        if not cliente:
            return {"erro": "Cliente não encontrado. Selecione novamente.", "listagens": []}
        registros = self.banco.listagens_para_nova_negociacao(cliente_id)
        ativa = next((r for r in registros if r["negociacao_status"] == "ativa"
                      and r["etapa_cobranca"] == "negociacao"), None)
        listagens = []
        for r in registros:
            motivo = ("Listagem arquivada" if r["arquivada"] else
                      "Cliente excluído" if r["status"] != "em_aberto" else
                      "Negociação já cadastrada" if r["negociacao_id"] else "Em aberto")
            listagens.append({"vinculoId": int(r["vinculo_id"]), "nome": r["nome_listagem"],
                              "referencia": self._data_br(r["data_referencia"]), "situacao": motivo,
                              "elegivel": not ativa and motivo == "Em aberto"})
        erro = (f'Este cliente já possui uma negociação ativa na listagem {ativa["nome_listagem"]}. '
                'Abra o acordo existente na aba Negociações.' if ativa else
                "O cliente não está presente em nenhuma listagem." if not registros else
                "Não há listagem disponível para uma nova negociação. Consulte as situações abaixo."
                if not any(r["elegivel"] for r in listagens) else "")
        return {"clienteId": cliente_id, "nome": cliente["nome"], "listagens": listagens, "erro": erro}

    @Slot(int, int, str, int, str, str, result="QVariantMap")
    def criarNegociacaoOperacional(self, cliente_id, vinculo_id, valor, quantidade, vencimento, data_acordo):
        try:
            datetime.strptime(vencimento, "%Y-%m-%d")
            datetime.strptime(data_acordo, "%Y-%m-%d")
            total = self._numero_monetario(valor)
            if total is None or total <= 0:
                raise ValueError("Informe um valor total maior que zero.")
            self.banco.salvar_negociacao(vinculo_id, total, quantidade=quantidade,
                primeiro_vencimento=vencimento, data_negociacao=data_acordo,
                somente_nova=True, cliente_esperado=cliente_id)
        except Exception as exc:
            return {"ok": False, "erro": str(exc)}
        self._recarregar_listagem_aberta()
        self.atualizar()
        self.carregarEtapaOperacional("negociacoes")
        self.mensagem.emit("Negociação criada", "O acordo e suas parcelas estão disponíveis na aba Negociações.", False)
        return {"ok": True}

    @Slot(str, int, str, str, result=bool)
    def salvarNegociacaoCentral(self, valor_total_texto, quantidade, primeiro_vencimento, data_negociacao):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            datetime.strptime(primeiro_vencimento, "%Y-%m-%d")
            datetime.strptime(data_negociacao, "%Y-%m-%d")
            total = self._numero_monetario(valor_total_texto)
            if total is None or total <= 0 or quantidade < 1:
                raise ValueError("Confira o valor total e a quantidade de parcelas.")
            resultado = self.banco.salvar_negociacao(
                vinculo_id, total, round(total / quantidade, 2), quantidade,
                "", "", primeiro_vencimento, data_negociacao
            )
            self._carregar_central(vinculo_id); self._recarregar_listagem_aberta(); self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            preservadas = int((resultado or {}).get("parcelas_pagas_preservadas") or 0)
            detalhe = "O parcelamento foi gerado e pode ser ajustado manualmente."
            if preservadas:
                detalhe += f" {preservadas} parcela(s) paga(s) foram preservadas."
            self.mensagem.emit("Negociação salva", detalhe, False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível salvar", str(exc), True)
            return False

    @Slot(int, int, str, str, str, result=bool)
    def salvarParcelaCentral(self, parcela_id, numero, valor_texto, vencimento, data_negociacao):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            valor = self._numero_monetario(valor_texto)
            if valor is None:
                raise ValueError("Informe o valor da parcela.")
            datetime.strptime(vencimento, "%Y-%m-%d")
            datetime.strptime(data_negociacao, "%Y-%m-%d")
            self.banco.salvar_parcela_negociacao(
                vinculo_id, numero, valor, vencimento, parcela_id or None,
                data_negociacao=data_negociacao
            )
            self._carregar_central(vinculo_id)
            self.atualizar(); self._recarregar_listagem_aberta()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Parcela salva", "O resumo da negociação foi recalculado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível salvar", str(exc), True)
            return False

    @Slot(int, result=bool)
    @Slot(int, str, result=bool)
    def excluirParcelaCentral(self, parcela_id, estado_esperado=""):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            selecionada = next((p for p in self._central_parcelas if p['id'] == parcela_id), None)
            if not selecionada:
                raise ValueError("Parcela não encontrada nesta Central. Atualize a tela.")
            estado_esperado = estado_esperado or selecionada['estadoExclusao']
            if self.banco.excluir_parcela_negociacao(parcela_id, vinculo_id=vinculo_id, estado_esperado=estado_esperado):
                self._carregar_central(vinculo_id)
                self.atualizar(); self._recarregar_listagem_aberta()
                if self._operacional_chave:
                    self.carregarEtapaOperacional(self._operacional_chave)
                self.mensagem.emit("Parcela excluída", "O resumo da negociação foi recalculado.", False)
                return True
            return False
        except Exception as exc:
            self.mensagem.emit("Não foi possível excluir", str(exc), True)
            return False

    def _atualizar_apos_agendamento_parcela(self, vinculo_id):
        self._carregar_central(vinculo_id)
        self.atualizar()
        self._recarregar_listagem_aberta()
        self.atualizarPagamentos()
        if self._operacional_chave:
            self.carregarEtapaOperacional(self._operacional_chave)

    @Slot(int, str, str, result=bool)
    def agendarParcelaCentral(self, parcela_id, data_agendada, observacao):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            self.banco.agendar_parcela_negociacao(parcela_id, data_agendada, observacao, vinculo_id=vinculo_id)
            self._atualizar_apos_agendamento_parcela(vinculo_id)
            self.mensagem.emit("Pagamento agendado", "O agendamento foi vinculado à parcela; o vencimento original foi preservado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível agendar", str(exc), True)
            return False

    @Slot(int, result=bool)
    def cancelarAgendamentoParcelaCentral(self, parcela_id):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            self.banco.cancelar_agendamento_parcela(parcela_id, vinculo_id=vinculo_id)
            self._atualizar_apos_agendamento_parcela(vinculo_id)
            self.mensagem.emit("Agendamento cancelado", "O histórico do agendamento foi preservado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível cancelar", str(exc), True)
            return False

    @Slot(int, str, result=bool)
    def pagarParcelaCentral(self, parcela_id, data_pagamento):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            if not self.banco.atualizar_pagamento_parcela(parcela_id, data_pagamento, vinculo_id=vinculo_id):
                raise ValueError("Parcela não encontrada.")
            self._carregar_central(vinculo_id); self.atualizar()
            self._recarregar_listagem_aberta(); self.atualizarPagamentos()
            self.buscarClientes(self._ultimo_termo_clientes)
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            if self._central_negociacao.get("status") == "arquivada":
                self.mensagem.emit("Negociação arquivada automaticamente",
                                   "Todas as parcelas estão pagas. O acordo foi movido para Arquivadas / histórico, "
                                   "com suas parcelas e pagamentos preservados.", False)
            else:
                self.mensagem.emit("Pagamento registrado", "A parcela foi marcada como paga.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível registrar", str(exc), True)
            return False

    @Slot(int, result=bool)
    def reabrirParcelaCentral(self, parcela_id):
        vinculo_id = int(self._central_cliente.get("vinculoId") or 0)
        try:
            if not self.banco.marcar_parcela_paga(parcela_id, False, vinculo_id=vinculo_id):
                raise ValueError("Parcela não encontrada.")
            self._carregar_central(vinculo_id); self.atualizar()
            if self._operacional_chave:
                self.carregarEtapaOperacional(self._operacional_chave)
            self.mensagem.emit("Parcela reaberta", "O pagamento foi desmarcado.", False)
            return True
        except Exception as exc:
            self.mensagem.emit("Não foi possível reabrir", str(exc), True)
            return False

    @staticmethod
    def _situacao_acompanhamento(item, agora=None):
        if item.get("agendado_para") and not item.get("agendamento_desconsiderado"):
            return InterfaceBackend._data_br(item.get("agendado_para"))
        ultima_cobranca = item.get("ultima_cobranca") or ""
        ultimo_resultado_em = item.get("ultimo_resultado_em") or ""
        if ultimo_resultado_em and (not ultima_cobranca or ultimo_resultado_em > ultima_cobranca):
            return item.get("ultimo_resultado") or "Atualizado"
        if ultima_cobranca:
            try:
                enviado_em = datetime.fromisoformat(ultima_cobranca)
                referencia = agora or datetime.now()
                return "Não respondeu" if (referencia - enviado_em).total_seconds() >= 86400 else "Em aguardo"
            except ValueError:
                pass
        return item.get("ultimo_resultado") or "Sem atualização"

    @staticmethod
    def _periodo_br(item):
        if not item.get("periodo_inicio"):
            return ""
        return f'{InterfaceBackend._data_br(item["periodo_inicio"])} a {InterfaceBackend._data_br(item["periodo_fim"])}'

    @staticmethod
    def _data_br(valor):
        try:
            return datetime.strptime(valor, "%Y-%m-%d").strftime("%d/%m/%Y")
        except (TypeError, ValueError):
            return valor or "—"

    @staticmethod
    def _data_hora_br(valor):
        try:
            return datetime.fromisoformat(valor).strftime("%d/%m/%Y %H:%M")
        except (TypeError, ValueError):
            return valor or "—"

    @staticmethod
    def _moeda(valor):
        if valor in (None, ""):
            return "—"
        return f"R$ {float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    @staticmethod
    def _mes_ano_br(valor):
        try:
            return datetime.strptime(valor, "%Y-%m").strftime("%m/%Y")
        except (TypeError, ValueError):
            return valor or "—"
