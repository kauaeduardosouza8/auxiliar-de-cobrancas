import os
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from openpyxl import Workbook

from database import Banco
from qml_backend import InterfaceBackend


class ListagensQmlSelectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Outros testes podem criar QApplication antes desta suíte QML.
        QQuickStyle.setStyle("FluentWinUI3")
        if QApplication.instance() is None:
            cls.app = QApplication([])
            cls.app.setApplicationName("AuxiliarCobrancasQMLTest")
            cls.app.setOrganizationName("AuxiliarCobrancas Testes")
        else:
            cls.app = QApplication.instance()
        # O plugin offscreen do Windows não descobre as fontes do sistema sozinho.
        for nome in ['segoeui.ttf', 'segoeuib.ttf', 'SegUIVar.ttf']:
            fonte = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / nome
            if fonte.exists():
                QFontDatabase.addApplicationFont(str(fonte))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._backups_anteriores = os.environ.get("AUXILIAR_COBRANCAS_BACKUPS")
        os.environ["AUXILIAR_COBRANCAS_BACKUPS"] = str(Path(self.tmp.name) / "backups")
        self.banco = Banco(
            Path(self.tmp.name) / "qml_listagens_teste.db",
            criar_se_ausente=True,
            ddd_padrao="11",
        )
        cliente_aberto = self.banco.salvar_cliente(
            "SEL-ABERTO", "CLIENTE ABERTO", telefone="11999998888"
        )
        self.cliente_aberto = cliente_aberto
        cliente_excluido = self.banco.salvar_cliente("SEL-EXCLUIDO", "CLIENTE EXCLUÍDO")
        self.listagem = self.banco.criar_listagem("Seleção QML", "2026-07-15")
        self.banco.adicionar_cliente_listagem(self.listagem, cliente_aberto)
        self.banco.adicionar_cliente_listagem(self.listagem, cliente_excluido)
        vinculo_excluido = next(item["vinculo_id"] for item in self.banco.clientes_da_listagem(self.listagem)
                                if item["cliente_id"] == cliente_excluido)
        self.vinculo_aberto = next(item["vinculo_id"] for item in self.banco.clientes_da_listagem(self.listagem)
                                   if item["cliente_id"] == cliente_aberto)
        self.banco.excluir_da_listagem(vinculo_excluido, "Outro", "Teste")

        self.config = QSettings(str(Path(self.tmp.name) / "interface_ui.ini"), QSettings.IniFormat)
        self.urls_abertas = []
        self.backend = InterfaceBackend(
            self.banco,
            config=self.config,
            abrir_url=lambda endereco: self.urls_abertas.append(endereco) or True,
        )
        self.mensagens_backend = []
        self.backend.mensagem.connect(
            lambda titulo, texto, erro: self.mensagens_backend.append((titulo, texto, erro))
        )
        self.backend.selecionarPaginaPorChave("listagens")
        self.engine = QQmlApplicationEngine()
        self.qml_warnings = []
        self.engine.warnings.connect(self.qml_warnings.extend)
        self.engine.rootContext().setContextProperty("backend", self.backend)
        caminho_qml = Path(__file__).resolve().parents[1] / "qml" / "Main.qml"
        self.engine.load(QUrl.fromLocalFile(str(caminho_qml)))
        self.assertTrue(
            self.engine.rootObjects(),
            "\n".join(aviso.toString() for aviso in self.qml_warnings),
        )
        self._processar_eventos()
        self.backend.selecionarPaginaPorChave("listagens")
        self._processar_eventos()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.janela = self.engine.rootObjects()[0]
        self.pagina = self.janela.findChild(QObject, "listagensPage")
        self.tabela = self.janela.findChild(QObject, "clientesListagemView")
        self.pesquisa = self.janela.findChild(QObject, "buscaClienteListagem")
        self.dialogo_exclusao = self.janela.findChild(QObject, "excluirClienteListagemDialog")
        self.motivo_exclusao = self.janela.findChild(QObject, "motivoExclusaoListagem")

    def tearDown(self):
        for objeto in self.engine.rootObjects():
            objeto.close()
        self.engine.deleteLater()
        self._processar_eventos()
        if self._backups_anteriores is None:
            os.environ.pop("AUXILIAR_COBRANCAS_BACKUPS", None)
        else:
            os.environ["AUXILIAR_COBRANCAS_BACKUPS"] = self._backups_anteriores
        self.tmp.cleanup()

    def _processar_eventos(self):
        for _ in range(6):
            self.app.processEvents()

    def _item_visual(self, nome, raiz=None):
        raiz = raiz or self.janela.contentItem()
        if raiz.objectName() == nome:
            return raiz
        for filho in raiz.childItems():
            encontrado = self._item_visual(nome, filho)
            if encontrado is not None:
                return encontrado
        return None

    def test_sessao_qml_persiste_e_restaura_no_ini_isolado(self):
        pagina = self.janela.findChild(QObject, "pagamentosPage")
        self.assertEqual(pagina.property("aba"), 0)
        for aba in (2, 4):
            self.backend.selecionarPaginaPorChave("pagamentos")
            pagina.setProperty("aba", aba)
            self.janela.salvarSessao()
            # QtCore.Settings agrupa a persistência das propriedades em um timer.
            QTest.qWait(600)
            self.config.sync()
            self.assertEqual(int(self.config.value("Session/paymentsTab")), aba)
            self.assertEqual(self.config.value("Session/pageKey"), "pagamentos")
            pagina.setProperty("aba", 0)
            self.backend.selecionarPaginaPorChave("listagens")
            self.janela.restaurarSessao()
            self._processar_eventos()
            self.assertEqual(self.backend.paginaAtual, 1)
            self.assertEqual(pagina.property("aba"), aba)

    def test_registra_carta_e_spc_e_descarta_sugestao_pela_interface(self):
        hoje = date.today()
        lista = self.banco.criar_listagem("Listagem antiga", (hoje - timedelta(days=180)).isoformat())
        self.banco.adicionar_cliente_listagem(lista, self.cliente_aberto)
        antiga = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        cliente_descartado = self.banco.salvar_cliente("SUG-2", "SEGUNDA SUGESTÃO")
        self.banco.adicionar_cliente_listagem(lista, cliente_descartado)

        def abrir_sugestoes(chave):
            self.backend.selecionarPaginaPorChave(chave)
            self._processar_eventos()
            self.janela.findChild(QObject, "suggestionsTab_" + chave).click()
            self._processar_eventos()
            return self.janela.findChild(QObject, "operationalTable_" + chave)

        tabela = abrir_sugestoes("cartas")
        self.assertEqual(tabela.property("count"), 2)
        self.assertEqual(self._item_visual(f"operationalClientCode_{antiga}").property("text"), "SEL-ABERTO")
        self.assertFalse(self.janela.findChild(QObject, "operationalMembershipButton_cartas").property("visible"))
        tabela.setProperty("currentIndex", 1)
        self._processar_eventos()
        self.janela.findChild(QObject, "dismissSuggestionButton_cartas").click()
        dialogo = self.janela.findChild(QObject, "resolveSuggestionDialog_cartas")
        self.assertTrue(dialogo.property("visible"))
        QMetaObject.invokeMethod(dialogo, "accept")
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(tabela.property("count"), 1)
        self.assertEqual(len(self.banco.clientes_da_listagem(lista)), 2)

        self.janela.findChild(QObject, "registerSuggestionButton_cartas").click()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        envio = hoje - timedelta(days=26)
        dialogo.findChild(QObject, "suggestionDateField_cartas").setProperty("text", envio.strftime("%d/%m/%Y"))
        QMetaObject.invokeMethod(dialogo, "accept")
        self._processar_eventos()
        self.assertEqual(tabela.property("count"), 0, self.mensagens_backend)
        self.janela.findChild(QObject, "feedbackGlobal").close()
        QTest.qWait(220)
        self.janela.findChild(QObject, "registeredRecordsTab_cartas").click()
        self._processar_eventos()
        self.assertEqual(tabela.property("count"), 1)

        tabela = abrir_sugestoes("spc")
        self.assertEqual(tabela.property("count"), 1)
        self.assertEqual(self._item_visual(f"operationalClientCode_{antiga}").property("text"), "SEL-ABERTO")
        self.janela.findChild(QObject, "registerSuggestionButton_spc").click()
        dialogo = self.janela.findChild(QObject, "resolveSuggestionDialog_spc")
        self.assertTrue(dialogo.property("visible"))
        QMetaObject.invokeMethod(dialogo, "accept")
        self._processar_eventos()
        self.assertEqual(tabela.property("count"), 0)
        self.assertEqual([item["vinculo_id"] for item in self.banco.painel_acompanhamento("spc")], [antiga])
        self.assertEqual(self.banco.painel_acompanhamento("carta_enviada"), [])
        self.assertEqual(self.qml_warnings, [])

    def test_sugestoes_de_cartas_e_spc_exibem_aviso_de_cobranca_recente(self):
        hoje = date.today()
        lista = self.banco.criar_listagem("Listagem antiga", (hoje - timedelta(days=180)).isoformat())
        self.banco.adicionar_cliente_listagem(lista, self.cliente_aberto)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        enviada_em = datetime.now().replace(microsecond=0) - timedelta(days=6)
        with patch("database.datetime", wraps=datetime) as relogio:
            relogio.now.return_value = enviada_em
            self.banco.marcar_cobranca_enviada(self.vinculo_aberto)
        self.banco.marcar_cobranca_enviada(vinculo)

        nome_icone = "statusIndicatorIcon_cobranca_outra_listagem"
        for chave in ("cartas", "spc"):
            with self.subTest(chave=chave):
                if chave == "spc":
                    self.banco.registrar_carta(vinculo, (hoje - timedelta(days=26)).isoformat())
                self.backend.selecionarPaginaPorChave(chave)
                self._processar_eventos()
                self.janela.findChild(QObject, "suggestionsTab_" + chave).click()
                self._processar_eventos()
                tabela = self.janela.findChild(QObject, "operationalTable_" + chave)
                tabela.forceLayout()
                self._processar_eventos()
                self.assertEqual(tabela.property("count"), 1)
                linha = tabela.property("currentItem")
                icone = self._item_visual(nome_icone, linha)
                self.assertIsNotNone(icone)
                dica = icone.property("modelData")["dica"]
                self.assertIn("Seleção QML", dica)
                self.assertIn(enviada_em.strftime("%d/%m/%Y %H:%M"), dica)

                pagina = self.janela.findChild(QObject, "operationalPage_" + chave)
                expira_em = int((enviada_em + timedelta(days=7)).timestamp() * 1000)
                pagina.setProperty("relogioAcompanhamento", expira_em)
                self._processar_eventos()
                self.assertIsNone(self._item_visual(nome_icone, linha))
                self.assertEqual(tabela.property("count"), 1)
        self.assertEqual(self.qml_warnings, [])

    def test_importar_pagamentos_por_periodo_valida_datas_e_grava_apos_previa(self):
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()
        self.janela.findChild(QObject, "importarPagamentosPorPeriodoButton").click()
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "periodoImportacaoPagamentoDialog")
        inicio = dialogo.findChild(QObject, "inicioPeriodoImportacaoPagamento")
        fim = dialogo.findChild(QObject, "fimPeriodoImportacaoPagamento")
        erro = dialogo.findChild(QObject, "erroPeriodoImportacaoPagamento")
        escolher = dialogo.findChild(QObject, "escolherPlanilhaPorPeriodoButton")
        inicio.setProperty("text", "31/02/2026")
        fim.setProperty("text", "10/07/2026")
        escolher.click()
        self.assertIn("data inicial válida", erro.property("text"))
        inicio.setProperty("text", "11/07/2026")
        escolher.click()
        self.assertTrue(dialogo.property("visible"))
        self.assertIn("anterior", erro.property("text"))

        arquivo = Path(self.tmp.name) / "Pagamentos da semana.xlsx"
        wb = Workbook()
        wb.active.append(["Código", "Nome Cliente"])
        wb.active.append(["SEL-ABERTO", "CLIENTE ABERTO"])
        wb.save(arquivo)
        wb.close()
        inicio.setProperty("text", "05/07/2026")
        escolher.click()
        QTest.qWait(250)
        self.assertFalse(dialogo.property("visible"))
        seletor = self.janela.findChild(QObject, "seletorArquivoPagamentos")
        # Simula a seleção do arquivo sem depender do diálogo nativo em modo offscreen.
        QMetaObject.invokeMethod(seletor, "reject")
        self.assertTrue(seletor.setProperty("selectedFile", QUrl.fromLocalFile(str(arquivo))))
        self.assertTrue(QMetaObject.invokeMethod(seletor, "accepted"))
        self._processar_eventos()
        previa = self.janela.findChild(QObject, "confirmarImportacaoPagamentoDialog")
        self.assertTrue(previa.property("visible"), (
            seletor.property("selectedFile"), self.mensagens_backend,
            [aviso.toString() for aviso in self.qml_warnings],
        ))
        self.assertEqual(self.backend.previewImportacao["periodo"], "05/07/2026 a 10/07/2026")
        self.assertEqual(self.backend.importacoesPagamentos, [])
        QMetaObject.invokeMethod(previa, "accept")
        self._processar_eventos()
        self.assertEqual(self.backend.importacoesPagamentos[0]["data"], "05/07/2026 a 10/07/2026")
        self.assertEqual(self.backend.pagamentosPendentes[0]["vinculoId"], self.vinculo_aberto)

    def test_troca_de_abas_e_filtros_mantem_uma_linha_valida_selecionada(self):
        self.assertIsNotNone(self.pagina)
        self.assertIsNotNone(self.tabela)

        self.pagina.selecionarAbaClientes(0)
        self._processar_eventos()
        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)
        self.assertEqual(self.pagina.property("clienteSelecionadoStatus"), "Em aberto")

        self.pagina.selecionarAbaClientes(1)
        self._processar_eventos()
        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)
        self.assertEqual(self.pagina.property("clienteSelecionadoStatus"), "Excluído")

        self.pagina.selecionarAbaClientes(0)
        self.pagina.setProperty("filtroCliente", "CLIENTE INEXISTENTE")
        self._processar_eventos()
        self.assertEqual(self.pagina.property("vinculoSelecionado"), 0)

        self.pagina.setProperty("filtroCliente", "")
        self._processar_eventos()
        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)
        self.assertEqual(self.pagina.property("clienteSelecionadoStatus"), "Em aberto")

    def test_colunas_exclusao_aparecem_so_na_aba_excluidos_sem_situacao(self):
        for aba in (0, 1, 2, 3, 1):
            self.pagina.selecionarAbaClientes(aba)
            # Row recalcula posições no próximo frame após mudar a visibilidade.
            QTest.qWait(30)
            self._processar_eventos()
            cabecalho = self.tabela.property("headerItem")
            colunas = {item.property("settingsKey"): item for item in cabecalho.childItems()
                       if item.property("settingsKey")}
            labels = [item.property("label") for item in colunas.values() if item.isVisible()]
            self.assertNotIn("SITUAÇÃO", labels)
            self.assertEqual("ACOMPANHAMENTO" in labels, aba != 1)
            self.assertEqual("DATA DA EXCLUSÃO" in labels, aba == 1)
            self.assertEqual("ORIGEM" in labels, aba == 1)
            self.assertEqual(len(labels), 6 if aba == 1 else 5)
            linha = self.tabela.property("currentItem")
            if linha is None:
                continue
            celulas = {}
            pendentes = [linha]
            while pendentes:
                item = pendentes.pop()
                if item.objectName():
                    celulas[item.objectName()] = item
                pendentes.extend(item.childItems())
            self.assertEqual(celulas["acompanhamentoClienteListagem"].isVisible(), aba != 1)
            for nome, campo, chave in (("dataExclusaoClienteListagem", "dataExclusao", "data_exclusao"),
                                      ("origemExclusaoClienteListagem", "origemExclusao", "origem_exclusao")):
                celula = celulas[nome]
                self.assertEqual(celula.isVisible(), aba == 1)
                if aba == 1:
                    registro = next(r for r in self.backend.clientesListagem
                                    if r["vinculoId"] == self.pagina.property("vinculoSelecionado"))
                    self.assertEqual(celula.property("text"), registro[campo])
                    header = colunas["listagens_clientes_" + chave]
                    self.assertAlmostEqual(celula.width(), header.width(), delta=1)
                    self.assertAlmostEqual(celula.mapToScene(QPointF(0, 0)).x(),
                                           header.mapToScene(QPointF(0, 0)).x(), delta=1)
            if aba == 1:
                self.assertFalse(self.pagina.xNaColunaAcompanhamento(600))
        self.assertEqual(self.qml_warnings, [])

    def test_data_exclusao_ordena_cronologicamente_nos_dois_sentidos(self):
        self.banco.excluir_da_listagem(self.vinculo_aberto, "Pagamento", "Manual")
        with self.banco.conexao() as con:
            con.execute("UPDATE listagem_clientes SET data_exclusao='2026-08-01T09:00:00' WHERE id=?", (self.vinculo_aberto,))
            con.execute("UPDATE listagem_clientes SET data_exclusao='2026-07-31T10:00:00' WHERE id<>?", (self.vinculo_aberto,))
        self.backend.abrirListagem(self.listagem)
        self.pagina.selecionarAbaClientes(1)
        self._processar_eventos()
        header = next(item for item in self.tabela.property("headerItem").childItems()
                      if item.property("settingsKey") == "listagens_clientes_data_exclusao")
        for datas in (["2026-07-31T10:00:00", "2026-08-01T09:00:00"],
                      ["2026-08-01T09:00:00", "2026-07-31T10:00:00"]):
            header.sortRequested.emit()
            self._processar_eventos()
            registros = self.pagina.property("clientesExibidos").toVariant()
            self.assertEqual([r["dataExclusaoIso"] for r in registros], datas)
        self.pagina.selecionarAbaClientes(0)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("ordemCliente"), "nome")

    def test_pagamentos_marcados_sao_exibidos_por_listagem_com_abertas_visiveis(self):
        outra_listagem = self.banco.criar_listagem("Outra listagem aberta", "2026-08-15")
        self.banco.adicionar_cliente_listagem(outra_listagem, self.cliente_aberto)
        self.banco.registrar_pagamento_detectado(self.vinculo_aberto, "2026-08-05")
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == self.vinculo_aberto)
        self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "parcial")
        self.backend.atualizarPagamentos()
        self.backend.selecionarPaginaPorChave("pagamentos")
        pagina_pagamentos = self.janela.findChild(QObject, "pagamentosPage")
        self.assertIsNotNone(pagina_pagamentos)
        pagina_pagamentos.setProperty("aba", 2)
        self._processar_eventos()
        QTest.qWait(120)
        self._processar_eventos()

        tabela = self.janela.findChild(QObject, "pagamentosClassificadosTable")
        self.assertIsNotNone(tabela)
        self.assertTrue(tabela.property("groupByListing"))
        self.assertTrue(tabela.property("showOpenListings"))
        tabela.forceTableFocus()
        self._processar_eventos()
        self.assertEqual(tabela.property("selectedPaymentId"), pagamento["pagamento_id"])
        marcado = self.backend.pagamentosClassificados[0]
        self.assertIn("Seleção QML", marcado["listagemGrupo"])
        self.assertIn("Outra listagem aberta", marcado["listagensAbertasDescricao"])

    def _preparar_listagens_por_ano(self):
        self.backend.fecharListagem()
        self.pagina.setProperty("mesAtualListagens", "2026-09")
        datas = ["2026-09-01", "2026-04-01", "2026-03-31", "2025-12-01", "2024-01-01", "2027-01-01"]
        ids = {data: self.banco.criar_listagem("Carteira " + data, data) for data in datas}
        self.backend.atualizar()
        self._processar_eventos()
        return ids

    def _linhas_listagens(self):
        return self.pagina.property("linhasListagens").toVariant()

    def test_listagens_recentes_visiveis_e_anteriores_recolhidas_por_ano(self):
        ids = self._preparar_listagens_por_ano()
        linhas = self._linhas_listagens()
        visiveis = {item["id"] for item in linhas if not item.get("grupo")}
        self.assertEqual(visiveis, {self.listagem, ids["2026-09-01"], ids["2026-04-01"], ids["2027-01-01"]})
        grupos = [item for item in linhas if item.get("grupo") and not item["recente"]]
        self.assertEqual([item["chave"] for item in grupos], ["antigas-2026", "antigas-2025", "antigas-2024"])
        self.assertTrue(all(not item["expandido"] for item in grupos))
        # Na virada do ano, agosto a janeiro ainda são seis meses completos.
        self.pagina.setProperty("mesAtualListagens", "2027-01")
        self._processar_eventos()
        visiveis = {item["id"] for item in self._linhas_listagens() if not item.get("grupo")}
        self.assertEqual(visiveis, {ids["2026-09-01"], ids["2027-01-01"]})
        self.assertEqual(len(self.banco.listar_listagens()), 7)

    def test_expandir_ano_por_teclado_abre_listagem_e_recolher_limpa_selecao(self):
        ids = self._preparar_listagens_por_ano()
        tabela = self.janela.findChild(QObject, "listagensView")
        indice = next(i for i, item in enumerate(self._linhas_listagens()) if item.get("chave") == "antigas-2025")
        tabela.setProperty("currentIndex", indice)
        tabela.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertFalse(self.pagina.property("detalhe"))
        self.assertEqual(self.pagina.property("listagemSelecionada"), 0)
        QTest.keyClick(self.janela, Qt.Key_Down)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("listagemSelecionada"), ids["2025-12-01"])
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertEqual(self.backend.listagemAberta["id"], ids["2025-12-01"])
        self.backend.fecharListagem()
        self._processar_eventos()
        self.assertIn(ids["2025-12-01"], [item["id"] for item in self._linhas_listagens()])
        tabela.setProperty("currentIndex", indice)
        tabela.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Space)
        self._processar_eventos()
        self.assertNotIn(ids["2025-12-01"], [item["id"] for item in self._linhas_listagens()])
        self.assertEqual(self.pagina.property("listagemSelecionada"), 0)

    def test_busca_encontra_listagem_em_ano_recolhido_e_atualizacao_preserva_expansao(self):
        ids = self._preparar_listagens_por_ano()
        self.pagina.setProperty("filtro", "2024")
        self._processar_eventos()
        self.assertEqual([item["id"] for item in self._linhas_listagens() if not item.get("grupo")], [ids["2024-01-01"]])
        self.pagina.setProperty("filtro", "")
        self.pagina.alternarGrupoListagens("antigas-2026")
        self.backend.atualizar()
        self._processar_eventos()
        visiveis = [item["id"] for item in self._linhas_listagens() if not item.get("grupo")]
        self.assertIn(ids["2026-03-31"], visiveis)
        self.assertNotIn(ids["2024-01-01"], visiveis)
        self.pagina.setProperty("filtro", "inexistente")
        self._processar_eventos()
        self.assertEqual(self._linhas_listagens(), [])
        self.assertEqual(self.pagina.property("listagemSelecionada"), 0)

    def _abrir_nova_negociacao(self):
        self.backend.fecharListagem()
        self.backend.selecionarPaginaPorChave("negociacoes")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        QMetaObject.invokeMethod(pagina.findChild(QObject, 'newNegotiationButton_negociacoes'), 'clicked')
        dialogo = pagina.findChild(QObject, 'newNegotiationDialog_negociacoes')
        # onOpened inicializa o formulário após a animação; visible pode ficar
        # verdadeiro antes disso e a inicialização apagaria os passos do teste.
        for _ in range(50):
            if dialogo.property('opened'):
                break
            QTest.qWait(20)
        self._processar_eventos()
        self.assertTrue(dialogo.property('opened'))
        self.assertTrue(dialogo.property('visible'))
        return pagina, dialogo

    def test_nova_negociacao_fluxo_cliente_listagens_dados_e_gravacao(self):
        pagina, dialogo = self._abrir_nova_negociacao()
        pesquisa = dialogo.findChild(QObject, 'newNegotiationSearch')
        pesquisa.setProperty('text', 'SEL-ABERTO')
        self._processar_eventos()
        lista = dialogo.findChild(QObject, 'newNegotiationClients')
        lista.setProperty('currentIndex', 0)
        lista.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertEqual(dialogo.property('etapa'), 1)
        contexto = dialogo.property('contexto')
        self.assertEqual(contexto['nome'], 'CLIENTE ABERTO')
        self.assertEqual(contexto['listagens'][0]['vinculoId'], self.vinculo_aberto)
        self.assertIsNone(self.banco.negociacao(self.vinculo_aberto))
        listagens = dialogo.findChild(QObject, 'newNegotiationListings')
        listagens.setProperty('currentIndex', 0)
        listagens.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertEqual(dialogo.property('etapa'), 2)
        dialogo.findChild(QObject, 'newNegotiationAmount').setProperty('text', '123,45')
        dialogo.findChild(QObject, 'newNegotiationCount').setProperty('value', 3)
        dialogo.findChild(QObject, 'newNegotiationDate').setProperty('text', '11/09/2026')
        dialogo.findChild(QObject, 'newNegotiationDueDate').setProperty('text', '30/09/2026')
        QMetaObject.invokeMethod(dialogo.findChild(QObject, 'newNegotiationSave'), 'clicked')
        QTest.qWait(180)
        self._processar_eventos()
        self.assertFalse(dialogo.property('visible'))
        self.assertFalse(self.backend.centralAberta)
        self.assertEqual(self.banco.negociacao(self.vinculo_aberto)['valor_total'], 123.45)
        self.assertEqual(len(self.banco.parcelas_negociacao(self.vinculo_aberto)), 3)
        self.assertEqual(pagina.property('selecionado'), self.vinculo_aberto)

    def test_nova_negociacao_cancelar_voltar_e_erro_preservam_rascunho_sem_gravar(self):
        _, dialogo = self._abrir_nova_negociacao()
        dialogo.setProperty('clienteId', self.cliente_aberto)
        dialogo.avancar()
        dialogo.setProperty('vinculoId', self.vinculo_aberto)
        dialogo.avancar()
        valor = dialogo.findChild(QObject, 'newNegotiationAmount')
        valor.setProperty('text', '150')
        dialogo.findChild(QObject, 'newNegotiationDueDate').setProperty('text', '31/02/2026')
        dialogo.salvar()
        self.assertTrue(dialogo.property('visible'))
        self.assertIn('datas válidas', dialogo.property('erro'))
        self.assertEqual(valor.property('text'), '150')
        QMetaObject.invokeMethod(dialogo.findChild(QObject, 'newNegotiationBack'), 'clicked')
        self.assertEqual(dialogo.property('etapa'), 1)
        QMetaObject.invokeMethod(dialogo.findChild(QObject, 'newNegotiationCancel'), 'clicked')
        QTest.qWait(180)
        self._processar_eventos()
        self.assertFalse(dialogo.property('visible'))
        self.assertIsNone(self.banco.negociacao(self.vinculo_aberto))

    def test_nova_negociacao_cliente_sem_listagens_nao_avanca_para_dados(self):
        cliente = self.banco.salvar_cliente('SEM-LISTA', 'SEM LISTAGENS')
        _, dialogo = self._abrir_nova_negociacao()
        dialogo.setProperty('clienteId', cliente)
        dialogo.avancar()
        self._processar_eventos()
        self.assertEqual(dialogo.property('etapa'), 1)
        self.assertIn('nenhuma listagem', dialogo.property('contexto')['erro'])
        self.assertFalse(dialogo.findChild(QObject, 'newNegotiationNext').property('enabled'))
        dialogo.avancar()
        self.assertEqual(dialogo.property('etapa'), 1)
        dialogo.close()
        QTest.qWait(180)

    def test_listagens_reaplicam_data_decrescente_como_ordem_padrao(self):
        self.backend.fecharListagem()
        self._processar_eventos()
        self.assertEqual(self.pagina.property("ordemListagem"), "dataIso")
        self.assertFalse(self.pagina.property("ordemListagemAsc"))

        self.pagina.trocarOrdemListagem("nome")
        self.assertEqual(self.pagina.property("ordemListagem"), "nome")
        self.assertTrue(self.pagina.property("ordemListagemAsc"))

        self.pagina.trocarOrdemListagem("dataIso")
        self.assertEqual(self.pagina.property("ordemListagem"), "dataIso")
        self.assertFalse(self.pagina.property("ordemListagemAsc"))

        self.pagina.trocarOrdemListagem("nome")
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.backend.fecharListagem()
        self._processar_eventos()
        self.assertEqual(self.pagina.property("ordemListagem"), "dataIso")
        self.assertFalse(self.pagina.property("ordemListagemAsc"))

    def test_pesquisa_mantem_foco_ao_digitar_e_entra_na_lista_com_enter(self):
        self.assertIsNotNone(self.pesquisa)
        self.pesquisa.forceActiveFocus()
        self.pesquisa.setProperty("text", "C")
        self._processar_eventos()
        self.assertTrue(self.pesquisa.property("activeFocus"))

        self.pesquisa.setProperty("text", "CLIENTE ABERTO")
        self._processar_eventos()
        self.assertTrue(self.pesquisa.property("activeFocus"))
        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)

        self.pagina.finalizarPesquisaCliente()
        self._processar_eventos()
        self.assertTrue(self.tabela.property("activeFocus"))

    def test_pesquisa_limpa_ao_voltar_e_reabrir_listagem(self):
        self.pesquisa.setProperty("text", "inexistente")
        self._processar_eventos()
        self.assertEqual(self.tabela.property("count"), 0)

        QTest.keyClick(self.janela, Qt.Key_Escape)
        self._processar_eventos()
        self.assertFalse(self.pagina.property("detalhe"))
        self.assertEqual(self.pesquisa.property("text"), "")

        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.assertEqual(self.tabela.property("count"), 1)

    def test_pesquisa_limpa_ao_sair_da_pagina_com_listagem_aberta(self):
        self.pesquisa.setProperty("text", "inexistente")
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.assertEqual(self.pesquisa.property("text"), "inexistente")

        self.backend.selecionarPaginaPorChave("clientes")
        self._processar_eventos()
        self.assertEqual(self.pesquisa.property("text"), "")

        self.backend.selecionarPaginaPorChave("listagens")
        self._processar_eventos()
        self.assertTrue(self.pagina.property("detalhe"))
        self.assertEqual(self.tabela.property("count"), 1)

    def test_delete_na_tabela_abre_exclusao_do_cliente_selecionado(self):
        self.pagina.selecionarAbaClientes(0)
        self._processar_eventos()
        self.pesquisa.forceActiveFocus()
        self.pesquisa.setProperty("text", "CLIENTE ABERTO")
        self._processar_eventos()
        self.assertTrue(self.pesquisa.property("activeFocus"))
        self.pagina.finalizarPesquisaCliente()
        self._processar_eventos()
        self.assertTrue(self.tabela.property("activeFocus"))
        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)

        QTest.keyClick(self.janela, Qt.Key_Delete)
        self._processar_eventos()

        self.assertTrue(self.dialogo_exclusao.property("visible"))
        vinculo = self.pagina.property("vinculoSelecionado")
        self.motivo_exclusao.setProperty("currentIndex", 0)
        self.motivo_exclusao.forceActiveFocus()
        self._processar_eventos()

        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        registro = next(item for item in self.banco.clientes_da_listagem(self.listagem)
                        if item["vinculo_id"] == vinculo)
        self.assertEqual(registro["status"], "excluido")

    def test_botao_excluir_da_listagem_em_cartas_preserva_etapa_e_permite_restaurar(self):
        self.banco.registrar_carta(self.vinculo_aberto, date.today().isoformat())
        self.backend.selecionarPaginaPorChave("cartas")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, "operationalPage_cartas")
        tabela = self.janela.findChild(QObject, "operationalTable_cartas")
        dialogo = self.janela.findChild(QObject, "operationalDeleteDialog_cartas")
        motivo = self.janela.findChild(QObject, "operationalDeleteReason_cartas")
        self.assertIsNotNone(pagina)
        self.assertIsNotNone(tabela)
        self.assertGreater(pagina.property("selecionado"), 0)
        tabela.forceActiveFocus()

        QMetaObject.invokeMethod(pagina.findChild(QObject, 'operationalMembershipButton_cartas'), 'clicked')
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        motivo.setProperty("currentIndex", 0)
        motivo.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        registro = next(item for item in self.banco.clientes_da_listagem(self.listagem)
                        if item["vinculo_id"] == self.vinculo_aberto)
        self.assertEqual(registro["status"], "excluido")
        self.assertEqual(registro["etapa_cobranca"], "carta_enviada")
        self.assertEqual(len(self.backend.operacionalRegistros), 1)
        self.assertEqual(self.backend.operacionalRegistros[0]["statusCodigo"], "excluido")
        self.assertEqual(pagina.property("selecionadoStatus"), "excluido")

        tabela.forceActiveFocus()
        QMetaObject.invokeMethod(pagina.findChild(QObject, 'operationalMembershipButton_cartas'), 'clicked')
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        QMetaObject.invokeMethod(dialogo, "accept")
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertFalse(dialogo.property("visible"))

        restaurado = next(item for item in self.banco.clientes_da_listagem(self.listagem)
                          if item["vinculo_id"] == self.vinculo_aberto)
        self.assertEqual((restaurado["status"], restaurado["etapa_cobranca"]),
                         ("em_aberto", "carta_enviada"))

    def test_retirar_de_cartas_confirma_cancela_e_remove_so_a_linha_selecionada(self):
        self.banco.registrar_carta(self.vinculo_aberto, '2026-08-01')
        outro = next(r['vinculo_id'] for r in self.banco.clientes_da_listagem(self.listagem)
                     if r['vinculo_id'] != self.vinculo_aberto)
        self.banco.registrar_carta(outro, '2026-08-02')
        self.backend.selecionarPaginaPorChave("cartas")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_cartas')
        tabela = self.janela.findChild(QObject, 'operationalTable_cartas')
        botao = pagina.findChild(QObject, 'removeFromLettersButton')
        dialogo = pagina.findChild(QObject, 'removeFromLettersDialog')
        motivo = pagina.findChild(QObject, 'removeFromLettersReason')
        QMetaObject.invokeMethod(botao, 'clicked')
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(dialogo.property('alvo'), self.vinculo_aberto)
        self.assertIn('Seleção QML', dialogo.property('resumo'))
        QTest.keyClick(self.janela, Qt.Key_Escape)
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(tabela.property('count'), 2)
        tabela.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Delete)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        motivo.setProperty('text', 'Acompanhamento finalizado')
        motivo.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(tabela.property('count'), 1)
        self.assertEqual(pagina.property('selecionado'), outro)
        self.assertEqual(self.backend.operacionalMetricas['total'], 1)
        registro = next(r for r in self.banco.clientes_da_listagem(self.listagem)
                        if r['vinculo_id'] == self.vinculo_aberto)
        self.assertEqual((registro['etapa_cobranca'], registro['status']), ('cobranca', 'em_aberto'))
        self.assertEqual(registro['carta_enviada_em'], '2026-08-01')
        self.assertTrue(any('Acompanhamento finalizado' in e['descricao']
                            for e in self.banco.linha_tempo(self.cliente_aberto)))
        self.assertEqual(self.qml_warnings, [])

    def test_retirada_cartas_falha_preserva_dialogo_motivo_e_alvo(self):
        self.banco.registrar_carta(self.vinculo_aberto, '2026-08-01')
        self.backend.selecionarPaginaPorChave("cartas")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_cartas')
        pagina.abrirRetiradaCartaSelecionada()
        self._processar_eventos()
        dialogo = pagina.findChild(QObject, 'removeFromLettersDialog')
        motivo = pagina.findChild(QObject, 'removeFromLettersReason')
        motivo.setProperty('text', 'Conferência manual')
        with patch.object(self.banco, 'retirar_de_cartas_enviadas', side_effect=ValueError('Falha simulada')):
            QMetaObject.invokeMethod(dialogo, 'accept')
            QTest.qWait(220)
            self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(dialogo.property('alvo'), self.vinculo_aberto)
        self.assertEqual(motivo.property('text'), 'Conferência manual')
        self.assertEqual(self.backend.operacionalMetricas['total'], 1)
        self.assertTrue(pagina.property('dialogoAberto'))
        self.assertEqual(self.qml_warnings, [])

    def test_retirar_do_spc_confirma_e_preserva_vinculo(self):
        self.banco.registrar_spc(self.vinculo_aberto, '2026-08-01')
        self.backend.selecionarPaginaPorChave("spc")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_spc')
        tabela = self.janela.findChild(QObject, 'operationalTable_spc')
        botao = pagina.findChild(QObject, 'removeFromSpcButton')
        dialogo = pagina.findChild(QObject, 'removeFromSpcDialog')
        motivo = pagina.findChild(QObject, 'removeFromSpcReason')
        self.assertEqual(tabela.property('count'), 1)

        QMetaObject.invokeMethod(botao, 'clicked')
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(dialogo.property('alvo'), self.vinculo_aberto)
        QTest.keyClick(self.janela, Qt.Key_Escape)
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(tabela.property('count'), 1)

        tabela.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Delete)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        motivo.setProperty('text', 'Retirado no sistema do SPC')
        QMetaObject.invokeMethod(dialogo, 'accept')
        QTest.qWait(220)
        self._processar_eventos()

        self.assertEqual(tabela.property('count'), 0)
        registro = next(item for item in self.banco.clientes_da_listagem(self.listagem)
                        if item['vinculo_id'] == self.vinculo_aberto)
        self.assertEqual((registro['etapa_cobranca'], registro['status']),
                         ('cobranca', 'em_aberto'))
        self.assertEqual(registro['spc_incluido_em'], '2026-08-01')
        self.assertTrue(any('Retirado no sistema do SPC' in item['descricao']
                            for item in self.banco.linha_tempo(self.cliente_aberto)))
        self.assertEqual(self.qml_warnings, [])

    def test_exclusao_de_listagem_atrasada_pergunta_se_deve_retirar_do_spc(self):
        listagem_spc = self.banco.criar_listagem('SPC relacionado', '2026-06-15')
        self.banco.adicionar_cliente_listagem(listagem_spc, self.cliente_aberto)
        vinculo_spc = self.banco.clientes_da_listagem(listagem_spc)[0]['vinculo_id']
        self.banco.registrar_spc(vinculo_spc, '2026-07-01')
        self.backend.atualizarTudo()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        self.pagina.acionarExclusaoSelecionado()
        self._processar_eventos()
        self.motivo_exclusao.setProperty('currentIndex', 0)
        QMetaObject.invokeMethod(self.dialogo_exclusao, 'accept')
        QTest.qWait(220)
        self._processar_eventos()

        pergunta = self.janela.findChild(QObject, 'confirmRemoveFromSpcAfterListDelete')
        self.assertTrue(pergunta.property('visible'))
        mensal = next(item for item in self.banco.clientes_da_listagem(self.listagem)
                      if item['vinculo_id'] == self.vinculo_aberto)
        self.assertEqual(mensal['status'], 'excluido')
        self.assertEqual(self.banco.clientes_da_listagem(listagem_spc)[0]['etapa_cobranca'], 'spc')

        QMetaObject.invokeMethod(pergunta, 'accept')
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(self.banco.clientes_da_listagem(listagem_spc)[0]['etapa_cobranca'],
                         'cobranca')
        self.assertEqual(self.qml_warnings, [])

    def test_negociacao_delete_arquiva_e_restaura_sem_excluir_listagem(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 100, quantidade=2,
                                    primeiro_vencimento='2026-09-01', data_negociacao='2026-08-01')
        parcelas = self.banco.parcelas_negociacao(self.vinculo_aberto)
        self.backend.selecionarPaginaPorChave("negociacoes")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        tabela = self.janela.findChild(QObject, 'operationalTable_negociacoes')
        dialogo = pagina.findChild(QObject, 'negotiationArchiveDialog')
        motivo = pagina.findChild(QObject, 'negotiationArchiveReason')
        filtro = pagina.findChild(QObject, 'negotiationStatusFilter')
        tabela.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Delete)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(dialogo.property('alvo'), self.vinculo_aberto)
        motivo.setProperty('text', 'Acordo duplicado')
        motivo.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(self.banco.negociacao(self.vinculo_aberto)['status'], 'arquivada')
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo_aberto), parcelas)
        self.assertEqual(tabela.property('count'), 0)
        self.assertEqual(pagina.property('selecionado'), 0)
        vinculo = next(r for r in self.banco.clientes_da_listagem(self.listagem) if r['vinculo_id'] == self.vinculo_aberto)
        self.assertEqual(vinculo['status'], 'em_aberto')
        filtro.setProperty('currentIndex', 1)
        self._processar_eventos()
        self.assertEqual(tabela.property('count'), 1)
        pagina.abrirArquivamentoSelecionado()
        self._processar_eventos()
        self.assertTrue(dialogo.property('restauracao'))
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        self.assertEqual(self.banco.negociacao(self.vinculo_aberto)['status'], 'ativa')
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo_aberto), parcelas)
        self.assertEqual(self.qml_warnings, [])

    def test_quitacao_move_acordo_para_historico_e_atualiza_central_e_selecao(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 100, quantidade=1,
                                    primeiro_vencimento='2026-09-01', data_negociacao='2026-08-01')
        parcela = self.banco.parcelas_negociacao(self.vinculo_aberto)[0]['id']
        self.backend.selecionarPaginaPorChave("negociacoes")
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, 'clientCenter')
        central.setProperty('aba', 4)
        self.assertTrue(self.backend.pagarParcelaCentral(parcela, '2026-09-01'))
        self._processar_eventos()
        self.assertTrue(central.property('negociacaoArquivada'))
        self.assertFalse(self.janela.findChild(QObject, 'ajustarNegociacaoButton').property('enabled'))
        self.assertEqual(len(self.backend.centralParcelas), 1)
        self.assertEqual(self.backend.centralParcelas[0]['pagamento'], '01/09/2026')
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        tabela = self.janela.findChild(QObject, 'operationalTable_negociacoes')
        self.assertEqual(tabela.property('count'), 0)
        self.assertEqual(pagina.property('selecionado'), 0)
        pagina.findChild(QObject, 'negotiationStatusFilter').setProperty('currentIndex', 1)
        self._processar_eventos()
        self.assertEqual(tabela.property('count'), 1)
        self.assertEqual(pagina.property('selecionado'), self.vinculo_aberto)
        self.assertEqual(pagina.findChild(QObject, 'negotiationArchiveButton').property('text'),
                         'Restaurar negociação')
        self.assertEqual(self.qml_warnings, [])

    def test_coluna_parcela_esperada_exclusiva_negociacoes_ordena_por_data_real(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 100, quantidade=1, primeiro_vencimento='2027-01-02')
        outro = self.banco.salvar_cliente('OUTRA-DATA', 'Z OUTRO ACORDO')
        self.banco.adicionar_cliente_listagem(self.listagem, outro)
        v2 = next(r['vinculo_id'] for r in self.banco.clientes_da_listagem(self.listagem) if r['cliente_id'] == outro)
        self.banco.salvar_negociacao(v2, 100, quantidade=1, primeiro_vencimento='2026-12-15')
        self.backend.selecionarPaginaPorChave("negociacoes"); self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        tabela = self.janela.findChild(QObject, 'operationalTable_negociacoes')
        cabecalho = self.janela.findChild(QObject, 'expectedInstallmentHeader_negociacoes')
        self.assertTrue(cabecalho.property('visible'))
        self.assertEqual(self._item_visual('expectedInstallmentDate_' + str(v2)).property('text'), '15/12/2026')
        QMetaObject.invokeMethod(cabecalho, 'sortRequested'); self._processar_eventos()
        tabela.setProperty('currentIndex', 0); self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), v2)
        QMetaObject.invokeMethod(cabecalho, 'sortRequested'); self._processar_eventos()
        tabela.setProperty('currentIndex', 0); self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), self.vinculo_aberto)
        for chave in ('cartas', 'spc'):
            self.backend.selecionarPaginaPorChave(chave); self._processar_eventos()
            self.assertFalse(self.janela.findChild(QObject, 'expectedInstallmentHeader_' + chave).property('visible'))
        self.assertEqual(self.qml_warnings, [])

    def test_coluna_codigo_operacional_exibe_codigo_erp_e_ordena(self):
        cliente = self.banco.salvar_cliente("00027", "Z OUTRO CLIENTE")
        self.banco.adicionar_cliente_listagem(self.listagem, cliente)
        outro_vinculo = next(item["vinculo_id"] for item in self.banco.clientes_da_listagem(self.listagem)
                             if item["cliente_id"] == cliente)

        for chave in ("cartas", "spc", "negociacoes"):
            with self.subTest(pagina=chave):
                for vinculo in (self.vinculo_aberto, outro_vinculo):
                    if chave == "cartas":
                        self.banco.registrar_carta(vinculo, "2026-08-01")
                    elif chave == "spc":
                        self.banco.registrar_spc(vinculo, "2026-08-26")
                    else:
                        self.banco.salvar_negociacao(vinculo, 100, quantidade=1, primeiro_vencimento="2026-12-15")

                self.backend.selecionarPaginaPorChave(chave)
                self._processar_eventos()
                pagina = self.janela.findChild(QObject, f"operationalPage_{chave}")
                tabela = pagina.findChild(QObject, f"operationalTable_{chave}")
                cabecalho = pagina.findChild(QObject, f"operationalCodeHeader_{chave}")
                celula = self._item_visual(f"operationalClientCode_{outro_vinculo}", tabela)
                self.assertTrue(cabecalho.property("visible"))
                self.assertEqual(cabecalho.property("label"), "CÓDIGO")
                self.assertEqual(celula.property("text"), "00027")
                self.assertEqual(celula.width(), cabecalho.width())

                for primeiro in (outro_vinculo, self.vinculo_aberto):
                    QMetaObject.invokeMethod(cabecalho, "sortRequested")
                    self._processar_eventos()
                    tabela.setProperty("currentIndex", 0)
                    self.assertEqual(pagina.property("selecionado"), primeiro)
        self.assertEqual(self.qml_warnings, [])

    def test_cabecalhos_operacionais_compactos_mantem_controles_e_espaco_da_tabela(self):
        for largura, altura in [(1366, 768), (900, 640), (640, 480)]:
            self.janela.setWidth(largura)
            self.janela.setHeight(altura)
            for chave in ('cartas', 'negociacoes', 'spc'):
                with self.subTest(tamanho=(largura, altura), pagina=chave):
                    self.backend.selecionarPaginaPorChave(chave)
                    QTest.qWait(220)
                    self._processar_eventos()
                    pagina = self.janela.findChild(QObject, 'operationalPage_' + chave)
                    metricas = pagina.findChild(QObject, 'operationalMetrics_' + chave)
                    painel = pagina.findChild(QObject, 'operationalTablePanel_' + chave)
                    self.assertLessEqual(metricas.property('height'), 48)
                    self.assertLessEqual(painel.property('y'), 180)
                    self.assertGreaterEqual(painel.property('height'), 200)
                    nomes = ['operationalSearch_' + chave, 'operationalMembershipButton_' + chave,
                             'operationalOpenCenter_' + chave]
                    if chave == 'negociacoes':
                        nomes += ['negotiationStatusFilter', 'negotiationArchiveButton', 'newNegotiationButton_negociacoes']
                    elif chave == 'cartas':
                        nomes += ['removeFromLettersButton']
                    for nome in nomes:
                        controle = self._item_visual(nome, pagina)
                        self.assertIsNotNone(controle, nome)
                        self.assertTrue(controle.isVisible(), nome)
                        ponto = controle.mapToItem(pagina, QPointF(0, 0))
                        self.assertGreaterEqual(ponto.x(), 0, nome)
                        self.assertLessEqual(ponto.x() + controle.width(), pagina.width() + 1, nome)
                        self.assertLessEqual(ponto.y() + controle.height(), painel.property('y'), nome)
        self.assertEqual(self.qml_warnings, [])

    def test_negociacao_arquivamento_invalido_preserva_dialogo_e_alvo(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 100, quantidade=2,
                                    primeiro_vencimento='2026-09-01', data_negociacao='2026-08-01')
        self.backend.selecionarPaginaPorChave("negociacoes")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        dialogo = pagina.findChild(QObject, 'negotiationArchiveDialog')
        pagina.abrirArquivamentoSelecionado()
        self._processar_eventos()
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(dialogo.property('alvo'), self.vinculo_aberto)
        self.assertEqual(self.banco.negociacao(self.vinculo_aberto)['status'], 'ativa')

    def test_negociacao_filtro_limpa_selecao_e_atualizacao_mantem_id(self):
        outro = self.banco.salvar_cliente('NEG-UI', 'OUTRO ACORDO')
        self.banco.adicionar_cliente_listagem(self.listagem, outro)
        v2 = next(r['vinculo_id'] for r in self.banco.clientes_da_listagem(self.listagem) if r['cliente_id'] == outro)
        for v in (self.vinculo_aberto, v2):
            self.banco.salvar_negociacao(v, 100, quantidade=2,
                                        primeiro_vencimento='2026-09-01', data_negociacao='2026-08-01')
        self.backend.selecionarPaginaPorChave("negociacoes")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'operationalPage_negociacoes')
        tabela = self.janela.findChild(QObject, 'operationalTable_negociacoes')
        tabela.setProperty('currentIndex', 1)
        self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), v2)
        self.backend.carregarEtapaOperacional('negociacoes')
        self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), v2)
        pagina.setProperty('filtro', 'NENHUM RESULTADO')
        self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), 0)
        pagina.setProperty('filtro', 'OUTRO ACORDO')
        self._processar_eventos()
        self.assertEqual(pagina.property('selecionado'), v2)

    def _abrir_cobranca_parcela_teste(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 400, quantidade=4,
                                    primeiro_vencimento='2026-08-05', data_negociacao='2026-07-30')
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, 'clientCenter')
        central.setProperty('aba', 4)
        tabela = self.janela.findChild(QObject, 'clientInstallmentsTable')
        tabela.setProperty('currentIndex', 1)
        self._processar_eventos()
        QTest.qWait(220)
        botao = self.janela.findChild(QObject, 'enviarCobrancaParcelaButton')
        return central, tabela, botao

    def test_plataforma_whatsapp_selecao_persistida_compartilhada_e_rascunho(self):
        self.janela.findChild(QObject, 'abrirWhatsAppListagemButton').click()
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, 'confirmarCobrancaListagem')
        seletor = dialogo.findChild(QObject, 'plataformaWhatsAppCombo')
        self.assertIsNotNone(seletor)
        texto = self.janela.findChild(QObject, 'mensagemWhatsAppListagem')
        texto.setProperty('text', 'Texto manual & atenção.')
        seletor.setProperty('currentIndex', 1)
        seletor.activated.emit(1)
        self._processar_eventos()
        self.assertEqual(self.backend.plataformaWhatsApp, 'desktop')
        self.assertEqual(texto.property('text'), 'Texto manual & atenção.')
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        self.assertTrue(self.urls_abertas[-1].toString().startswith('whatsapp://send?phone='))
        QMetaObject.invokeMethod(self.janela.findChild(QObject, 'confirmarEnvioWhatsAppListagem'), 'reject')
        self._processar_eventos()
        _, _, botao = self._abrir_cobranca_parcela_teste()
        botao.click()
        self._processar_eventos()
        parcela = self.janela.findChild(QObject, 'previaCobrancaParcelaDialog')
        seletor_parcela = parcela.findChild(QObject, 'plataformaWhatsAppCombo')
        self.assertEqual(seletor_parcela.property('currentIndex'), 1)
        seletor_parcela.setProperty('currentIndex', 0)
        seletor_parcela.activated.emit(0)
        self._processar_eventos()
        QMetaObject.invokeMethod(parcela, 'accept')
        self._processar_eventos()
        self.assertTrue(self.urls_abertas[-1].toString().startswith('https://web.whatsapp.com/send?phone='))
        self.assertEqual(self.config.value('whatsapp/plataforma'), 'web')
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.assertEqual(self.qml_warnings, [])

    def test_cobranca_parcela_botao_ao_lado_de_ajustar_envia_selecao_e_confirma_historico(self):
        central, tabela, botao = self._abrir_cobranca_parcela_teste()
        ajustar = self.janela.findChild(QObject, 'ajustarNegociacaoButton')
        self.assertEqual(botao.parentItem(), ajustar.parentItem())
        self.assertLess(botao.x(), ajustar.x())
        self.assertTrue(botao.property('enabled'))
        parcela = self.backend.centralParcelas[1]['id']
        botao.click(); self._processar_eventos()
        previa = self.janela.findChild(QObject, 'previaCobrancaParcelaDialog')
        texto = self.janela.findChild(QObject, 'textoCobrancaParcelaField')
        self.assertTrue(previa.property('visible'))
        self.assertIn('parcela nº 2', texto.property('text'))
        self.assertIn('05/09/2026', texto.property('text'))
        mensagem = texto.property('text') + '\nTexto personalizado.'
        texto.setProperty('text', mensagem)
        # Mesmo que a seleção mude, a confirmação continua ligada à prévia aberta.
        tabela.setProperty('currentIndex', 2); self._processar_eventos()
        QMetaObject.invokeMethod(previa, 'accept'); self._processar_eventos()
        self.assertEqual(len(self.urls_abertas), 1)
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        confirmacao = self.janela.findChild(QObject, 'confirmarEnvioCobrancaParcelaDialog')
        self.assertTrue(confirmacao.property('visible'))
        QMetaObject.invokeMethod(confirmacao, 'accept'); self._processar_eventos()
        import json
        registro = self.banco.historico_cobrancas(self.cliente_aberto)[0]
        self.assertEqual(registro['mensagem'], mensagem)
        self.assertEqual(json.loads(registro['listagens_contexto'])[0]['parcela']['id'], parcela)
        self.assertEqual(self.qml_warnings, [])

    def test_agendamento_parcela_valida_data_salva_por_enter_e_reabre(self):
        central, tabela, _ = self._abrir_cobranca_parcela_teste()
        parcela = self.backend.centralParcelas[1]['id']
        vencimento = self.backend.centralParcelas[1]['vencimentoIso']
        botao = self.janela.findChild(QObject, 'scheduleInstallmentButton')
        self.assertTrue(botao.property('enabled'))
        botao.click(); self._processar_eventos()
        dialogo = self.janela.findChild(QObject, 'installmentScheduleDialog')
        QTest.qWait(220); self._processar_eventos()
        data = self.janela.findChild(QObject, 'installmentScheduleDateField')
        nota = self.janela.findChild(QObject, 'installmentScheduleNoteField')
        salvar = self.janela.findChild(QObject, 'saveInstallmentScheduleButton')
        self.assertTrue(dialogo.property('visible'))
        self.assertTrue(central.property('subdialogoAberto'))
        data.setProperty('text', '31/02/2026')
        nota.setProperty('text', 'Pagamento combinado')
        salvar.click(); self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertEqual(nota.property('text'), 'Pagamento combinado')
        self.assertTrue(self.janela.findChild(QObject, 'installmentScheduleError').property('visible'))
        data.setProperty('text', '15/10/2026')
        data.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Return); self._processar_eventos()
        QTest.qWait(220); self._processar_eventos()
        self.assertFalse(dialogo.property('visible'))
        self.assertEqual(central.property('parcelaSelecionada'), parcela)
        self.assertEqual(self.backend.centralParcelas[1]['agendadoIso'], '2026-10-15')
        self.assertEqual(self.backend.centralParcelas[1]['vencimentoIso'], vencimento)
        self.assertEqual(self.backend.centralParcelas[0]['agendadoIso'], '')
        botao.click(); self._processar_eventos()
        QTest.qWait(220); self._processar_eventos()
        self.assertEqual(data.property('text'), '15/10/2026')
        self.assertEqual(nota.property('text'), 'Pagamento combinado')
        # Os botões permanecem dentro do diálogo em uma janela menor.
        self.janela.setWidth(800); self.janela.setHeight(600); self._processar_eventos()
        QTest.qWait(220); self._processar_eventos()
        ponto = salvar.mapToScene(QPointF(0, 0))
        self.assertGreaterEqual(ponto.y(), 0)
        self.assertLessEqual(ponto.y() + salvar.height(), self.janela.height())
        self.janela.findChild(QObject, 'cancelInstallmentScheduleButton').click()
        self._processar_eventos(); QTest.qWait(220)
        cancelar = self.janela.findChild(QObject, 'cancelInstallmentScheduleDialog')
        self.assertTrue(cancelar.property('visible'))
        QMetaObject.invokeMethod(cancelar, 'accept'); self._processar_eventos()
        self.assertEqual(self.backend.centralParcelas[1]['agendadoIso'], '')
        self.assertEqual(self.backend.centralParcelas[1]['vencimentoIso'], vencimento)
        self.assertEqual(self.qml_warnings, [])

    def test_cobranca_parcela_cancelar_ou_falhar_mantem_historico_e_rascunho(self):
        central, tabela, botao = self._abrir_cobranca_parcela_teste()
        botao.click(); self._processar_eventos()
        previa = self.janela.findChild(QObject, 'previaCobrancaParcelaDialog')
        texto = self.janela.findChild(QObject, 'textoCobrancaParcelaField')
        texto.setProperty('text', 'Lembrete editado mantido na falha.')
        original = self.backend._abrir_url
        self.backend._abrir_url = lambda u: False
        QMetaObject.invokeMethod(previa, 'accept'); self._processar_eventos()
        self.assertTrue(previa.property('visible'))
        self.assertEqual(texto.property('text'), 'Lembrete editado mantido na falha.')
        self.backend._abrir_url = original
        QMetaObject.invokeMethod(previa, 'accept'); self._processar_eventos()
        confirmacao = self.janela.findChild(QObject, 'confirmarEnvioCobrancaParcelaDialog')
        QMetaObject.invokeMethod(confirmacao, 'reject'); self._processar_eventos()
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.assertEqual(self.qml_warnings, [])

    def test_cobranca_parcela_paga_ou_arquivada_desabilita_botao(self):
        central, tabela, botao = self._abrir_cobranca_parcela_teste()
        parcela = self.backend.centralParcelas[1]['id']
        self.backend.pagarParcelaCentral(parcela, '2026-09-01'); self._processar_eventos()
        self.assertFalse(botao.property('enabled'))
        self.backend.reabrirParcelaCentral(parcela); self._processar_eventos()
        self.assertTrue(botao.property('enabled'))
        self.backend.arquivarNegociacaoOperacional(self.vinculo_aberto, 'Teste'); self._processar_eventos()
        self.assertFalse(botao.property('enabled'))
        self.assertEqual(self.urls_abertas, [])

    def test_parcela_direta_usa_data_do_acordo_e_numero_livre_apos_exclusao(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 300, quantidade=3,
                                    primeiro_vencimento='2026-09-01', data_negociacao='2026-08-05')
        parcelas = self.banco.parcelas_negociacao(self.vinculo_aberto)
        self.banco.excluir_parcela_negociacao(parcelas[1]['id'])
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, 'clientCenter')
        central.setProperty('aba', 4)
        central.novaParcela()
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, 'clientInstallmentDialog')
        numero = self.janela.findChild(QObject, 'clientInstallmentNumber')
        valor = self.janela.findChild(QObject, 'clientInstallmentValue')
        vencimento = self.janela.findChild(QObject, 'clientInstallmentDueDate')
        self.assertEqual(numero.property('value'), 4)
        valor.setProperty('text', '80,50')
        vencimento.setProperty('text', '01/12/2026')
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        self.assertEqual(self.banco.negociacao(self.vinculo_aberto)['data_negociacao'], '2026-08-05')
        self.assertEqual([p['numero'] for p in self.banco.parcelas_negociacao(self.vinculo_aberto)], [1, 3, 4])
        self.assertEqual(self.qml_warnings, [])

    def test_marcar_cobranca_preserva_cliente_e_posicao_vertical(self):
        for indice in range(40):
            cliente = self.banco.salvar_cliente(
                f"SCROLL-{indice:02d}", f"CLIENTE POSICAO {indice:02d}",
                telefone=f"11999{indice:02d}88{indice:02d}"
            )
            self.banco.adicionar_cliente_listagem(self.listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        indice_alvo = 28
        self.tabela.setProperty("currentIndex", indice_alvo)
        self._processar_eventos()
        vinculo_alvo = self.pagina.property("vinculoSelecionado")
        self.tabela.setProperty("contentY", 720.0)
        self.tabela.forceActiveFocus()
        self._processar_eventos()
        posicao_antes = float(self.tabela.property("contentY"))
        self.assertGreater(posicao_antes, 100)

        dialogo = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        confirmar_envio = self.janela.findChild(QObject, "confirmarEnvioWhatsAppListagem")
        acompanhamento = self.janela.findChild(QObject, "acompanhamentoListagem")
        self.assertIsNotNone(dialogo)
        self.assertIsNotNone(confirmar_envio)
        self.assertIsNotNone(acompanhamento)
        QTest.keyClick(self.janela, Qt.Key_Return, Qt.ShiftModifier)
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))

        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()

        self.assertFalse(dialogo.property("opened"))
        self.assertEqual(len(self.urls_abertas), 1, self.mensagens_backend)
        self.assertTrue(confirmar_envio.property("visible"), self.mensagens_backend)
        registro_antes = next(
            item for item in self.backend.clientesListagem
            if item["vinculoId"] == vinculo_alvo
        )
        self.assertEqual(registro_antes["totalCobrancas"], 0)

        QMetaObject.invokeMethod(confirmar_envio, "accept")
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        self.assertFalse(confirmar_envio.property("visible"))
        self.assertFalse(acompanhamento.property("opened"))
        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo_alvo)
        self.assertEqual(self.tabela.property("currentIndex"), indice_alvo)
        self.assertAlmostEqual(float(self.tabela.property("contentY")), posicao_antes, delta=1.0)
        self.assertTrue(self.tabela.property("activeFocus"))
        registro = next(
            item for item in self.backend.clientesListagem
            if item["vinculoId"] == vinculo_alvo
        )
        self.assertEqual(registro["totalCobrancas"], 1)

        self.assertFalse(dialogo.property("opened"))

    def test_registra_cobranca_por_outro_meio_sem_telefone_ou_whatsapp(self):
        cliente_sem_telefone = self.banco.salvar_cliente(
            "SEM-TELEFONE", "CLIENTE SEM TELEFONE"
        )
        self.banco.adicionar_cliente_listagem(self.listagem, cliente_sem_telefone)
        vinculo_sem_telefone = next(item["vinculo_id"] for item in self.banco.clientes_da_listagem(self.listagem)
                                    if item["cliente_id"] == cliente_sem_telefone)
        self.banco.salvar_promessa(vinculo_sem_telefone, "2026-08-20")
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        self.pagina.setProperty("filtroCliente", "cliente sem telefone")
        self._processar_eventos()
        vinculo_alvo = self.pagina.property("vinculoSelecionado")
        self.assertEqual(vinculo_alvo, vinculo_sem_telefone)
        self.assertEqual(self.pagina.property("clienteSelecionadoNome"), "CLIENTE SEM TELEFONE")
        celula = self._item_visual("acompanhamentoClienteListagem", self.tabela.property("currentItem"))
        self.assertEqual(celula.property("text"), "20/08/2026")

        botao = self.janela.findChild(QObject, "registrarCobrancaManualButton")
        dialogo_manual = self.janela.findChild(QObject, "confirmarCobrancaManualListagem")
        dialogo_whatsapp = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        self.assertIsNotNone(botao)
        self.assertIsNotNone(dialogo_manual)
        self.assertTrue(botao.property("enabled"))

        botao.click()
        self._processar_eventos()
        self.assertTrue(dialogo_manual.property("visible"))
        self.assertFalse(dialogo_whatsapp.property("visible"))
        self.assertEqual(self.urls_abertas, [])

        QMetaObject.invokeMethod(dialogo_manual, "accept")
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        registro = next(
            item for item in self.backend.clientesListagem
            if item["vinculoId"] == vinculo_alvo
        )
        self.assertEqual(registro["totalCobrancas"], 1)
        celula = self._item_visual("acompanhamentoClienteListagem", self.tabela.property("currentItem"))
        self.assertEqual(celula.property("text"), "Em aguardo")
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo_alvo)
        self.assertFalse(dialogo_manual.property("visible"))

    def test_configura_mensagem_whatsapp_e_reutiliza_na_cobranca(self):
        botao = self.janela.findChild(QObject, "configurarMensagemWhatsAppButton")
        botao_cobranca = self.janela.findChild(QObject, "abrirWhatsAppListagemButton")
        pagina_mensagens = self.janela.findChild(QObject, "mensagensPage")
        salvar = self.janela.findChild(QObject, "salvarModeloMensagemButton")
        campo_padrao = self.janela.findChild(QObject, "mensagemWhatsAppPadraoField")
        dialogo_cobranca = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        campo_cobranca = self.janela.findChild(QObject, "mensagemWhatsAppListagem")
        self.assertIsNotNone(botao)
        self.assertIsNotNone(botao_cobranca)
        self.assertIsNotNone(pagina_mensagens)
        self.assertIsNotNone(campo_padrao)

        botao.click()
        self._processar_eventos()
        self.assertEqual(self.backend.paginaAtual, 7)
        self.assertTrue(pagina_mensagens.property("visible"))
        campo_padrao.setProperty("text", "Bom dia, {nome}. Mensagem configurada.")
        salvar.click()
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        self.assertEqual(
            self.backend.mensagemWhatsAppPadrao,
            "Bom dia, {nome}. Mensagem configurada.",
            self.mensagens_backend,
        )
        self.assertEqual(
            self.config.value("whatsapp/mensagem_padrao"),
            "Bom dia, {nome}. Mensagem configurada.",
        )

        self.backend.selecionarPaginaPorChave("listagens")
        self._processar_eventos()
        botao_cobranca.click()
        self._processar_eventos()
        self.assertTrue(dialogo_cobranca.property("visible"))
        self.assertEqual(
            campo_cobranca.property("text"),
            "Bom dia, Cliente. Mensagem configurada.",
        )

    def test_modelo_multiplas_automatico_mantem_flag_sem_texto_e_historico(self):
        lista = self.banco.criar_listagem("Anterior em aberto", "2026-06-01")
        self.banco.adicionar_cliente_listagem(lista, self.cliente_aberto)
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.assertEqual(self.backend.clientesListagem[0]["flagCor"], "amarela")
        linha = self.tabela.property("currentItem")
        pendentes = [linha]
        indicador = None
        while pendentes:
            item = pendentes.pop()
            self.assertNotEqual(item.objectName(), "pendenciasAnterioresClienteListagem")
            if item.objectName() == "statusIndicatorIcon_flag":
                indicador = item
            pendentes.extend(item.childItems())
        self.assertIsNotNone(indicador)
        self.assertTrue(indicador.isVisible())
        self.janela.findChild(QObject, "abrirWhatsAppListagemButton").click()
        QTest.qWait(220)
        self._processar_eventos()
        seletor = self.janela.findChild(QObject, "modeloWhatsAppEnvioCombo")
        indice = next(i for i, m in enumerate(self.backend.modelosWhatsApp) if m["id"] == "multiplas")
        self.assertEqual(seletor.property("currentIndex"), indice)
        campo = self.janela.findChild(QObject, "mensagemWhatsAppListagem")
        self.assertIn("Anterior em aberto", campo.property("text"))
        self.assertIn("Seleção QML", campo.property("text"))
        self.assertIn("junho/2026 e julho/2026", campo.property("text"))
        self.assertEqual(self.urls_abertas, [])
        texto = campo.property("text") + "\nTexto conferido."
        campo.setProperty("text", texto)
        QMetaObject.invokeMethod(self.janela.findChild(QObject, "confirmarCobrancaListagem"), "accept")
        self._processar_eventos()
        self.assertEqual(len(self.urls_abertas), 1)
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        QMetaObject.invokeMethod(self.janela.findChild(QObject, "confirmarEnvioWhatsAppListagem"), "accept")
        self._processar_eventos()
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, "clientCenter")
        central.setProperty("aba", 1)
        central.setProperty("cobrancaSelecionada", self.backend.centralCobrancas[0]["id"])
        self._processar_eventos()
        self.janela.findChild(QObject, "detalhesCobrancaButton").click()
        self._processar_eventos()
        self.assertTrue(self.janela.findChild(QObject, "detalhesWhatsAppHistoricoDialog").property("visible"))
        self.assertEqual(self.janela.findChild(QObject, "textoWhatsAppHistoricoField").property("text"), texto)
        self.assertEqual(self.qml_warnings, [])

    def test_selecionar_modelo_aplica_sem_botao_e_reabre_com_ultima_escolha(self):
        botao = self.janela.findChild(QObject, "abrirWhatsAppListagemButton")
        dialogo = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        seletor = self.janela.findChild(QObject, "modeloWhatsAppEnvioCombo")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppListagem")
        self.assertTrue(self.backend.salvarModeloWhatsApp("padrao", "Mensagem padrão", "Olá, {nome_completo}. Lista: {listagem}.", False))
        botao.click()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertIsNone(self.janela.findChild(QObject, "aplicarModeloWhatsAppButton"))
        indice = next(i for i, m in enumerate(self.backend.modelosWhatsApp) if m["id"] == "padrao")
        seletor.setProperty("currentIndex", indice)
        seletor.activated.emit(indice)
        self._processar_eventos()
        esperado = "Olá, CLIENTE ABERTO. Lista: Seleção QML."
        self.assertEqual(campo.property("text"), esperado)
        self.assertEqual(self.pagina.property("modeloWhatsAppPreparado"), "padrao")
        self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), "padrao")
        campo.setProperty("text", "Rascunho desta cobrança")
        QMetaObject.invokeMethod(dialogo, "reject")
        QTest.qWait(220)
        botao.click()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(seletor.property("currentIndex"), indice)
        self.assertEqual(campo.property("text"), esperado)
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        QMetaObject.invokeMethod(dialogo, "accept")
        self._processar_eventos()
        QMetaObject.invokeMethod(self.janela.findChild(QObject, "confirmarEnvioWhatsAppListagem"), "accept")
        self._processar_eventos()
        historico = self.banco.historico_cobrancas(self.cliente_aberto)
        self.assertEqual(historico[0]["mensagem"], esperado)
        self.assertEqual(historico[0]["modelo_nome"], "Mensagem padrão")
        self.assertEqual(self.qml_warnings, [])

    def test_previa_restaura_modelo_salvo_e_mantem_selecao_se_troca_falhar(self):
        self.config.setValue("whatsapp/ultimo_modelo_envio", "padrao")
        self.config.sync()
        botao = self.janela.findChild(QObject, "abrirWhatsAppListagemButton")
        seletor = self.janela.findChild(QObject, "modeloWhatsAppEnvioCombo")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppListagem")
        botao.click()
        QTest.qWait(220)
        self._processar_eventos()
        original = seletor.property("currentIndex")
        self.assertEqual(self.backend.modelosWhatsApp[original]["id"], "padrao")
        texto = campo.property("text") + "\nAjuste manual preservado."
        campo.setProperty("text", texto)
        indice = next(i for i, m in enumerate(self.backend.modelosWhatsApp) if m["id"] == "multiplas")
        with patch.object(self.config, "status", return_value=QSettings.Status.AccessError):
            seletor.setProperty("currentIndex", indice)
            seletor.activated.emit(indice)
            self._processar_eventos()
        self.assertEqual(seletor.property("currentIndex"), original)
        self.assertEqual(self.pagina.property("modeloWhatsAppPreparado"), "padrao")
        self.assertEqual(campo.property("text"), texto)
        self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), "padrao")
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.qml_warnings, [])

    def test_cancelar_previa_ou_confirmacao_whatsapp_nao_registra_envio(self):
        botao = self.janela.findChild(QObject, "abrirWhatsAppListagemButton")
        previa = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        botao.click()
        self._processar_eventos()
        QMetaObject.invokeMethod(previa, "reject")
        self._processar_eventos()
        self.assertEqual(self.urls_abertas, [])
        botao.click()
        self._processar_eventos()
        QMetaObject.invokeMethod(previa, "accept")
        self._processar_eventos()
        QMetaObject.invokeMethod(self.janela.findChild(QObject, "confirmarEnvioWhatsAppListagem"), "reject")
        self._processar_eventos()
        self.assertEqual(len(self.urls_abertas), 1)
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(self.vinculo_aberto))

    def test_editor_modelo_mantem_rascunho_invalido_e_cria_novo_modelo(self):
        self.janela.findChild(QObject, "configurarMensagemWhatsAppButton").click()
        self._processar_eventos()
        self.janela.findChild(QObject, "novoModeloWhatsAppButton").click()
        nome = self.janela.findChild(QObject, "nomeModeloWhatsAppField")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppPadraoField")
        pagina = self.janela.findChild(QObject, "mensagensPage")
        salvar = self.janela.findChild(QObject, "salvarModeloMensagemButton")
        previa = self.janela.findChild(QObject, "previaModeloMensagemField")
        nome.setProperty("text", "Lembrete pessoal")
        campo.setProperty("text", "Olá, {campo_inexistente}.")
        self._processar_eventos()
        self.assertFalse(salvar.property("enabled"))
        self.assertIn("Campo inválido", previa.property("text"))
        QTest.qWait(220)
        self._processar_eventos()
        self.assertTrue(pagina.property("visible"))
        self.assertEqual(campo.property("text"), "Olá, {campo_inexistente}.")
        self.assertEqual(nome.property("text"), "Lembrete pessoal")
        campo.setProperty("text", "Olá, {nome}. Listagem {listagem}.")
        self._processar_eventos()
        self.assertTrue(salvar.property("enabled"))
        salvar.click()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertFalse(pagina.property("modeloAlterado"))
        recarregado = InterfaceBackend(self.banco, config=self.config)
        self.assertTrue(any(m["nome"] == "Lembrete pessoal" for m in recarregado.modelosWhatsApp))

    def test_excluir_modelo_confirma_preserva_rascunho_ao_cancelar_e_atualiza_tela(self):
        self.backend.selecionarPaginaPorChave("mensagens")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, "mensagensPage")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppPadraoField")
        botao = self.janela.findChild(QObject, "excluirModeloMensagemButton")
        dialogo = self.janela.findChild(QObject, "excluirModeloMensagemDialog")
        modelo_id = pagina.property("modeloId")
        modelos = [dict(m) for m in self.backend.modelosWhatsApp]
        campo.setProperty("text", "Rascunho {nome}")
        pagina.atualizarRegra("spc", "multiplas")
        pagina.atualizarRegra("carta_enviada", modelo_id)
        self.janela.setWidth(640)
        self.janela.setHeight(480)
        QTest.qWait(100)
        posicao = botao.mapToScene(QPointF(0, 0))
        self.assertGreaterEqual(posicao.x(), 0)
        self.assertLessEqual(posicao.x() + botao.width(), self.janela.width())
        self.assertLessEqual(posicao.y() + botao.height(), self.janela.height())
        botao.click()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(pagina.property("dialogoAberto"))
        self.assertTrue(dialogo.property("descartaRascunho"))
        self.assertEqual(dialogo.property("alvoId"), modelo_id)
        QTest.keyClick(self.janela, Qt.Key_S, Qt.ControlModifier)
        self.assertEqual(self.backend.modelosWhatsApp, modelos)
        QMetaObject.invokeMethod(dialogo, "reject")
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(campo.property("text"), "Rascunho {nome}")
        self.assertEqual(pagina.property("modeloId"), modelo_id)
        self.assertEqual(self.backend.modelosWhatsApp, modelos)
        botao.click()
        self._processar_eventos()
        self.janela.findChild(QObject, "confirmarExcluirModeloMensagemButton").click()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertNotIn(modelo_id, {m["id"] for m in self.backend.modelosWhatsApp})
        self.assertFalse(dialogo.property("visible"))
        self.assertFalse(pagina.property("modeloAlterado"))
        self.assertEqual(pagina.property("modeloId"), self.backend.modeloWhatsAppPadrao)
        regras = pagina.property("regrasRascunho").toVariant()
        self.assertEqual(regras["spc"], "multiplas")
        self.assertEqual(regras["carta_enviada"], self.backend.regrasWhatsApp["carta_enviada"])
        seletor = self.janela.findChild(QObject, "modeloWhatsAppEditarCombo")
        indice = seletor.property("currentIndex")
        self.assertEqual(self.backend.modelosWhatsApp[indice]["id"], pagina.property("modeloId"))
        self.backend.selecionarPaginaPorChave("listagens")
        self.janela.findChild(QObject, "abrirWhatsAppListagemButton").click()
        self._processar_eventos()
        self.assertEqual(self.pagina.property("modeloWhatsAppPreparado"), self.backend.modeloWhatsAppPadrao)
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.assertEqual(self.qml_warnings, [])

    def test_excluir_modelo_falha_mantem_editor_e_desabilita_para_novo_ou_ultimo(self):
        self.backend.selecionarPaginaPorChave("mensagens")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, "mensagensPage")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppPadraoField")
        botao = self.janela.findChild(QObject, "excluirModeloMensagemButton")
        modelo_id = pagina.property("modeloId")
        campo.setProperty("text", "Rascunho com {campo_invalido}")
        botao.click()
        self._processar_eventos()
        with patch.object(self.config, "status", return_value=QSettings.Status.AccessError):
            self.janela.findChild(QObject, "confirmarExcluirModeloMensagemButton").click()
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(pagina.property("modeloId"), modelo_id)
        self.assertEqual(campo.property("text"), "Rascunho com {campo_invalido}")
        self.assertTrue(botao.property("enabled"))
        self.assertTrue(any(m["id"] == modelo_id for m in self.backend.modelosWhatsApp))
        pagina.carregarModelo("")
        self._processar_eventos()
        self.assertFalse(botao.property("enabled"))
        for modelo in list(self.backend.modelosWhatsApp):
            if modelo["id"] != modelo_id:
                self.assertTrue(self.backend.excluirModeloWhatsApp(modelo["id"]))
        pagina.carregarModelo(modelo_id)
        self._processar_eventos()
        self.assertFalse(botao.property("enabled"))
        self.assertEqual(self.qml_warnings, [])

    def test_aba_mensagens_salva_regras_e_aplica_modelo_no_envio(self):
        QTest.keyClick(self.janela, Qt.Key_8, Qt.AltModifier)
        self._processar_eventos()
        self.assertEqual(self.backend.paginaAtual, 7)
        pagina = self.janela.findChild(QObject, "mensagensPage")
        pagina.setProperty("aba", 1)
        self._processar_eventos()
        seletor = self._item_visual("regraMensagem_cobranca")
        indice = next(i for i, m in enumerate(self.backend.modelosWhatsApp) if m["id"] == "padrao")
        seletor.setProperty("currentIndex", indice)
        seletor.activated.emit(indice)
        self._processar_eventos()
        self.assertTrue(pagina.property("regrasAlteradas"))
        self.janela.findChild(QObject, "salvarRegrasMensagensButton").click()
        self._processar_eventos()
        self.assertFalse(pagina.property("regrasAlteradas"))
        recarregado = InterfaceBackend(self.banco, config=QSettings(self.config.fileName(), QSettings.IniFormat))
        self.assertEqual(recarregado.regrasWhatsApp["cobranca"], "padrao")
        self.assertEqual(recarregado.prepararWhatsAppListagem(self.vinculo_aberto)["modeloId"], "padrao")
        for _ in range(2):
            self.backend.alternarTema()
            self._processar_eventos()
            conteudo = seletor.property("contentItem")
            self.assertEqual(conteudo.property("color"), QColor(self.backend.cores["text"]))
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        QTest.qWait(100)
        salvar = self.janela.findChild(QObject, "salvarRegrasMensagensButton")
        posicao = salvar.mapToScene(QPointF(0, 0))
        self.assertGreaterEqual(posicao.y(), 0)
        self.assertLessEqual(posicao.y() + salvar.height(), self.janela.height())
        self.assertEqual(self.qml_warnings, [])

    def test_aba_mensagens_preserva_rascunho_e_confirma_descarte(self):
        self.backend.selecionarPaginaPorChave("mensagens")
        pagina = self.janela.findChild(QObject, "mensagensPage")
        campo = self.janela.findChild(QObject, "mensagemWhatsAppPadraoField")
        campo.setProperty("text", "Rascunho {nome}")
        self.backend.selecionarPaginaPorChave("listagens")
        self.backend.selecionarPaginaPorChave("mensagens")
        self.assertEqual(campo.property("text"), "Rascunho {nome}")
        self.janela.findChild(QObject, "novoModeloWhatsAppButton").click()
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "descartarModeloMensagemDialog")
        self.assertTrue(dialogo.property("visible"))
        QMetaObject.invokeMethod(dialogo, "reject")
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(campo.property("text"), "Rascunho {nome}")
        self.janela.findChild(QObject, "novoModeloWhatsAppButton").click()
        self._processar_eventos()
        QMetaObject.invokeMethod(dialogo, "discarded")
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(pagina.property("modeloId"), "")
        self.assertFalse(dialogo.property("visible"))
        campo.setProperty("text", "Olá ")
        campo.setProperty("cursorPosition", 4)
        combo = self.janela.findChild(QObject, "campoMensagemCombo")
        combo.setProperty("currentIndex", self.backend.camposWhatsApp.index("nome"))
        self.janela.findChild(QObject, "inserirCampoMensagemButton").click()
        self._processar_eventos()
        self.assertEqual(campo.property("text"), "Olá {nome}")
        self.assertEqual(self.qml_warnings, [])

    def test_whatsapp_permite_escolher_entre_telefones_cadastrados(self):
        cadastro = self.banco.cliente(self.cliente_aberto)
        self.banco.atualizar_cliente(
            self.cliente_aberto, cadastro["codigo_erp"], cadastro["nome"],
            cadastro["cpf"], cadastro["telefone"], cadastro["cidade"],
            "11988887777", "1133334444",
        )
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        botao = self.janela.findChild(QObject, "abrirWhatsAppListagemButton")
        dialogo = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        seletor = self.janela.findChild(QObject, "telefoneWhatsAppListagemCombo")
        self.assertIsNotNone(botao)
        self.assertIsNotNone(dialogo)
        self.assertIsNotNone(seletor)

        botao.click()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertEqual(seletor.property("count"), 3)
        seletor.setProperty("currentIndex", 1)
        self._processar_eventos()
        self.assertEqual(seletor.property("currentText"), "11988887777")

        QMetaObject.invokeMethod(dialogo, "accept")
        self._processar_eventos()
        self.assertEqual(len(self.urls_abertas), 1, self.mensagens_backend)
        endereco = bytes(self.urls_abertas[0].toEncoded()).decode("ascii")
        self.assertIn("https://web.whatsapp.com/send?phone=5511988887777&text=", endereco)

    def test_salvar_atualizacao_preserva_cliente_e_posicao_vertical(self):
        for indice in range(40):
            cliente = self.banco.salvar_cliente(
                f"UPDATE-{indice:02d}", f"CLIENTE ATUALIZACAO {indice:02d}"
            )
            self.banco.adicionar_cliente_listagem(self.listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        indice_alvo = 28
        self.tabela.setProperty("currentIndex", indice_alvo)
        self.tabela.setProperty("contentY", 720.0)
        self.tabela.forceActiveFocus()
        self._processar_eventos()
        vinculo_alvo = self.pagina.property("vinculoSelecionado")
        posicao_antes = float(self.tabela.property("contentY"))
        self.assertGreater(posicao_antes, 100)

        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "acompanhamentoListagem")
        campo_data = self.janela.findChild(QObject, "dataAcompanhamentoListagemField")
        observacao = self.janela.findChild(QObject, "observacaoAcompanhamentoListagemField")
        salvar = self.janela.findChild(QObject, "salvarAcompanhamentoListagemButton")
        self.assertTrue(dialogo.property("visible"))

        campo_data.setProperty("text", "20/08/2026")
        observacao.setProperty("text", "Posição preservada")
        salvar.click()
        self._processar_eventos()

        self.assertFalse(dialogo.property("opened"))
        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo_alvo)
        self.assertEqual(self.tabela.property("currentIndex"), indice_alvo)
        self.assertAlmostEqual(float(self.tabela.property("contentY")), posicao_antes, delta=1.0)
        self.assertTrue(self.tabela.property("activeFocus"))

    def test_sem_numero_mantem_cliente_em_aberto_e_aba_sem_contato_apenas_filtra(self):
        self.pagina.selecionarAbaClientes(0)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("abaClientes"), 0)
        self.assertEqual(self.pagina.property("totalSemContato"), 0)

        self.assertGreater(self.pagina.property("vinculoSelecionado"), 0)
        vinculo = self.pagina.property("vinculoSelecionado")

        QTest.keyClick(self.janela, Qt.Key_T, Qt.ControlModifier)
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "confirmarTelefoneInvalidoListagem")
        self.assertIsNotNone(dialogo)
        self.assertTrue(dialogo.property("visible"))

        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()

        registro = next(
            item for item in self.backend.clientesListagem
            if item["vinculoId"] == vinculo
        )
        self.assertTrue(registro["telefoneInvalido"])
        self.assertEqual(registro["status"], "Em aberto")
        self.assertEqual(registro["ultimoResultado"], "")
        self.assertEqual(registro["totalCobrancas"], 1)
        self.assertEqual(self.pagina.property("totalSemContato"), 1)
        self.assertEqual(self.pagina.property("totalAbertos"), 1)
        self.assertEqual(self.pagina.property("abaClientes"), 0)
        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo)
        self.assertTrue(self.pagina.property("clienteSelecionadoTelefoneInvalido"))
        QTest.qWait(220)
        self._processar_eventos()

        self.pagina.selecionarAbaClientes(2)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("abaClientes"), 2)
        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo)
        self.assertTrue(self.pagina.property("clienteSelecionadoTelefoneInvalido"))
        self.tabela.forceActiveFocus()
        self._processar_eventos()
        atalho = self.janela.findChild(QObject, "telefoneInvalidoListagemShortcut")
        self.assertIsNotNone(atalho)
        self.assertTrue(atalho.property("enabled"))
        botao = self.janela.findChild(QObject, "telefoneInvalidoListagemButton")
        self.assertIsNotNone(botao)
        self.assertTrue(botao.property("enabled"))

        botao.click()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        dialogo.accept()
        self._processar_eventos()
        QTest.qWait(220)
        self._processar_eventos()

        registro = next(
            item for item in self.backend.clientesListagem
            if item["vinculoId"] == vinculo
        )
        self.assertFalse(registro["telefoneInvalido"])
        self.assertEqual(registro["totalCobrancas"], 1)
        self.assertEqual(self.pagina.property("totalSemContato"), 0)
        self.assertEqual(self.pagina.property("totalAbertos"), 1)

    def test_aba_pagamento_parcial_filtra_historico_da_listagem(self):
        self.assertTrue(self.banco.registrar_pagamento_detectado(
            self.vinculo_aberto, "2026-07-20"))
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == self.vinculo_aberto)
        self.assertTrue(self.banco.classificar_pagamento_central(
            pagamento["pagamento_id"], "parcial"))
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        registro = next(item for item in self.backend.clientesListagem
                        if item["vinculoId"] == self.vinculo_aberto)
        self.assertTrue(registro["pagamentoParcial"])
        self.assertEqual(self.pagina.property("totalPagamentosParciais"), 1)

        self.pagina.selecionarAbaClientes(3)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("abaClientes"), 3)
        self.assertEqual(self.tabela.property("count"), 1)
        self.assertEqual(self.pagina.property("vinculoSelecionado"), self.vinculo_aberto)

    def test_flag_somente_fixo_tem_tooltip_filtro_e_aparece_no_cadastro(self):
        self.banco.atualizar_cliente(self.cliente_aberto, "SEL-ABERTO", "CLIENTE ABERTO", "", "33334444", "")
        misto = self.banco.salvar_cliente("MISTO", "CLIENTE MISTO", telefone="33335555", telefone_3="999998888")
        self.banco.adicionar_cliente_listagem(self.listagem, misto)
        self.backend.atualizarTudo()
        self.backend.abrirListagem(self.listagem)
        self.janela.show()
        QTest.qWait(100)
        self._processar_eventos()
        self.tabela.forceLayout()
        icone = self._item_visual("statusIndicatorIcon_somente_fixo", self.tabela.property("contentItem"))
        self.assertIsNotNone(icone)
        self.assertTrue(icone.isVisible())
        dados = icone.property("modelData")
        if hasattr(dados, "toVariant"):
            dados = dados.toVariant()
        self.assertEqual(dados["dica"], "Somente telefone fixo cadastrado")
        self.assertEqual(dados["cor"], "#a879d6")
        centro = icone.mapToScene(QPointF(10, 12))
        QTest.mouseMove(self.janela, QPoint(0, 0))
        self._processar_eventos()
        QTest.mouseMove(self.janela, QPoint(round(centro.x()), round(centro.y())))
        QTest.qWait(260)
        self._processar_eventos()
        self.assertTrue(icone.property("tooltipAtivo"))
        filtro = self.janela.findChild(QObject, "filtroFlagsListagemCombo")
        filtro.setProperty("currentIndex", 5)
        filtro.activated.emit(5)
        self._processar_eventos()
        self.assertEqual(self.pagina.property("filtroFlag"), "somente_fixo")
        self.assertEqual(self.tabela.property("count"), 1)
        self.assertEqual(self.pagina.property("vinculoSelecionado"), self.vinculo_aberto)
        filtro.setProperty("currentIndex", 6)
        filtro.activated.emit(6)
        self._processar_eventos()
        self.assertEqual(self.tabela.property("count"), 1)
        self.assertNotEqual(self.pagina.property("vinculoSelecionado"), self.vinculo_aberto)
        self.backend.buscarClientes("SEL-ABERTO")
        self.backend.selecionarPaginaPorChave("clientes")
        QTest.qWait(100)
        self._processar_eventos()
        cadastro = self._item_visual("indicadorTelefoneCadastro")
        self.assertIsNotNone(cadastro)
        self.assertTrue(cadastro.isVisible())
        self.assertIsNotNone(self._item_visual("statusIndicatorIcon_somente_fixo", cadastro))
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self.assertTrue(self.backend.salvarCadastroCentral("SEL-ABERTO", "CLIENTE ABERTO", "", "33334444", "", "999998888"))
        self._processar_eventos()
        cadastro = self._item_visual("indicadorTelefoneCadastro")
        self.assertFalse(cadastro.isVisible())
        self.assertEqual(self.banco.historico_cobrancas(self.cliente_aberto), [])
        self.assertEqual(self.urls_abertas, [])
        self.assertEqual(self.qml_warnings, [])

    def test_icone_de_cobranca_em_outra_listagem_expira_apos_sete_dias(self):
        lista_origem = self.banco.criar_listagem("Cobranças anteriores", "2026-06-15")
        self.banco.adicionar_cliente_listagem(lista_origem, self.cliente_aberto)
        vinculo_origem = self.banco.clientes_da_listagem(lista_origem)[0]["vinculo_id"]
        enviada_em = datetime.now().replace(microsecond=0) - timedelta(days=6)
        with patch("database.datetime", wraps=datetime) as relogio:
            relogio.now.return_value = enviada_em
            self.banco.marcar_cobranca_enviada(vinculo_origem)
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.tabela.forceLayout()
        self._processar_eventos()

        nome_icone = "statusIndicatorIcon_cobranca_outra_listagem"
        icone = self._item_visual(nome_icone)
        self.assertIsNotNone(icone)
        dica = icone.property("modelData")["dica"]
        self.assertIn("Cobranças anteriores", dica)
        self.assertIn(enviada_em.strftime("%d/%m/%Y %H:%M"), dica)

        expira_em = int((enviada_em + timedelta(days=7)).timestamp() * 1000)
        self.pagina.setProperty("relogioAcompanhamento", expira_em - 1)
        self._processar_eventos()
        self.assertIsNotNone(self._item_visual(nome_icone))
        self.pagina.setProperty("relogioAcompanhamento", expira_em)
        self._processar_eventos()
        self.assertIsNone(self._item_visual(nome_icone))
        self.assertEqual(self.qml_warnings, [])

    def test_tooltip_do_indicador_funciona_sobre_a_linha_da_listagem(self):
        self.janela.show()
        QTest.qWait(80)
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()
        self.backend.selecionarPaginaPorChave("listagens")
        self._processar_eventos()
        self.assertTrue(self.banco.registrar_pagamento_detectado(
            self.vinculo_aberto, "2026-07-20"))
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == self.vinculo_aberto)
        self.assertTrue(self.banco.classificar_pagamento_central(
            pagamento["pagamento_id"], "parcial"))
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()
        self.tabela.forceLayout()
        self._processar_eventos()

        pendentes = [self.tabela.property("contentItem")]
        indicadores = None
        while pendentes and indicadores is None:
            item = pendentes.pop()
            if item is None:
                continue
            if item.objectName() == "statusIndicatorsListagem":
                indicadores = item
                break
            pendentes.extend(item.childItems())
        self.assertIsNotNone(indicadores)
        icone = next((item for item in indicadores.childItems()
                      if item.objectName() == "statusIndicatorIcon_pagamento_parcial"), None)
        self.assertIsNotNone(icone)
        centro = icone.mapToScene(QPointF(
            float(icone.property("width")) / 2,
            float(icone.property("height")) / 2,
        ))
        # Garante entrada real no ícone, mesmo se o teste anterior deixou o
        # cursor na mesma posição de tela em outra instância da janela.
        QTest.mouseMove(self.janela, QPoint(0, 0))
        self._processar_eventos()
        QTest.mouseMove(self.janela, QPoint(round(centro.x()), round(centro.y())))
        QTest.qWait(260)
        self._processar_eventos()
        self.assertTrue(icone.property("tooltipAtivo"))

    def test_atualizacao_global_preserva_cliente_e_posicao_vertical(self):
        for indice in range(40):
            cliente = self.banco.salvar_cliente(
                f"REFRESH-{indice:02d}", f"CLIENTE REFRESH {indice:02d}"
            )
            self.banco.adicionar_cliente_listagem(self.listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(self.listagem)
        self._processar_eventos()

        indice_alvo = 28
        self.tabela.setProperty("currentIndex", indice_alvo)
        self.tabela.setProperty("contentY", 720.0)
        self.tabela.forceActiveFocus()
        self._processar_eventos()
        vinculo_alvo = self.pagina.property("vinculoSelecionado")
        posicao_antes = float(self.tabela.property("contentY"))

        QTest.keyClick(self.janela, Qt.Key_R, Qt.ControlModifier)
        self._processar_eventos()

        self.assertEqual(self.pagina.property("vinculoSelecionado"), vinculo_alvo)
        self.assertEqual(self.tabela.property("currentIndex"), indice_alvo)
        self.assertAlmostEqual(float(self.tabela.property("contentY")), posicao_antes, delta=1.0)
        self.assertTrue(self.tabela.property("activeFocus"))

    def test_menu_alterna_no_rodape_e_navegacao_funciona_em_resolucao_reduzida(self):
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        self.janela.setProperty("menuRecolhido", True)
        QTest.qWait(220)
        self._processar_eventos()

        sidebar = self.janela.findChild(QObject, "navigationSidebar")
        alternar = self.janela.findChild(QObject, "toggleNavigationButton")
        navegacao = self.janela.findChild(QObject, "navigationList")
        self.assertIsNotNone(sidebar)
        self.assertIsNotNone(alternar)
        self.assertIsNotNone(navegacao)
        self.assertTrue(self.janela.property("menuCompacto"))

        ponto = alternar.mapToScene(QPointF(20, alternar.height() / 2)).toPoint()
        for recolhido in (True, False, True):
            self.assertEqual(self.janela.property("menuCompacto"), recolhido)
            self.assertTrue(alternar.isVisible())
            self.assertTrue(alternar.isEnabled())
            self.assertEqual(alternar.property("text"), "›" if recolhido else "‹")
            base = alternar.mapToItem(sidebar, QPointF(0, alternar.height())).y()
            self.assertAlmostEqual(base, sidebar.height() - 10, delta=1)
            QTest.mouseClick(self.janela, Qt.LeftButton, Qt.NoModifier, ponto)
            QTest.qWait(220)
            self._processar_eventos()

        self.assertFalse(self.janela.property("menuCompacto"))
        self.assertGreater(float(sidebar.property("width")), 180)
        self.assertLessEqual(float(sidebar.property("width")), 244)
        altura_navegacao = float(navegacao.property("height"))
        altura_item = float(navegacao.property("alturaItemOrganica"))
        espacamento = float(navegacao.property("espacamentoOrganico"))
        altura_ocupada = altura_item * len(self.backend.paginas) + espacamento * (
            len(self.backend.paginas) - 1
        )
        self.assertGreaterEqual(altura_item, 36)
        self.assertLessEqual(altura_item, 52)
        self.assertGreaterEqual(espacamento, 3)
        self.assertLessEqual(espacamento, 10)
        self.assertAlmostEqual(altura_ocupada, altura_navegacao, delta=2.0)

        self.janela.setWidth(1200)
        self.janela.setHeight(760)
        QTest.qWait(80)
        self._processar_eventos()
        self.assertGreater(float(navegacao.property("alturaItemOrganica")), altura_item)
        self.assertGreaterEqual(float(navegacao.property("espacamentoOrganico")), espacamento)

        navegacao.setProperty("currentIndex", 2)
        navegacao.forceActiveFocus()
        self._processar_eventos()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertEqual(self.backend.paginaAtual, 2)
        self.assertEqual(self.qml_warnings, [])

    def test_seletor_aplica_os_tres_temas_sem_trocar_de_aba(self):
        self.backend.selecionarPaginaPorChave("cartas")
        titulo = self.janela.findChild(QObject, "tituloPagina")
        sidebar = self.janela.findChild(QObject, "navigationSidebar")
        self.janela.findChild(QObject, "abrirAparencia").click()
        QTest.qWait(180)
        seletor = self.janela.findChild(QObject, "seletorTemaVisual")
        modo = self.janela.findChild(QObject, "alternarModoPadrao")
        self.assertTrue(modo.property("visible"))
        modo.click()
        self.assertFalse(self.backend.temaEscuro)
        seletor.forceActiveFocus()
        for indice, (tema, fonte, fundo, navega) in enumerate([
            ("distrito_neon", "Consolas", "#10121b", "#15151b"),
            ("codice_real", "Georgia", "#f3ead8", "#392725"),
        ], start=1):
            QTest.keyClick(self.janela, Qt.Key_Down)
            self._processar_eventos()
            self.assertEqual(seletor.property("currentIndex"), indice)
            self.assertEqual(self.backend.temaVisual, tema)
            self.assertEqual(titulo.property("font").family(), fonte)
            self.assertEqual(self.janela.property("color"), QColor(fundo))
            self.assertEqual(sidebar.property("color"), QColor(navega))
            self.assertFalse(modo.property("visible"))
            self.assertEqual(self.backend.chavePaginaAtual, "cartas")
        QTest.keyClick(self.janela, Qt.Key_Up)
        QTest.keyClick(self.janela, Qt.Key_Up)
        self._processar_eventos()
        self.assertEqual(self.backend.temaVisual, "padrao")
        self.assertFalse(self.backend.temaEscuro)
        self.assertTrue(modo.property("visible"))
        self.assertEqual(self.qml_warnings, [])

    def test_ordem_das_abas_persiste_e_os_atalhos_seguem_a_barra_lateral(self):
        self.janela.setWidth(640)
        self.janela.setHeight(480)
        self.janela.setProperty("menuRecolhido", True)
        navegacao = self.janela.findChild(QObject, "navigationList")
        dialogo = self.janela.findChild(QObject, "ordemAbasDialog")
        lista = dialogo.findChild(QObject, "listaOrdemAbas")
        subir = dialogo.findChild(QObject, "subirAba")
        descer = dialogo.findChild(QObject, "descerAba")
        salvar = dialogo.findChild(QObject, "salvarOrdemAbas")
        padrao = [pagina["key"] for pagina in self.backend.paginas]

        def abrir_editor():
            self.janela.findChild(QObject, "abrirAparencia").click()
            self._processar_eventos()
            self.janela.findChild(QObject, "abrirOrdemAbas").click()
            QTest.qWait(220)
            self.assertTrue(dialogo.property("visible"))

        abrir_editor()
        self.assertEqual(lista.property("currentIndex"), 0)
        self.assertFalse(subir.property("enabled"))
        descer.click()
        self._processar_eventos()
        self.assertEqual(lista.property("currentIndex"), 1)
        self.assertEqual([pagina["key"] for pagina in self.backend.paginas], padrao)
        salvar.click()
        QTest.qWait(220)
        ordem = ["pagamentos", "listagens", *padrao[2:]]
        self.assertEqual([pagina["key"] for pagina in self.backend.paginas], ordem)
        self.assertEqual(self.backend.chavePaginaAtual, "listagens")
        self.assertEqual(navegacao.property("currentIndex"), 1)
        self.assertTrue(self.pagina.property("visible"))

        config_reaberta = QSettings(self.config.fileName(), QSettings.IniFormat)
        reaberto = InterfaceBackend(self.banco, config=config_reaberta)
        self.assertEqual([pagina["key"] for pagina in reaberto.paginas], ordem)

        QTest.keyClick(self.janela, Qt.Key_1, Qt.AltModifier)
        self._processar_eventos()
        self.assertEqual(self.backend.chavePaginaAtual, "pagamentos")
        navegacao.forceActiveFocus()
        QTest.keyClick(self.janela, Qt.Key_Down, Qt.ControlModifier)
        self._processar_eventos()
        self.assertEqual(self.backend.chavePaginaAtual, "listagens")

        abrir_editor()
        subir.click()
        QTest.keyClick(self.janela, Qt.Key_Escape)
        QTest.qWait(220)
        self.assertFalse(dialogo.property("visible"))
        self.assertEqual([pagina["key"] for pagina in self.backend.paginas], ordem)

        abrir_editor()
        dialogo.findChild(QObject, "restaurarOrdemAbas").click()
        salvar.click()
        QTest.qWait(220)
        self.assertEqual([pagina["key"] for pagina in self.backend.paginas], padrao)
        self.assertEqual(navegacao.property("currentIndex"), 0)
        self.assertEqual(self.qml_warnings, [])

    def test_dialogo_local_bloqueia_atalhos_globais_em_tela_reduzida(self):
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        self._processar_eventos()
        self.tabela.forceActiveFocus()

        QTest.keyClick(self.janela, Qt.Key_Return, Qt.ShiftModifier)
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "confirmarCobrancaListagem")
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(self.janela.property("dialogoGlobalAberto"))
        self.assertLessEqual(float(dialogo.property("width")), float(self.janela.property("width")))
        self.assertLessEqual(float(dialogo.property("height")), float(self.janela.property("height")))

        QTest.keyClick(self.janela, Qt.Key_3, Qt.AltModifier)
        self._processar_eventos()
        self.assertEqual(self.backend.tituloAtual, "Listagens")
        self.assertTrue(dialogo.property("visible"))
        dialogo.close()

    def test_central_confirma_nova_promessa_com_enter_em_tela_reduzida(self):
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, "clientCenter")
        dialogo = self.janela.findChild(QObject, "novaPromessaCentralDialog")
        campo_data = self.janela.findChild(QObject, "dataNovaPromessaField")
        campo_valor = self.janela.findChild(QObject, "valorNovaPromessaField")
        campo_observacao = self.janela.findChild(QObject, "observacaoNovaPromessaField")

        self.assertLessEqual(float(central.property("width")), float(self.janela.property("width")))
        self.assertLessEqual(float(central.property("height")), float(self.janela.property("height")))
        central.abrirNovaPromessa()
        self._processar_eventos()
        campo_data.setProperty("text", "18/08/2026")
        campo_valor.setProperty("text", "175,00")
        campo_observacao.setProperty("text", "Confirmada por Enter")
        campo_observacao.forceActiveFocus()

        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()

        self.assertFalse(dialogo.property("opened"))
        self.assertEqual(len(self.backend.centralPromessas), 1)
        self.assertEqual(self.backend.centralPromessas[0]["data"], "18/08/2026")

    def test_aba_clientes_abre_central_do_vinculo_escolhido_por_botao(self):
        outra_lista = self.banco.criar_listagem('Outra listagem do cadastro', '2026-08-01')
        self.banco.adicionar_cliente_listagem(outra_lista, self.cliente_aberto)
        outro_vinculo = self.banco.clientes_da_listagem(outra_lista)[0]['vinculo_id']
        self.banco.excluir_da_listagem(outro_vinculo, 'Outro', 'Historico preservado')
        self.backend.buscarClientes('')
        self.backend.selecionarPaginaPorChave("clientes")
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        self.janela.show()
        QTest.qWait(200)
        self._processar_eventos()
        linha = self._item_visual(f'selecionarCadastro_{self.cliente_aberto}')
        self.assertIsNotNone(linha)
        ponto = linha.mapToScene(QPointF(20, 10)).toPoint()
        QTest.mouseClick(self.janela, Qt.LeftButton, Qt.NoModifier, ponto)
        QTest.qWait(200)
        self._processar_eventos()
        self.assertEqual(self.backend.clienteSelecionado['id'], self.cliente_aberto)
        vinculos = self.janela.findChild(QObject, 'vinculosCadastroView')
        botao = self.janela.findChild(QObject, 'abrirCentralCadastroButton')
        indice = next(i for i, v in enumerate(self.backend.vinculosCliente) if v['vinculoId'] == outro_vinculo)
        vinculos.setProperty('currentIndex', indice)
        self._processar_eventos()
        self.assertTrue(botao.property('enabled'))
        ponto = botao.mapToScene(QPointF(20, 15)).toPoint()
        self.assertTrue(0 <= ponto.y() < self.janela.height())
        QTest.mouseClick(self.janela, Qt.LeftButton, Qt.NoModifier, ponto)
        self._processar_eventos()
        self.assertTrue(self.backend.centralAberta, str((ponto, botao.isVisible(), self.mensagens_backend, [w.toString() for w in self.qml_warnings])))
        self.assertEqual(self.backend.centralCliente['vinculoId'], outro_vinculo)
        self.assertEqual(self.backend.centralCliente['status'], 'excluido')
        self.backend.fecharCentralAcoes()
        sem_vinculo = self.banco.salvar_cliente('SEM-VINCULO', 'SEM VINCULO')
        self.backend.selecionarCliente(sem_vinculo)
        self._processar_eventos()
        self.assertFalse(botao.property('enabled'))
        self.backend.selecionarCliente(self.cliente_aberto)
        self._processar_eventos()
        self.assertEqual(vinculos.property('currentIndex'), 0)
        self.assertTrue(botao.property('enabled'))

    def test_exclusao_parcela_recusa_confirmacao_anterior_a_edicao_externa(self):
        self.banco.salvar_negociacao(self.vinculo_aberto, 300, quantidade=3,
                                    primeiro_vencimento='2026-09-10', data_negociacao='2026-09-01')
        p = self.banco.parcelas_negociacao(self.vinculo_aberto)[0]
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, 'clientCenter')
        central.setProperty('aba', 4)
        central.setProperty('parcelaSelecionada', p['id'])
        dialogo = self.janela.findChild(QObject, 'confirmarExcluirParcelaDialog')
        QMetaObject.invokeMethod(dialogo, 'open')
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.banco.salvar_parcela_negociacao(self.vinculo_aberto, p['numero'], 199, p['vencimento'], p['id'])
        self.backend._carregar_central(self.vinculo_aberto)
        self._processar_eventos()
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        self.assertEqual(len(self.banco.parcelas_negociacao(self.vinculo_aberto)), 3)
        self.assertTrue(any('mudou' in texto for _, texto, erro in self.mensagens_backend if erro))

    def test_central_cancela_retirada_spc_clicando_na_linha_do_tempo(self):
        self.janela.setWidth(800)
        self.janela.setHeight(600)
        self.banco.registrar_spc(self.vinculo_aberto, '2026-07-20')
        self.banco.retirar_cliente_do_spc(self.vinculo_aberto)
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, 'clientCenter')
        central.setProperty('aba', 2)
        self.janela.show()
        QTest.qWait(200)
        self._processar_eventos()
        evento = next(e['eventoId'] for e in self.backend.centralEventos if e['tipo'] == 'Retirada do SPC')
        linha = self._item_visual(f'eventoCentral_{evento}')
        self.assertIsNotNone(linha)
        ponto = linha.mapToScene(QPointF(20, 10)).toPoint()
        QTest.mouseClick(self.janela, Qt.LeftButton, Qt.NoModifier, ponto)
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, 'cancelarRetiradaSpcDialog')
        self.assertTrue(dialogo.property('visible'))
        self.assertTrue(central.property('subdialogoAberto'))
        self.assertLessEqual(dialogo.property('width'), self.janela.width())
        self.assertLessEqual(dialogo.property('height'), self.janela.height())
        QMetaObject.invokeMethod(dialogo, 'reject')
        self._processar_eventos()
        self.assertTrue(next(e for e in self.backend.centralEventos if e['eventoId'] == evento)['podeCancelarRetiradaSpc'])
        QTest.mouseClick(self.janela, Qt.LeftButton, Qt.NoModifier, ponto)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        QMetaObject.invokeMethod(dialogo, 'accept')
        self._processar_eventos()
        self.assertTrue(next(e for e in self.backend.centralEventos if e['eventoId'] == evento)['retiradaSpcCancelada'])
        self.assertEqual(self.backend.centralCliente['etapa'], 'spc')

    def test_central_mostra_listagens_e_situacao_antes_da_exclusao_geral(self):
        self.banco.registrar_spc(self.vinculo_aberto, "2026-07-20")
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self.backend.prepararExclusaoClienteCentral()
        self._processar_eventos()

        dialogo = self.janela.findChild(QObject, "excluirTodasListagensDialog")
        self.assertIsNotNone(dialogo)
        dialogo.setProperty("visible", True)
        self._processar_eventos()

        status = dialogo.findChild(QObject, "statusExclusaoTodasListagens")
        lista = dialogo.findChild(QObject, "listagensExclusaoResumo")
        retirar_spc = dialogo.findChild(QObject, "removeFromSpcWithCentralDelete")
        self.assertTrue(dialogo.property("visible"))
        self.assertIn("SPC: Sim", status.property("text"))
        self.assertIn("Em negociação: Não", status.property("text"))
        self.assertTrue(lista.property("visible"))
        self.assertTrue(retirar_spc.property("visible"))
        self.assertFalse(retirar_spc.property("checked"))
        self.assertEqual(len(self.backend.centralResumoExclusao["listagens"]), 1)

    def test_central_disponibiliza_inclusao_direta_de_promessa_com_alt_p(self):
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        dialogo = self.janela.findChild(QObject, "novaPromessaCentralDialog")
        campo_data = self.janela.findChild(QObject, "dataNovaPromessaField")
        campo_valor = self.janela.findChild(QObject, "valorNovaPromessaField")
        campo_observacao = self.janela.findChild(QObject, "observacaoNovaPromessaField")
        erro = self.janela.findChild(QObject, "erroNovaPromessaText")
        botao = self.janela.findChild(QObject, "novaPromessaCentralButton")
        atalho = self.janela.findChild(QObject, "novaPromessaShortcut")
        central = self.janela.findChild(QObject, "clientCenter")
        self.assertIsNotNone(dialogo)
        self.assertIsNotNone(campo_data)
        self.assertIsNotNone(campo_valor)
        self.assertIsNotNone(campo_observacao)
        self.assertIsNotNone(erro)
        self.assertIsNotNone(botao)
        self.assertIsNotNone(atalho)
        self.assertEqual(str(atalho.property("sequence")), "Alt+P")

        central.abrirNovaPromessa()
        self._processar_eventos()

        self.assertTrue(dialogo.property("visible"))
        campo_data.setProperty("text", "31/02/2026")
        central.salvarNovaPromessa()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(erro.property("visible"))
        self.assertEqual(len(self.backend.centralPromessas), 0)

        campo_data.setProperty("text", "15/08/2026")
        campo_valor.setProperty("text", "150,25")
        campo_observacao.setProperty("text", "Promessa incluída pela Central")
        central.salvarNovaPromessa()
        self._processar_eventos()

        self.assertEqual(len(self.backend.centralPromessas), 1)
        self.assertEqual(self.backend.centralPromessas[0]["valor"], "R$ 150,25")
        self.assertFalse(dialogo.property("opened"))

    def test_acompanhamento_mostra_data_apenas_ao_selecionar_promessa(self):
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        central = self.janela.findChild(QObject, "clientCenter")
        dialogo = self.janela.findChild(QObject, "acompanhamentoCentralDialog")
        resultado = self.janela.findChild(QObject, "resultadoAcompanhamentoCombo")
        campo_data = self.janela.findChild(QObject, "dataAcompanhamentoField")
        campo_valor = self.janela.findChild(QObject, "valorAcompanhamentoField")
        campo_observacao = self.janela.findChild(QObject, "observacaoAcompanhamentoField")
        erro = self.janela.findChild(QObject, "erroDataAcompanhamentoText")
        self.assertIsNotNone(dialogo)
        self.assertIsNotNone(resultado)
        self.assertIsNotNone(campo_data)
        self.assertIsNotNone(campo_valor)

        central.abrirAcompanhamento()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertFalse(campo_data.property("visible"))
        self.assertFalse(campo_valor.property("visible"))

        resultado.setProperty("currentIndex", 1)
        self._processar_eventos()
        self.assertFalse(campo_data.property("visible"))

        resultado.setProperty("currentIndex", 2)
        self._processar_eventos()
        self.assertTrue(campo_data.property("visible"))
        self.assertTrue(campo_valor.property("visible"))

        campo_data.setProperty("text", "31/02/2026")
        central.salvarAcompanhamento()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(erro.property("visible"))
        self.assertEqual(self.backend.centralPromessas, [])

        campo_data.setProperty("text", "20/08/2026")
        campo_valor.setProperty("text", "225,50")
        campo_observacao.setProperty("text", "Promessa pela tela de acompanhamento")
        central.salvarAcompanhamento()
        self._processar_eventos()
        self.assertEqual(len(self.backend.centralPromessas), 1)
        self.assertEqual(self.backend.centralPromessas[0]["dataIso"], "2026-08-20")
        self.assertFalse(dialogo.property("opened"))

    def test_acompanhamento_da_listagem_abre_direto_no_agendamento(self):
        dialogo = self.janela.findChild(QObject, "acompanhamentoListagem")
        resultado = self.janela.findChild(QObject, "resultadoAcompanhamentoListagemCombo")
        campo_data = self.janela.findChild(QObject, "dataAcompanhamentoListagemField")
        campo_valor = self.janela.findChild(QObject, "valorAcompanhamentoListagemField")
        calendario = self.janela.findChild(QObject, "calendarioAcompanhamentoListagem")
        campo_observacao = self.janela.findChild(QObject, "observacaoAcompanhamentoListagemField")
        erro = self.janela.findChild(QObject, "erroDataAcompanhamentoListagemText")
        botao = self.janela.findChild(QObject, "salvarAcompanhamentoListagemButton")
        self.assertIsNotNone(dialogo)
        self.assertIsNone(resultado)
        self.assertIsNotNone(campo_data)
        self.assertIsNotNone(campo_valor)
        self.assertIsNotNone(calendario)
        self.assertIsNotNone(campo_observacao)
        self.assertIsNotNone(erro)
        self.assertIsNotNone(botao)

        self.pagina.abrirAcompanhamentoAtual()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(campo_data.property("visible"))
        self.assertTrue(campo_valor.property("visible"))
        self.assertTrue(calendario.property("visible"))

        campo_data.setProperty("text", "31/02/2026")
        handler = self.janela.findChild(QObject, "listagensDialogEnterHandler")
        QMetaObject.invokeMethod(handler, "acceptActiveDialog")
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(erro.property("visible"))
        self.assertEqual(self.banco.promessas_cliente(self.cliente_aberto), [])

        campo_data.setProperty("text", "20/08/2026")
        campo_valor.setProperty("text", "225,50")
        campo_observacao.setProperty("text", "Promessa pela tela da listagem")
        QMetaObject.invokeMethod(handler, "acceptActiveDialog")
        self._processar_eventos()
        promessas = self.banco.promessas_cliente(self.cliente_aberto)
        self.assertEqual(len(promessas), 1)
        self.assertEqual(promessas[0]["data_prometida"], "2026-08-20")
        self.assertFalse(dialogo.property("opened"))

    def test_duplo_clique_no_acompanhamento_abre_calendario(self):
        celula = self._item_visual(
            "acompanhamentoClienteListagem", self.tabela.property("currentItem")
        )
        self.assertIsNotNone(celula)
        centro = celula.mapToScene(QPointF(celula.width() / 2, celula.height() / 2))
        QTest.mouseDClick(self.janela, Qt.LeftButton, pos=QPoint(round(centro.x()), round(centro.y())))
        self._processar_eventos()

        dialogo = self.janela.findChild(QObject, "acompanhamentoListagem")
        calendario = self.janela.findChild(QObject, "calendarioAcompanhamentoListagem")
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(calendario.property("visible"))

    def test_calendario_da_listagem_preenche_e_salva_data_prometida(self):
        dialogo = self.janela.findChild(QObject, "acompanhamentoListagem")
        campo_data = self.janela.findChild(QObject, "dataAcompanhamentoListagemField")
        calendario = self.janela.findChild(QObject, "calendarioAcompanhamentoListagem")
        mes = self.janela.findChild(QObject, "mesAcompanhamentoListagem")
        self.assertIsNotNone(calendario)
        self.assertIsNotNone(mes)

        self.pagina.abrirAcompanhamentoAtual()
        self._processar_eventos()
        self.assertTrue(dialogo.property("visible"))
        self.assertTrue(calendario.property("visible"))

        self.pagina.selecionarDataCalendario(2026, 8, 17)
        self._processar_eventos()
        self.assertEqual(campo_data.property("text"), "17/09/2026")
        self.assertEqual(mes.property("month"), 8)
        self.assertEqual(mes.property("year"), 2026)

        self.pagina.salvarAcompanhamentoAtual()
        self._processar_eventos()
        promessas = self.banco.promessas_cliente(self.cliente_aberto)
        self.assertEqual(len(promessas), 1)
        self.assertEqual(promessas[0]["data_prometida"], "2026-09-17")
        self.assertFalse(dialogo.property("opened"))

    def test_pagamentos_aplicam_gradiente_continuo_pela_idade_da_listagem(self):
        hoje = date.today()
        anterior = hoje.replace(year=hoje.year - 1)
        pagamentos = {}
        for indice, (nome, referencia) in enumerate((
            ("CLIENTE GRADIENTE ATUAL", hoje.replace(day=15)),
            ("CLIENTE GRADIENTE ANTERIOR", anterior),
        ), start=1):
            cliente = self.banco.salvar_cliente(f"GRAD-{indice}", nome)
            listagem = self.banco.criar_listagem(f"Gradiente {indice}", referencia.isoformat())
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
            self.banco.registrar_pagamento_detectado(vinculo, hoje.isoformat())

        self.backend.atualizarPagamentos()
        pagamentos = {item["nome"]: item for item in self.backend.pagamentosPendentes}
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()

        tabela = self.janela.findChild(QObject, "pagamentosPendentesTable")
        self.assertIsNotNone(tabela)
        self.assertLess(pagamentos["CLIENTE GRADIENTE ATUAL"]["idadeListagemDias"],
                        pagamentos["CLIENTE GRADIENTE ANTERIOR"]["idadeListagemDias"])
        self.assertLess(tabela.nivelAntiguidade(15), tabela.nivelAntiguidade(90))
        self.assertLess(tabela.nivelAntiguidade(90), tabela.nivelAntiguidade(180))
        self.assertEqual(tabela.nivelAntiguidade(365), 1.0)
        self.assertNotEqual(tabela.property("corRecenteFinal"), tabela.property("corAntigaFinal"))

    def test_pagamento_total_em_listagem_atrasada_pergunta_se_deve_retirar_do_spc(self):
        listagem_spc = self.banco.criar_listagem('SPC do pagamento', '2026-05-15')
        listagem_mensal = self.banco.criar_listagem('Mensal paga', '2026-06-15')
        for listagem in (listagem_spc, listagem_mensal):
            self.banco.adicionar_cliente_listagem(listagem, self.cliente_aberto)
        vinculo_spc = self.banco.clientes_da_listagem(listagem_spc)[0]['vinculo_id']
        vinculo_mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]['vinculo_id']
        self.banco.registrar_spc(vinculo_spc, '2026-06-01')
        self.banco.registrar_pagamento_detectado(vinculo_mensal, '2026-07-18')
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item['vinculo_id'] == vinculo_mensal)
        self.backend.atualizarPagamentos()
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()

        pagina = self.janela.findChild(QObject, 'pagamentosPage')
        pagina.confirmarClassificacao(pagamento['pagamento_id'], 'CLIENTE ABERTO', 'total')
        self._processar_eventos()
        confirmar = self.janela.findChild(QObject, 'paymentClassificationDialog')
        QMetaObject.invokeMethod(confirmar, 'accept')
        QTest.qWait(220)
        self._processar_eventos()

        pergunta = self.janela.findChild(QObject, 'confirmRemoveFromSpcAfterPayment')
        self.assertTrue(pergunta.property('visible'))
        mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]
        self.assertEqual((mensal['status'], mensal['motivo_exclusao']),
                         ('excluido', 'Pagamento'))
        self.assertEqual(self.banco.clientes_da_listagem(listagem_spc)[0]['etapa_cobranca'], 'spc')

        QMetaObject.invokeMethod(pergunta, 'accept')
        QTest.qWait(220)
        self._processar_eventos()
        self.assertEqual(self.banco.clientes_da_listagem(listagem_spc)[0]['etapa_cobranca'],
                         'cobranca')
        self.assertEqual(self.qml_warnings, [])

    def test_pagamentos_totais_filtros_teclado_e_tela_compacta(self):
        self.banco.registrar_pagamento_detectado(self.vinculo_aberto, '2026-07-18')
        pid = self.banco.pagamentos_pendentes()[0]['pagamento_id']
        self.backend.atualizarPagamentos()
        self.assertTrue(self.banco.classificar_pagamento_central(pid, 'total'))
        self.backend.atualizarPagamentos()
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'pagamentosPage')
        pagina.setProperty('aba', 4)
        self._processar_eventos()
        tabela = self.janela.findChild(QObject, 'pagamentosTotaisTable')
        lista = self.janela.findChild(QObject, 'pagamentosTotaisView')
        busca = self.janela.findChild(QObject, 'buscaPagamentosTotais')
        periodo = self.janela.findChild(QObject, 'periodoPagamentosTotais')
        self.assertEqual(lista.property('count'), 1)
        busca.setProperty('text', 'inexistente')
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 0)
        busca.setProperty('text', 'SEL-ABERTO')
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 1)
        busca.setProperty('text', 'selecao qml')
        periodo.setProperty('currentIndex', 1)
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 1)
        with self.banco.conexao() as con:
            con.execute("UPDATE historico_pagamentos SET analisado_em=? WHERE id=?", ((date.today()-timedelta(days=1)).isoformat()+'T10:30:00', pid))
        self.backend.atualizarPagamentos()
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 0)
        periodo.setProperty('currentIndex', 0)
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 1)
        self.janela.setWidth(1000)
        self.janela.setHeight(680)
        self._processar_eventos()
        botao = self.janela.findChild(QObject, 'abaPagamentosTotais')
        self.assertGreater(botao.property('width'), 130)
        self.assertGreater(lista.property('height'), 100)
        tabela.forceTableFocus()
        self._processar_eventos()
        QTest.keyClick(self.janela, Qt.Key_Return)
        self._processar_eventos()
        self.assertTrue(self.backend.centralAberta)
        self.assertEqual(self.backend.centralCliente['nome'], 'CLIENTE ABERTO')
        self.assertEqual(self.qml_warnings, [])

    def test_liberacao_credito_confirma_cancela_e_remove_com_historico(self):
        self.banco.registrar_pagamento_detectado(self.vinculo_aberto, date.today().isoformat())
        pid = self.banco.pagamentos_pendentes()[0]['pagamento_id']
        self.banco.classificar_pagamento_central(pid, 'total')
        self.backend.atualizarPagamentos()
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()
        pagina = self.janela.findChild(QObject, 'pagamentosPage')
        pagina.setProperty('aba', 4)
        self._processar_eventos()
        tabela = self.janela.findChild(QObject, 'pagamentosTotaisTable')
        lista = self.janela.findChild(QObject, 'pagamentosTotaisView')
        dialogo = self.janela.findChild(QObject, 'confirmarCreditoLiberadoDialog')
        botao = self.janela.findChild(QObject, 'marcarCreditoLiberadoButton')
        self.assertTrue(botao.property('enabled'))
        tabela.solicitarLiberacao()
        QTest.qWait(200)
        self._processar_eventos()
        self.assertTrue(dialogo.property('visible'))
        self.assertTrue(pagina.property('dialogoAberto'))
        self.assertFalse(botao.property('enabled'))
        QMetaObject.invokeMethod(dialogo, 'reject')
        QTest.qWait(200)
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 1)
        self.assertFalse(any(e['tipo']=='Crédito liberado' for e in self.banco.linha_tempo(self.cliente_aberto)))
        tabela.solicitarLiberacao()
        QTest.qWait(200)
        QMetaObject.invokeMethod(dialogo, 'accept')
        QTest.qWait(200)
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 0)
        self.assertFalse(botao.property('enabled'))
        self.backend.atualizarPagamentos()
        self._processar_eventos()
        self.assertEqual(lista.property('count'), 0)
        self.backend.abrirCentralAcoes(self.vinculo_aberto)
        self._processar_eventos()
        self.assertTrue(any(e['tipo']=='Crédito liberado' for e in self.backend.centralEventos))
        self.assertEqual(self.qml_warnings, [])

    def test_pagamentos_do_mesmo_cliente_iniciam_pela_listagem_mais_antiga(self):
        referencias = ("2026-08-15", "2026-05-15", "2026-06-15")
        pagamentos_por_referencia = {}
        for referencia in referencias:
            listagem = self.banco.criar_listagem(f"Pagamento cronológico {referencia}", referencia)
            self.banco.adicionar_cliente_listagem(listagem, self.cliente_aberto)
            vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
            self.banco.registrar_pagamento_detectado(vinculo, "2026-08-20")
            pagamento = next(
                item for item in self.banco.pagamentos_pendentes()
                if item["vinculo_id"] == vinculo
            )
            pagamentos_por_referencia[referencia] = pagamento["pagamento_id"]

        self.backend.atualizarPagamentos()
        self.backend.selecionarPaginaPorChave("pagamentos")
        self._processar_eventos()

        tabela = self.janela.findChild(QObject, "pagamentosPendentesTable")
        self.assertIsNotNone(tabela)
        tabela.setProperty("selectedPaymentId", 0)
        tabela.forceTableFocus()
        self._processar_eventos()
        self.assertEqual(
            tabela.property("selectedPaymentId"),
            pagamentos_por_referencia["2026-05-15"],
        )


if __name__ == "__main__":
    unittest.main()
