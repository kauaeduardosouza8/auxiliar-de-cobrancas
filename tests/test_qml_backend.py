import os
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSettings
from openpyxl import Workbook

from database import Banco
from importers import importar_listagem, importar_pagamentos, ler_planilha
from qml_backend import InterfaceBackend


class InterfaceBackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._backups_anteriores = os.environ.get("AUXILIAR_COBRANCAS_BACKUPS")
        os.environ["AUXILIAR_COBRANCAS_BACKUPS"] = str(Path(self.tmp.name) / "backups")
        self.banco = Banco(
            Path(self.tmp.name) / "qml_teste.db",
            criar_se_ausente=True,
            ddd_padrao="11",
        )
        self.config = QSettings(str(Path(self.tmp.name) / "interface.ini"), QSettings.IniFormat)
        self.backend = InterfaceBackend(self.banco, config=self.config)

    def tearDown(self):
        if self._backups_anteriores is None:
            os.environ.pop("AUXILIAR_COBRANCAS_BACKUPS", None)
        else:
            os.environ["AUXILIAR_COBRANCAS_BACKUPS"] = self._backups_anteriores
        self.tmp.cleanup()

    def test_origem_e_data_distinguem_exclusao_manual_de_controle_pagamento(self):
        cliente = self.banco.salvar_cliente("ORIGEM", "CLIENTE ORIGEM")
        listagem = self.banco.criar_listagem("Origem da exclusão", "2026-05-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        self.backend.excluirClienteListagem(vinculo, "Pagamento", "Exclusão pelo operador")
        item = self.backend.clientesListagem[0]
        self.assertEqual(item["origemExclusao"], "Exclusão manual")
        self.assertEqual(item["origemExclusaoCodigo"], "manual")
        momento = item["dataExclusaoIso"]
        self.assertEqual(item["dataExclusao"], datetime.fromisoformat(momento).strftime("%d/%m/%Y"))
        self.assertEqual(item["dataExclusaoCompleta"], datetime.fromisoformat(momento).strftime("%d/%m/%Y %H:%M"))
        self.assertFalse(self.banco.excluir_da_listagem(vinculo, "Outro", ""))
        self.assertEqual(self.banco.clientes_da_listagem(listagem)[0]["data_exclusao"], momento)

        self.backend.restaurarClienteListagem(vinculo)
        item = self.backend.clientesListagem[0]
        self.assertEqual((item["dataExclusaoIso"], item["origemExclusaoCodigo"]), ("", ""))
        self.banco.registrar_pagamento_detectado(vinculo, "2026-07-01")
        pagamento = self.banco.pagamentos_pendentes()[0]["pagamento_id"]
        self.backend.atualizarPagamentos()
        self.backend.classificarPagamento(pagamento, "total")
        item = self.backend.clientesListagem[0]
        self.assertEqual(item["origemExclusao"], "Controle de pagamento")
        self.assertEqual(item["origemExclusaoCodigo"], "controle_pagamento")
        with self.banco.conexao() as con:
            analisado = con.execute("SELECT analisado_em FROM historico_pagamentos WHERE id=?", (pagamento,)).fetchone()[0]
        self.assertEqual(item["dataExclusaoIso"], analisado)

        # Uma nova exclusão manual deve continuar manual, mesmo com pagamento anterior.
        self.backend.restaurarClienteListagem(vinculo)
        self.banco.excluir_cliente_de_todas_listagens(cliente)
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["origemExclusaoCodigo"], "manual")

    def test_migracao_origem_exclusao_preserva_dados_e_nao_adivinha_pagamento_manual(self):
        listagem = self.banco.criar_listagem("Exclusões antigas", "2026-05-01")
        vinculos = {}
        for nome in ("automatico", "correcao", "manual", "ambiguo", "sem_data"):
            cliente = self.banco.salvar_cliente(nome, nome.upper())
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = next(i["vinculo_id"] for i in self.banco.clientes_da_listagem(listagem)
                           if i["cliente_id"] == cliente)
            vinculos[nome] = vinculo
            self.banco.excluir_da_listagem(vinculo, "Outro" if nome == "manual" else "Pagamento", "Preservar")
        with self.banco.conexao() as con:
            con.execute("UPDATE listagem_clientes SET data_exclusao='2026-07-31T10:00:00'")
            for nome in ("automatico", "correcao", "ambiguo"):
                vinculo = vinculos[nome]
                cliente = con.execute("SELECT cliente_id FROM listagem_clientes WHERE id=?", (vinculo,)).fetchone()[0]
                analisado = "2026-07-31T10:00:00" if nome == "automatico" else "2026-07-30T09:00:00"
                pagamento = con.execute("""INSERT INTO historico_pagamentos
                    (vinculo_id,cliente_id,listagem_id,detectado_em,classificacao,analisado_em)
                    VALUES (?,?,?,'2026-07-29','total',?)""", (vinculo, cliente, listagem, analisado)).lastrowid
                if nome == "correcao":
                    con.execute("""INSERT INTO historico_reclassificacoes_pagamento
                        (pagamento_id,vinculo_id,cliente_id,classificacao_anterior,classificacao_nova,alterado_em)
                        VALUES (?,?,?,'parcial','total','2026-07-31T10:00:00')""", (pagamento, vinculo, cliente))
            con.execute("UPDATE listagem_clientes SET data_exclusao=NULL,motivo_exclusao=NULL WHERE id=?", (vinculos["sem_data"],))
            con.execute("ALTER TABLE listagem_clientes DROP COLUMN origem_exclusao")
            colunas = [r[1] for r in con.execute("PRAGMA table_info(listagem_clientes)")]
            antes = [tuple(r) for r in con.execute("SELECT * FROM listagem_clientes ORDER BY id")]
        for _ in range(2):
            migrado = Banco(self.banco.caminho, criar_se_ausente=True)
            with migrado.conexao() as con:
                depois = [tuple(r) for r in con.execute(f"SELECT {','.join(colunas)} FROM listagem_clientes ORDER BY id")]
                self.assertEqual(depois, antes)
                self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            origens = {r["vinculo_id"]: r["origem_exclusao"] for r in migrado.clientes_da_listagem(listagem)}
            self.assertEqual(origens, {vinculos["automatico"]: "controle_pagamento", vinculos["correcao"]: "controle_pagamento",
                                      vinculos["manual"]: "manual", vinculos["ambiguo"]: None, vinculos["sem_data"]: None})
        backups = list((Path(os.environ["AUXILIAR_COBRANCAS_BACKUPS"]).parent / "manuais").glob("antes_origem_exclusao_*.db"))
        self.assertEqual(len(backups), 1)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        desconhecido = next(r for r in self.backend.clientesListagem if r["vinculoId"] == vinculos["sem_data"])
        self.assertEqual((desconhecido["dataExclusao"], desconhecido["origemExclusao"]), ("—", "Não informada"))

    def test_paginas_e_tema_sao_independentes(self):
        self.assertEqual(len(self.backend.paginas), 8)
        chaves = {pagina["key"] for pagina in self.backend.paginas}
        self.assertTrue({"inicio", "atualizacoes", "acompanhamento"}.isdisjoint(chaves))
        self.assertIn("mensagens", {pagina["key"] for pagina in self.backend.paginas})
        self.assertEqual([pagina["index"] for pagina in self.backend.paginas], list(range(8)))
        self.backend.selecionarPaginaPorChave("listagens")
        self.assertEqual(self.backend.tituloAtual, "Listagens")
        tema = self.backend.temaEscuro
        self.backend.alternarTema()
        self.assertNotEqual(self.backend.temaEscuro, tema)
        self.assertTrue(self.config.contains("tema_escuro"))
        self.backend.definirCorDestaque("#70a8ff")
        self.backend.definirDensidade("ampla")
        self.assertEqual(self.backend.corDestaque, "#70a8ff")
        self.assertEqual(self.backend.alturaLinha, 60)

    def test_temas_visuais_persistem_sem_alterar_as_preferencias_do_padrao(self):
        self.backend.alternarTema()
        self.backend.definirCorDestaque("#70a8ff")
        self.assertFalse(self.backend.temaEscuro)
        self.backend.definirTemaVisual("distrito_neon")
        self.assertTrue(self.backend.temaEscuro)
        self.assertEqual(self.backend.cores["accent"], "#c9fc62")
        self.assertEqual(self.backend.fonteTitulos, "Consolas")
        self.backend.alternarTema()
        self.backend.definirCorDestaque("#123456")
        self.assertTrue(self.backend.temaEscuro)
        self.assertEqual(self.backend.corDestaque, "#c9fc62")
        self.backend.definirTemaVisual("codice_real")
        config_reaberta = QSettings(self.config.fileName(), QSettings.IniFormat)
        outro = InterfaceBackend(self.banco, config=config_reaberta)
        self.assertEqual(outro.temaVisual, "codice_real")
        self.assertFalse(outro.temaEscuro)
        self.assertEqual(outro.cores["nav"], "#392725")
        self.assertEqual(outro.fonteTitulos, "Georgia")
        outro.definirTemaVisual("padrao")
        self.assertFalse(outro.temaEscuro)
        self.assertEqual(outro.corDestaque, "#70a8ff")
        self.assertEqual(outro.cores["bg"], "#edf1f6")

    def test_ordem_das_abas_ignora_chaves_antigas_e_inclui_abas_ausentes(self):
        self.config.setValue("ordem_abas", ["cartas", "inicio", "cartas", "spc"])
        outro = InterfaceBackend(self.banco, config=self.config)
        chaves = [pagina["key"] for pagina in outro.paginas]
        self.assertEqual(chaves, ["cartas", "spc", "listagens", "pagamentos", "negociacoes",
                                  "clientes", "indicadores", "mensagens"])
        self.assertFalse(outro.salvarOrdemAbas(["cartas", "spc"]))
        self.assertEqual([pagina["key"] for pagina in outro.paginas], chaves)

    def test_migracao_remove_categoria_antiga_sem_apagar_listagens_historicas(self):
        caminho = Path(self.tmp.name) / "migracao_listagens_legadas.db"
        banco = Banco(caminho, criar_se_ausente=True)
        mensal = banco.criar_listagem("Mensal ativa", "2026-08-01")
        importacao_spc = banco.criar_listagem("Importação SPC", "2026-07-01")
        antiga = banco.criar_listagem("Clientes mais atrasados — 2025", "2025-12-31")
        cliente_mensal = banco.salvar_cliente("MIG-MENSAL", "CLIENTE MENSAL")
        cliente_spc = banco.salvar_cliente("MIG-SPC", "CLIENTE SPC")
        cliente_antigo = banco.salvar_cliente("MIG-ANTIGO", "CLIENTE ANTIGO")
        banco.adicionar_cliente_listagem(mensal, cliente_mensal)
        banco.adicionar_cliente_listagem(importacao_spc, cliente_spc)
        banco.adicionar_cliente_listagem(antiga, cliente_antigo)
        vinculo_spc = banco.clientes_da_listagem(importacao_spc)[0]["vinculo_id"]
        banco.registrar_spc(vinculo_spc, "2026-07-15")

        with banco.conexao() as con:
            colunas = {item["name"] for item in con.execute("PRAGMA table_info(listagens)")}
            if "categoria" not in colunas:
                con.execute("ALTER TABLE listagens ADD COLUMN categoria TEXT NOT NULL DEFAULT 'mensal'")
            con.execute("UPDATE listagens SET categoria='mensal' WHERE id=?", (mensal,))
            con.execute("UPDATE listagens SET categoria='spc_importacao' WHERE id=?", (importacao_spc,))
            con.execute("UPDATE listagens SET categoria='mais_atrasados_2025' WHERE id=?", (antiga,))

        migrado = Banco(caminho, criar_se_ausente=True)
        with migrado.conexao() as con:
            colunas = {item["name"] for item in con.execute("PRAGMA table_info(listagens)")}
            registros = {
                item["id"]: dict(item)
                for item in con.execute(
                    "SELECT id,nome_listagem,arquivada,visivel_listagens FROM listagens"
                )
            }
            total_vinculos = con.execute("SELECT COUNT(*) FROM listagem_clientes").fetchone()[0]

        self.assertNotIn("categoria", colunas)
        self.assertEqual((registros[mensal]["arquivada"], registros[mensal]["visivel_listagens"]),
                         (0, 1))
        self.assertEqual((registros[importacao_spc]["arquivada"],
                          registros[importacao_spc]["visivel_listagens"]), (0, 0))
        self.assertEqual((registros[antiga]["arquivada"], registros[antiga]["visivel_listagens"]),
                         (1, 0))
        self.assertEqual(total_vinculos, 3)
        self.assertEqual([item["id"] for item in migrado.listar_listagens()], [mensal])
        self.assertEqual(
            [item["vinculo_id"] for item in migrado.painel_acompanhamento("spc")],
            [vinculo_spc],
        )
        backups = list((Path(os.environ["AUXILIAR_COBRANCAS_BACKUPS"]).parent / "manuais").glob(
            "antes_migracao_visibilidade_listagens_*.db"
        ))
        self.assertEqual(len(backups), 1)

    def test_larguras_de_colunas_sao_persistentes_e_limitadas(self):
        chave = "teste_qml_persistencia"
        self.backend.config.remove(f"colunas/{chave}")
        self.backend.definirLarguraColuna(chave, 287)
        self.assertEqual(self.backend.larguraColuna(chave, 100), 287)
        outro_backend = InterfaceBackend(self.banco, config=self.config)
        self.assertEqual(outro_backend.larguraColuna(chave, 100), 287)
        outro_backend.definirLarguraColuna(chave, 10)
        self.assertEqual(outro_backend.larguraColuna(chave, 100), 50)
        self.backend.config.remove(f"colunas/{chave}")
        self.backend.config.sync()

    def test_backup_automatico_preserva_banco_isolado(self):
        cliente = self.banco.salvar_cliente("BACKUP-QML", "CLIENTE BACKUP")
        caminho = self.banco.criar_backup_automatico()
        self.assertIsNotNone(caminho)
        self.assertTrue(Path(caminho).exists())
        copia = Banco(caminho, criar_se_ausente=True)
        self.assertEqual(copia.cliente(cliente)["nome"], "CLIENTE BACKUP")

    def test_listagens_e_clientes_chegam_ao_qml_com_tipos_simples(self):
        cliente = self.banco.salvar_cliente("QML-1", "CLIENTE DA INTERFACE")
        listagem = self.banco.criar_listagem("Carteira QML", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.assertEqual(self.backend.listagens[0]["nome"], "Carteira QML")
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.listagemAberta["id"], listagem)
        self.assertEqual(self.backend.clientesListagem[0]["nome"], "CLIENTE DA INTERFACE")
        self.assertTrue(self.backend.clientesListagem[0]["semTelefone"])
        self.assertTrue({"flagCor", "spc", "negociacao", "cartaEnviada", "pagamentoDetectado",
                         "pagamentoParcial"}.issubset(self.backend.clientesListagem[0]))
        self.backend.fecharListagem()
        self.assertEqual(self.backend.clientesListagem, [])

    def test_listagens_sao_fornecidas_da_data_mais_recente_para_a_mais_antiga(self):
        for nome, referencia in (
            ("LISTA INTERMEDIÁRIA", "2026-05-15"),
            ("LISTA MAIS RECENTE", "2026-07-15"),
            ("LISTA MAIS ANTIGA", "2025-12-15"),
        ):
            self.banco.criar_listagem(nome, referencia)

        self.backend.atualizar()

        datas = [item["dataIso"] for item in self.backend.listagens]
        self.assertEqual(datas, sorted(datas, reverse=True))
        self.assertEqual(self.backend.listagens[0]["nome"], "LISTA MAIS RECENTE")

    def test_listagens_informam_clientes_com_pagamento_detectado_e_total(self):
        listagem = self.banco.criar_listagem("Resumo de pagamentos", "2026-07-01")
        cliente_detectado = self.banco.salvar_cliente("PAG-DET", "CLIENTE DETECTADO")
        cliente_total = self.banco.salvar_cliente("PAG-TOT", "CLIENTE PAGAMENTO TOTAL")
        self.banco.adicionar_cliente_listagem(listagem, cliente_detectado)
        self.banco.adicionar_cliente_listagem(listagem, cliente_total)
        vinculos = {item["cliente_id"]: item["vinculo_id"]
                    for item in self.banco.clientes_da_listagem(listagem)}
        self.banco.registrar_pagamento_detectado(vinculos[cliente_detectado], "2026-07-10")
        self.banco.registrar_pagamento_detectado(vinculos[cliente_total], "2026-07-11")
        pagamento_total = next(item for item in self.banco.pagamentos_pendentes()
                               if item["cliente_id"] == cliente_total)
        self.banco.classificar_pagamento_central(pagamento_total["pagamento_id"], "total")

        self.backend.atualizar()

        resumo = next(item for item in self.backend.listagens if item["id"] == listagem)
        self.assertEqual(resumo["detectados"], 1)
        self.assertEqual(resumo["pagamentosTotais"], 1)

    def test_mesmo_cliente_pode_ser_excluido_de_varias_listagens(self):
        cliente = self.banco.salvar_cliente("MULTI-EXC", "CLIENTE EM VÁRIAS LISTAGENS")
        listagens = [self.banco.criar_listagem(f"Lista {indice}", f"2026-0{indice}-15")
                     for indice in range(1, 4)]
        for listagem in listagens:
            self.banco.adicionar_cliente_listagem(listagem, cliente)

        self.backend.atualizar()
        for listagem in listagens:
            self.backend.abrirListagem(listagem)
            vinculo = self.backend.clientesListagem[0]["vinculoId"]
            self.backend.excluirClienteListagem(vinculo, "Outro", "Exclusão independente")
            registro = self.banco.clientes_da_listagem(listagem)[0]
            self.assertEqual(registro["status"], "excluido")

        self.assertEqual(
            sum(item["status"] == "excluido"
                for listagem in listagens
                for item in self.banco.clientes_da_listagem(listagem)),
            3,
        )

    def test_acoes_nativas_de_listagem_preservam_cadastro_e_importam_planilha(self):
        self.backend.criarListagem("2026-07-18")
        listagem = self.backend.listagemAberta["id"]
        cliente = self.banco.salvar_cliente("QML-ADD", "CLIENTE ADICIONADO")
        self.backend.adicionarClienteListagem(cliente)
        self.assertEqual(self.backend.clientesListagem[0]["nome"], "CLIENTE ADICIONADO")

        vinculo = self.backend.clientesListagem[0]["vinculoId"]
        self.backend.excluirClienteListagem(vinculo, "Teste QML", "conferido")
        self.assertEqual(self.backend.clientesListagem[0]["status"], "Excluído")
        self.backend.restaurarClienteListagem(vinculo)
        self.assertEqual(self.backend.clientesListagem[0]["status"], "Em aberto")

        arquivo = Path(self.tmp.name) / "inadimplentes.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["QML-IMP", "CLIENTE IMPORTADO", "", "11999999999", "Cidade Exemplo"])
        wb.save(arquivo); wb.close()
        self.backend.prepararImportacaoListagem(str(arquivo))
        self.assertEqual(self.backend.previewImportacaoListagem["validos"], 1)
        self.backend.confirmarImportacaoListagem()
        self.assertEqual({item["codigo"] for item in self.backend.clientesListagem}, {"QML-ADD", "QML-IMP"})

        self.backend.excluirListagem(listagem)
        self.assertFalse(any(item["id"] == listagem for item in self.backend.listagens))
        self.assertIsNotNone(self.banco.cliente(cliente))
        with self.banco.conexao() as con:
            arquivada = con.execute(
                "SELECT arquivada,visivel_listagens FROM listagens WHERE id=?", (listagem,)
            ).fetchone()
            vinculos_preservados = con.execute(
                "SELECT COUNT(*) FROM listagem_clientes WHERE listagem_id=?", (listagem,)
            ).fetchone()[0]
        self.assertEqual((arquivada["arquivada"], arquivada["visivel_listagens"]), (1, 0))
        self.assertEqual(vinculos_preservados, 2)

    def test_importacao_de_listagem_faz_rollback_integral_em_erro(self):
        listagem = self.banco.criar_listagem("Importação atômica", "2026-07-01")
        arquivo = Path(self.tmp.name) / "rollback_listagem.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["ROLL-L1", "PRIMEIRO CLIENTE", "", "", ""])
        ws.append(["ROLL-L2", "SEGUNDO CLIENTE", "", "", ""])
        wb.save(arquivo); wb.close()
        original = self.banco.salvar_cliente
        chamadas = 0

        def falhar_na_segunda(*args, **kwargs):
            nonlocal chamadas
            chamadas += 1
            if chamadas == 2:
                raise RuntimeError("falha simulada")
            return original(*args, **kwargs)

        self.banco.salvar_cliente = falhar_na_segunda
        with self.assertRaisesRegex(RuntimeError, "falha simulada"):
            importar_listagem(self.banco, listagem, arquivo)

        self.assertEqual(self.banco.clientes_da_listagem(listagem), [])
        self.assertEqual(self.banco.buscar_clientes("ROLL-L"), [])

    def test_importacao_de_pagamentos_faz_rollback_de_lote_e_cadastro(self):
        cliente = self.banco.salvar_cliente("ROLL-P1", "NOME ORIGINAL")
        arquivo = Path(self.tmp.name) / "22072026.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["ROLL-P1", "NOME ALTERADO", "", "", ""])
        ws.append(["ROLL-P2", "OUTRO CLIENTE", "", "", ""])
        wb.save(arquivo); wb.close()
        original = self.banco.registrar_pagamento
        chamadas = 0

        def falhar_na_segunda(*args, **kwargs):
            nonlocal chamadas
            chamadas += 1
            if chamadas == 2:
                raise RuntimeError("falha simulada")
            return original(*args, **kwargs)

        self.banco.registrar_pagamento = falhar_na_segunda
        with self.assertRaisesRegex(RuntimeError, "falha simulada"):
            importar_pagamentos(self.banco, arquivo)

        self.assertEqual(self.banco.listar_importacoes(), [])
        self.assertEqual(self.banco.cliente(cliente)["nome"], "NOME ORIGINAL")
        with self.banco.conexao() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM pagamentos_importados").fetchone()[0], 0)

    def test_importacoes_por_periodo_preservam_origem_e_classificacao_com_mesma_data_final(self):
        cliente = self.banco.salvar_cliente("PAG-PERIODO", "CLIENTE DO RELATÓRIO")
        listagem = self.banco.criar_listagem("Cobrança em aberto", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        arquivo_diario = Path(self.tmp.name) / "31072026.xlsx"
        arquivo = Path(self.tmp.name) / "relatório consolidado.xlsx"
        wb = Workbook()
        wb.active.append(["Código", "Nome Cliente"])
        wb.active.append(["PAG-PERIODO", "CLIENTE DO RELATÓRIO"])
        wb.active.append(["SEM-CADASTRO", "CLIENTE NÃO CADASTRADO"])
        wb.save(arquivo_diario)
        wb.save(arquivo)
        wb.close()

        diario, _ = importar_pagamentos(self.banco, arquivo_diario)
        primeiro, resumo = importar_pagamentos(self.banco, arquivo, periodo=("01/07/2026", "31/07/2026"))
        segundo, _ = importar_pagamentos(self.banco, arquivo, periodo=("15/07/2026", "31/07/2026"))
        with self.assertRaisesRegex(ValueError, "já foi importado"):
            importar_pagamentos(self.banco, arquivo, periodo=("2026-07-15", "2026-07-31"))
        self.assertEqual((resumo.importados, resumo.sem_correspondencia, resumo.correlacoes), (2, 1, 1))
        self.assertEqual(len(self.banco.listar_importacoes()), 3)

        self.banco.excluir_importacao_pagamentos(diario)
        self.backend.atualizarPagamentos()
        self.assertEqual(self.backend.pagamentosPendentes[0]["periodo"], "15/07/2026 a 31/07/2026")
        self.banco.excluir_importacao_pagamentos(segundo)
        self.backend.atualizarPagamentos()
        item = self.backend.pagamentosPendentes[0]
        self.assertEqual(item["periodo"], "01/07/2026 a 31/07/2026")
        self.assertEqual(item["arquivoPeriodo"], arquivo.name)
        self.assertTrue(self.banco.classificar_pagamento_central(item["pagamentoId"], "parcial"))

        self.banco.excluir_importacao_pagamentos(primeiro)
        self.backend.atualizarPagamentos()
        self.assertEqual(self.backend.importacoesPagamentos, [])
        self.assertEqual(self.backend.pagamentosPendentes, [])
        self.assertEqual(self.backend.pagamentosClassificados[0]["periodo"], item["periodo"])
        self.assertTrue(any(item["periodo"] in evento["descricao"] for evento in self.banco.linha_tempo(cliente)))

    def test_importacoes_preservam_cadastro_existente_mesmo_com_dados_divergentes(self):
        cliente = self.banco.salvar_cliente(
            "PRESERVA-1", "NOME CORRETO", "CPF-CORRETO", "11911112222", "Cidade Exemplo"
        )
        listagem = self.banco.criar_listagem("Cadastro preservado", "2026-08-01")
        arquivo_listagem = Path(self.tmp.name) / "cadastro_preservado.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["PRESERVA-1", "", "CPF-DIVERGENTE", "11999999999", "Outra cidade"])
        wb.save(arquivo_listagem); wb.close()

        resumo = importar_listagem(self.banco, listagem, arquivo_listagem)
        self.assertEqual(resumo.cadastros_preservados, 1)
        self.assertEqual(
            {chave: self.banco.cliente(cliente)[chave]
             for chave in ("nome", "cpf", "telefone", "telefone_2", "cidade")},
            {"nome": "NOME CORRETO", "cpf": "CPF-CORRETO",
             "telefone": "11911112222", "telefone_2": "11999999999",
             "cidade": "Cidade Exemplo"},
        )

        arquivo_pagamentos = Path(self.tmp.name) / "24082026.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["PRESERVA-1", "NOME DIVERGENTE", "OUTRO-CPF", "11000000000", "Outra"])
        wb.save(arquivo_pagamentos); wb.close()
        importar_pagamentos(self.banco, arquivo_pagamentos)

        self.assertEqual(
            {chave: self.banco.cliente(cliente)[chave]
             for chave in ("nome", "cpf", "telefone", "cidade")},
            {"nome": "NOME CORRETO", "cpf": "CPF-CORRETO",
             "telefone": "11911112222", "cidade": "Cidade Exemplo"},
        )

    def test_pagamentos_completam_vazios_e_importam_segundo_telefone_distinto(self):
        cliente = self.banco.salvar_cliente(
            "PAG-FONE-2", "NOME MANUAL", "", "11999998888", ""
        )
        arquivo = Path(self.tmp.name) / "31082026.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "Telefone 1", "Telefone 2", "CPF", "Cidade"])
        ws.append([
            "PAG-FONE-2", "NOME DA PLANILHA", "39", "(11) 98888-7777",
            "123.456.789-00", "Cidade Exemplo",
        ])
        wb.save(arquivo); wb.close()

        _importacao_id, resumo = importar_pagamentos(self.banco, arquivo)

        cadastro = self.banco.cliente(cliente)
        self.assertEqual(cadastro["nome"], "NOME MANUAL")
        self.assertEqual(cadastro["cpf"], "123.456.789-00")
        self.assertEqual(cadastro["cidade"], "Cidade Exemplo")
        self.assertEqual(
            (cadastro["telefone"], cadastro["telefone_2"], cadastro["telefone_3"]),
            ("11999998888", "11988887777", ""),
        )
        self.assertEqual(resumo.cadastros_completados, 1)
        self.assertEqual(resumo.telefones_atualizados, 1)
        self.assertTrue(any(
            item["tipo"] == "Telefone adicionado"
            and "planilha de pagamentos" in item["descricao"]
            for item in self.banco.linha_tempo(cliente)
        ))

    def test_nova_listagem_preenche_somente_telefone_ausente_e_regulariza_marcacao(self):
        cliente = self.banco.salvar_cliente(
            "ATUALIZA-FONE", "CLIENTE SEM TELEFONE", "CPF-PRESERVADO", "", "Cidade Exemplo"
        )
        listagem_anterior = self.banco.criar_listagem("Listagem anterior", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem_anterior, cliente)
        vinculo_anterior = self.banco.clientes_da_listagem(listagem_anterior)[0]["vinculo_id"]
        self.banco.definir_telefone_invalido(vinculo_anterior, True)

        nova_listagem = self.banco.criar_listagem("Nova listagem", "2026-08-01")
        arquivo = Path(self.tmp.name) / "telefone_atualizado.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append([
            "ATUALIZA-FONE", "NOME DIVERGENTE", "CPF-DIVERGENTE",
            "11999998888", "Cidade divergente",
        ])
        wb.save(arquivo); wb.close()

        resumo = importar_listagem(self.banco, nova_listagem, arquivo)

        cadastro = self.banco.cliente(cliente)
        self.assertEqual(resumo.telefones_atualizados, 1)
        self.assertEqual(cadastro["telefone"], "11999998888")
        self.assertEqual(cadastro["nome"], "CLIENTE SEM TELEFONE")
        self.assertEqual(cadastro["cpf"], "CPF-PRESERVADO")
        self.assertEqual(cadastro["cidade"], "Cidade Exemplo")
        self.assertEqual(len(self.banco.clientes_da_listagem(nova_listagem)), 1)
        with self.banco.conexao() as con:
            pendentes = con.execute(
                """SELECT COUNT(*) FROM telefones_invalidos
                   WHERE cliente_id=? AND resolvido_em IS NULL""",
                (cliente,),
            ).fetchone()[0]
        self.assertEqual(pendentes, 0)
        self.assertTrue(any(
            item["tipo"] == "Contato restabelecido"
            and "nova listagem" in item["descricao"]
            for item in self.banco.linha_tempo(cliente)
        ))

    def test_complemento_por_planilha_preserva_dados_e_rejeita_marcadores_do_erp(self):
        cliente = self.banco.salvar_cliente(
            "COMPLETA-PLANILHA", "NOME MANUAL", "", "11999998888", ""
        )

        with self.banco.conexao() as con:
            resultado = self.banco.preencher_dados_vazios_cliente_planilha(
                cliente,
                "NOME DA PLANILHA",
                "123.456.789-00",
                "Cidade Exemplo",
                "39",
                "(11) 98888-7777",
                "123456789",
                _con=con,
            )

        cadastro = self.banco.cliente(cliente)
        self.assertEqual(cadastro["nome"], "NOME MANUAL")
        self.assertEqual(cadastro["cpf"], "123.456.789-00")
        self.assertEqual(cadastro["cidade"], "Cidade Exemplo")
        self.assertEqual(
            (cadastro["telefone"], cadastro["telefone_2"], cadastro["telefone_3"]),
            ("11999998888", "11988887777", ""),
        )
        self.assertEqual(resultado["campos_preenchidos"], ["cpf", "cidade"])
        self.assertEqual(resultado["telefones_adicionados"], ["11988887777"])

        with self.banco.conexao() as con:
            repetido = self.banco.preencher_dados_vazios_cliente_planilha(
                cliente, "OUTRO NOME", "OUTRO CPF", "Outra", "11988887777", _con=con
            )
        self.assertEqual(repetido, {"campos_preenchidos": [], "telefones_adicionados": []})
        self.assertEqual(self.banco.cliente(cliente)["nome"], "NOME MANUAL")

    def test_telefone_sem_ddd_respeita_ddd_padrao_configuravel_e_migracao(self):
        banco_neutro = Banco(Path(self.tmp.name) / "sem_ddd_padrao.db", criar_se_ausente=True)
        self.assertEqual(banco_neutro.ddd_padrao, "")
        sem_ddd = banco_neutro.salvar_cliente("LOCAL-1", "CLIENTE LOCAL", telefone="99999-8888")
        self.assertEqual(banco_neutro.cliente(sem_ddd)["telefone"], "999998888")
        banco_neutro.definir_ddd_padrao("21")
        self.assertEqual(banco_neutro.ddd_padrao, "21")
        self.assertEqual(banco_neutro.cliente(sem_ddd)["telefone"], "21999998888")

        cliente = self.banco.salvar_cliente(
            "DDD-NOVO", "CLIENTE NOVO", telefone="99999-8888"
        )
        self.assertEqual(self.banco.cliente(cliente)["telefone"], "11999998888")

        self.banco.atualizar_cliente(
            cliente, "DDD-NOVO", "CLIENTE NOVO", telefone="98888-7777"
        )
        self.assertEqual(self.banco.cliente(cliente)["telefone"], "11988887777")

        sem_telefone = self.banco.salvar_cliente("DDD-REL", "CLIENTE RELATÓRIO")
        listagem = self.banco.criar_listagem("DDD por relatório", "2026-08-01")
        arquivo = Path(self.tmp.name) / "ddd_padrao.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "CPF", "Telefone 1", "Cidade"])
        ws.append(["DDD-REL", "CLIENTE RELATÓRIO", "", "(99)888--7777", ""])
        wb.save(arquivo); wb.close()
        resumo = importar_listagem(self.banco, listagem, arquivo)
        self.assertEqual(resumo.telefones_atualizados, 1)
        self.assertEqual(self.banco.cliente(sem_telefone)["telefone"], "11998887777")

        telefone_fixo = self.banco.salvar_cliente(
            "DDD-FIXO", "TELEFONE FIXO", telefone="3333-4444"
        )
        self.assertEqual(self.banco.cliente(telefone_fixo)["telefone"], "1133334444")

        with self.banco.conexao() as con:
            con.execute(
                "UPDATE clientes SET telefone=? WHERE id=?",
                ("99111-2222", cliente),
            )
        recarregado = Banco(self.banco.caminho, criar_se_ausente=True)
        self.assertEqual(recarregado.cliente(cliente)["telefone"], "11991112222")
        backups = list((Path(self.tmp.name) / "manuais").glob(
            "antes_normalizacao_ddd_*.db"
        ))
        self.assertGreaterEqual(len(backups), 1)

        self.assertFalse(self.backend.definirDddPadrao("05"))
        self.assertTrue(self.backend.definirDddPadrao("31"))
        self.assertEqual(self.backend.dddPadrao, "31")

    def test_planilha_prioriza_celular_e_importa_tres_telefones_sem_repeticao(self):
        listagem = self.banco.criar_listagem("Três telefones", "2026-08-01")
        arquivo = Path(self.tmp.name) / "tres_telefones.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append([
            "Código", "Nome Cliente", "Telefone 1", "Celular do Cliente",
            "Telefone 2", "CPF", "Cidade",
        ])
        ws.append([
            "TRES-FONES", "CLIENTE TRÊS FONES", "(11) 3333-4444",
            "99999-8888", "+55 (11) 98888-7777", "123", "Cidade Exemplo",
        ])
        wb.save(arquivo); wb.close()

        item = next(ler_planilha(arquivo))
        self.assertEqual(
            item["telefones"],
            ["99999-8888", "(11) 3333-4444", "+55 (11) 98888-7777"],
        )
        resumo = importar_listagem(self.banco, listagem, arquivo)
        self.assertEqual(resumo.importados, 1)
        cliente = self.banco.buscar_clientes("TRÊS FONES")[0]
        self.assertEqual(
            (cliente["telefone"], cliente["telefone_2"], cliente["telefone_3"]),
            ("11999998888", "1133334444", "11988887777"),
        )

        self.banco.mesclar_telefones_cliente(
            cliente["id"], "(11) 3333-4444", "99999-8888"
        )
        recarregado = self.banco.cliente(cliente["id"])
        self.assertEqual(
            (recarregado["telefone"], recarregado["telefone_2"], recarregado["telefone_3"]),
            ("11999998888", "1133334444", "11988887777"),
        )

    def test_flag_somente_fixo_considera_todos_os_telefones_e_formatos(self):
        casos = [
            (("", "", ""), False),
            (("(11) 3333-4444", "", ""), True),
            (("", "2345-6789", ""), True),
            (("", "", "+55 (11) 4567-8901"), True),
            (("1133334444", "1145678901", "2157123456"), True),
            (("1133334444", "11999998888", ""), False),
            (("1133334444", "1145678901", "11999998888"), False),
            (("11999998888", "1133334444", ""), False),
            (("1133334444 / 11999998888", "", ""), False),
            (("1133334444", "12345", ""), False),
            (("1133334444", "1171234567", ""), False),
            (("1199998888", "", ""), False),
            (("11333344444", "", ""), False),
            (("0033334444", "", ""), False),
        ]
        for telefones, esperado in casos:
            with self.subTest(telefones=telefones):
                registro = dict(zip(("telefone", "telefone_2", "telefone_3"), telefones))
                self.assertEqual(self.backend._indicadores_telefone(registro)["somenteTelefoneFixo"], esperado)

    def test_flag_fixo_em_cadastro_listagens_operacional_pagamentos_e_central(self):
        cliente = self.banco.salvar_cliente("FIXO", "CLIENTE FIXO", telefone="33334444", telefone_3="45678901")
        lista = self.banco.criar_listagem("Fixos", "2026-08-01")
        anterior = self.banco.criar_listagem("Anterior", "2026-07-01")
        for listagem in (lista, anterior):
            self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.banco.atualizar_acompanhamento(vinculo, "spc", None)
        self.banco.registrar_pagamento_detectado(vinculo, "2026-08-27")
        antes = self.banco.cliente(cliente)
        # Uma nova instância identifica também os cadastros já existentes.
        outro = InterfaceBackend(self.banco, config=self.config)
        outro.buscarClientes("FIXO")
        outro.selecionarCliente(cliente)
        outro.abrirListagem(lista)
        outro.selecionarPaginaPorChave("spc")
        outro.atualizarPagamentos()
        outro.abrirCentralAcoes(vinculo)
        for registro in (outro.clientes[0], outro.clienteSelecionado, outro.clientesListagem[0],
                         outro.operacionalRegistros[0], outro.pagamentosEspeciais[0], outro.centralCliente):
            self.assertTrue(registro["somenteTelefoneFixo"])
            self.assertFalse(registro["semTelefone"])
        self.assertEqual(outro.clientesListagem[0]["flagCor"], "amarela")
        self.assertFalse(outro.clientesListagem[0]["telefoneInvalido"])
        self.assertTrue(outro.prepararUltimaMensagemWhatsAppListagem(vinculo)["ok"])
        self.assertEqual(self.banco.cliente(cliente), antes)
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])
        self.assertTrue(outro.salvarCadastroCentral("FIXO", "CLIENTE FIXO", "", "33334444", "", "999998888"))
        for registro in (outro.clientes[0], outro.clienteSelecionado, outro.clientesListagem[0],
                         outro.operacionalRegistros[0], outro.pagamentosEspeciais[0], outro.centralCliente):
            self.assertFalse(registro["somenteTelefoneFixo"])

    def test_flag_fixo_recalculada_ao_editar_cadastro_e_importar_celular(self):
        cliente = self.banco.salvar_cliente("FIXO-EDITAR", "CLIENTE FIXO", telefone="33334444")
        lista = self.banco.criar_listagem("Editar fixos", "2026-08-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(lista)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]
        self.backend.abrirCentralAcoes(vinculo)
        self.assertTrue(self.backend.centralCliente["somenteTelefoneFixo"])
        self.assertTrue(self.backend.salvarCadastroCentral("FIXO-EDITAR", "CLIENTE FIXO", "", "33334444", "", "", "999998888"))
        self.assertFalse(self.backend.centralCliente["somenteTelefoneFixo"])
        self.assertFalse(self.backend.clientesListagem[0]["somenteTelefoneFixo"])
        self.assertTrue(self.backend.salvarCadastroCentral("FIXO-EDITAR", "CLIENTE FIXO", "", "33334444", ""))
        self.assertTrue(self.backend.clientesListagem[0]["somenteTelefoneFixo"])
        arquivo = Path(self.tmp.name) / "celular_novo.xlsx"
        wb = Workbook(); ws = wb.active
        ws.append(["Código", "Nome Cliente", "Celular do Cliente"])
        ws.append(["FIXO-EDITAR", "CLIENTE FIXO", "99999-8888"])
        wb.save(arquivo); wb.close()
        importar_listagem(self.banco, lista, arquivo)
        self.backend.abrirListagem(lista)
        self.assertFalse(self.backend.clientesListagem[0]["somenteTelefoneFixo"])
        self.assertEqual(self.banco.cliente(cliente)["telefone"], "1133334444")

    def test_aviso_usa_cobranca_mais_recente_do_cliente_em_outra_listagem_ativa(self):
        cliente = self.banco.salvar_cliente("AVISO", "CLIENTE AVISO")
        outro_cliente = self.banco.salvar_cliente("OUTRO", "OUTRO CLIENTE")
        vinculos = {}
        for nome in ("Atual", "Anterior", "Recente", "Arquivada", "Oculta"):
            lista = self.banco.criar_listagem(nome, "2026-07-15")
            self.banco.adicionar_cliente_listagem(lista, cliente)
            vinculos[nome] = self.banco.clientes_da_listagem(lista)[0]

        atual = vinculos["Atual"]["listagem_id"]
        anterior = vinculos["Anterior"]["vinculo_id"]
        recente = vinculos["Recente"]["vinculo_id"]
        self.banco.adicionar_cliente_listagem(atual, outro_cliente)
        agora = datetime.now().replace(microsecond=0)
        with patch("database.datetime", wraps=datetime) as relogio:
            relogio.now.return_value = agora - timedelta(days=2)
            envio_anterior = self.banco.marcar_cobranca_enviada(anterior)
            relogio.now.return_value = agora - timedelta(days=1)
            envio_recente = self.banco.marcar_cobranca_enviada(recente)

        for nome in ("Atual", "Arquivada", "Oculta"):
            self.banco.marcar_cobranca_enviada(vinculos[nome]["vinculo_id"])
        self.banco.excluir_listagem(vinculos["Arquivada"]["listagem_id"])
        with self.banco.conexao() as con:
            con.execute("UPDATE listagens SET visivel_listagens=0 WHERE id=?",
                        (vinculos["Oculta"]["listagem_id"],))
        self.banco.definir_telefone_invalido(anterior)

        self.backend.atualizar()
        self.backend.abrirListagem(atual)
        item, outro = self.backend.clientesListagem
        self.assertEqual((item["cobrancaOutraListagemNome"], item["cobrancaOutraListagemIso"]),
                         ("Recente", envio_recente))
        self.assertEqual(outro["cobrancaOutraListagemIso"], "")

        self.assertTrue(self.backend.excluirListagem(vinculos["Recente"]["listagem_id"]))
        item = self.backend.clientesListagem[0]
        self.assertEqual((item["cobrancaOutraListagemNome"], item["cobrancaOutraListagemIso"]),
                         ("Anterior", envio_anterior))
        self.assertTrue(self.backend.excluirListagem(vinculos["Anterior"]["listagem_id"]))
        self.assertEqual(self.backend.clientesListagem[0]["cobrancaOutraListagemIso"], "")

    def test_listagem_registra_cobranca_e_atualiza_acompanhamento_em_24_horas(self):
        cliente = self.banco.salvar_cliente("SHIFT-QML", "CLIENTE SHIFT ENTER")
        listagem = self.banco.criar_listagem("Fluxo direto QML", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]

        data_agendada = "2026-07-30"
        self.banco.salvar_promessa(vinculo, data_agendada)
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "30/07/2026")

        self.backend.registrarCobrancaListagem(vinculo)
        registro = self.backend.clientesListagem[0]
        self.assertEqual(registro["totalCobrancas"], 1)
        self.assertEqual(registro["acompanhamento"], "Em aguardo")
        self.assertEqual(self.banco.promessas_cliente(cliente)[0]["status"], "aguardando")

        momento_antigo = (datetime.now() - timedelta(hours=25)).isoformat(timespec="seconds")
        with self.banco.conexao() as con:
            con.execute("UPDATE cobrancas_enviadas SET enviada_em=? WHERE vinculo_id=?", (momento_antigo, vinculo))
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "Não respondeu")

        self.backend.salvarAcompanhamentoListagem(vinculo, "", "Solicitou retorno", "Retornar amanhã", "")
        registro = self.backend.clientesListagem[0]
        self.assertEqual(registro["acompanhamento"], "Solicitou retorno")
        self.assertEqual(registro["ultimoResultado"], "Solicitou retorno")

        self.banco.salvar_promessa(vinculo, data_agendada)
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "30/07/2026")

    def test_whatsapp_normaliza_telefone_abre_link_e_nao_registra_so_ao_abrir(self):
        cliente = self.banco.salvar_cliente(
            "WHATSAPP-1", "JOÃO DA SILVA", telefone="(11) 99999-8888",
            telefone_2="(11) 98888-7777"
        )
        listagem = self.banco.criar_listagem("WhatsApp", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]
        enderecos = []
        self.backend._abrir_url = lambda endereco: enderecos.append(endereco) or True

        preparacao = self.backend.prepararWhatsAppListagem(vinculo)
        self.assertTrue(preparacao["ok"])
        self.assertEqual(preparacao["numero"], "5511999998888")
        self.assertEqual(preparacao["telefones"], ["11999998888", "11988887777"])
        self.assertIn(f"{self.backend._saudacao_whatsapp()}, João.", preparacao["mensagem"])
        self.assertTrue(
            self.backend.abrirWhatsAppListagem(vinculo, "Olá, João.\nPodemos conversar?")
        )

        self.assertEqual(len(enderecos), 1)
        endereco = bytes(enderecos[0].toEncoded()).decode("ascii")
        self.assertIn("https://web.whatsapp.com/send?phone=5511999998888&text=", endereco)
        self.assertIn("Ol%C3%A1%2C%20Jo%C3%A3o.", endereco)
        self.assertTrue(
            self.backend.abrirWhatsAppListagem(
                vinculo, "Segundo telefone", "11988887777"
            )
        )
        endereco_alternativo = bytes(enderecos[1].toEncoded()).decode("ascii")
        self.assertIn("https://web.whatsapp.com/send?phone=5511988887777&text=", endereco_alternativo)
        self.assertFalse(
            self.backend.abrirWhatsAppListagem(
                vinculo, "Número não cadastrado", "11977776666"
            )
        )
        self.assertFalse(self.backend.abrirWhatsAppListagem(vinculo, "   "))
        self.backend._abrir_url = lambda _endereco: False
        self.assertFalse(self.backend.abrirWhatsAppListagem(vinculo, "Mensagem válida"))
        with self.banco.conexao() as con:
            total = con.execute(
                "SELECT COUNT(*) FROM cobrancas_enviadas WHERE vinculo_id=?", (vinculo,)
            ).fetchone()[0]
        self.assertEqual(total, 0)

    def test_mensagem_whatsapp_padrao_e_personalizada_e_persistida(self):
        cliente = self.banco.salvar_cliente(
            "WA-MENSAGEM", "MARIA DA SILVA", telefone="11999998888"
        )
        listagem = self.banco.criar_listagem("Mensagem WhatsApp", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]

        modelo = "Olá, {nome}! Cadastro de {nome_completo}."
        self.assertTrue(self.backend.salvarMensagemWhatsAppPadrao(modelo))
        self.assertEqual(
            self.backend.prepararWhatsAppListagem(vinculo)["mensagem"],
            "Olá, Maria! Cadastro de MARIA DA SILVA.",
        )

        recarregado = InterfaceBackend(self.banco, config=self.config)
        self.assertEqual(recarregado.mensagemWhatsAppPadrao, modelo)
        recarregado.abrirListagem(listagem)
        self.assertEqual(
            recarregado.prepararWhatsAppListagem(vinculo)["mensagem"],
            "Olá, Maria! Cadastro de MARIA DA SILVA.",
        )
        self.assertFalse(self.backend.salvarMensagemWhatsAppPadrao("   "))
        self.assertFalse(self.backend.salvarMensagemWhatsAppPadrao("x" * 1201))

    def test_whatsapp_bloqueia_telefone_ausente_e_sem_numero(self):
        cliente = self.banco.salvar_cliente("SEM-FONE", "SEM-FONE", telefone="")
        listagem = self.banco.criar_listagem("SEM-FONE", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]
        self.assertEqual(self.backend.prepararWhatsAppListagem(vinculo), {})

        cliente = self.banco.salvar_cliente(
            "SEM-NUMERO-WA", "SEM NUMERO WHATSAPP", telefone="11999998888"
        )
        listagem = self.banco.criar_listagem("Sem número WhatsApp", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.definir_telefone_invalido(vinculo, True)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.prepararWhatsAppListagem(vinculo), {})

    def _cenario_modelos_whatsapp(self):
        cliente = self.banco.salvar_cliente("WA-MODELOS", "ANA & JOÃO", telefone="11999998888")
        vinculos = {}
        for nome, referencia in (("Atual", "2026-08-01"), ("Antiga", "2025-12-01"),
                                 ("SPC", "2026-01-01"), ("Excluída", "2026-02-01"),
                                 ("Arquivada", "2026-03-01"), ("Acordo", "2026-04-01"),
                                 ("Futura", "2026-09-01"), ("Mesma data", "2026-08-01")):
            lista = self.banco.criar_listagem(nome, referencia)
            self.banco.adicionar_cliente_listagem(lista, cliente)
            vinculos[nome] = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.banco.excluir_da_listagem(vinculos["Excluída"], "Pagamento", "")
        self.banco.atualizar_acompanhamento(vinculos["SPC"], "spc")
        self.banco.salvar_negociacao(vinculos["Acordo"], valor_total=200, quantidade=2,
                                   primeiro_vencimento="2026-06-15")
        with self.banco.conexao() as con:
            con.execute("UPDATE listagens SET arquivada=1 WHERE nome_listagem IN ('Arquivada','Acordo')")
            lista = con.execute("SELECT listagem_id FROM listagem_clientes WHERE id=?", (vinculos["Atual"],)).fetchone()[0]
        self.backend.atualizar()
        self.backend.abrirListagem(lista)
        self.backend._abrir_url = lambda url: True
        return cliente, vinculos

    def test_modelo_multiplas_automatico_inclui_todos_os_meses_por_qualquer_listagem(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        self.backend.salvarMensagemWhatsAppPadrao("Modelo individual de {nome}.")
        previa = self.backend.prepararWhatsAppListagem(vinculos["Atual"])
        self.assertEqual(previa["modeloId"], "multiplas")
        nomes = ["Antiga", "SPC", "Acordo", "Atual", "Mesma data", "Futura"]
        self.assertEqual([r["nome_listagem"] for r in previa["listagens"]], nomes)
        texto = previa["mensagem"]
        self.assertIn("dezembro/2025, janeiro/2026, abril/2026, agosto/2026 e setembro/2026", texto)
        self.assertEqual(texto.count("agosto/2026"), 1)
        self.assertEqual(texto.count("01/08/2026"), 2)  # Duas listagens distintas no mesmo mês.
        self.assertIn("15/06/2026", texto)
        self.assertLess(texto.index("Antiga"), texto.index("SPC"))
        for excluida in ("Excluída", "Arquivada"):
            self.assertNotIn(excluida, texto)
        for nome in nomes:
            outra = self.backend.prepararWhatsAppListagem(vinculos[nome])
            self.assertEqual(outra["mensagem"], texto)
            self.assertEqual(outra["modeloId"], "multiplas")
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])

    def test_modelo_multiplas_personalizado_persiste_e_modelo_unico_e_preservado(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        self.backend.salvarMensagemWhatsAppPadrao("Individual: {nome_completo}.")
        original = self.backend.mensagemWhatsAppPadrao
        modelo = "Olá, {nome}. Meses: {meses_pendentes}. Datas: {datas_em_aberto}. Total: {quantidade_listagens}.\n{listagens_abertas}"
        self.assertTrue(self.backend.salvarModeloWhatsApp("multiplas", "Pendências mensais", modelo, False))
        recarregado = InterfaceBackend(self.banco, config=self.config)
        previa = recarregado.prepararWhatsAppListagem(vinculos["Atual"])
        self.assertEqual(previa["modeloId"], "multiplas")
        self.assertIn("Datas: 01/12/2025, 01/01/2026, 01/04/2026, 01/08/2026, 01/09/2026. Total: 6.", previa["mensagem"])
        self.assertEqual(recarregado.mensagemWhatsAppPadrao, original)
        for nome in ("Antiga", "SPC", "Acordo", "Mesma data", "Futura"):
            self.banco.excluir_da_listagem(vinculos[nome], "Pagamento", "")
        unica = recarregado.prepararWhatsAppListagem(vinculos["Atual"])
        self.assertEqual(unica["modeloId"], "padrao")
        self.assertEqual(unica["mensagem"], "Individual: ANA & JOÃO.")
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])

    def test_modelo_multiplas_e_adicionado_sem_substituir_modelos_legados(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        modelos = [{"id": "anteriores", "nome": "Texto que já uso", "texto": "Minha cobrança: {nome}."}]
        self.config.setValue("whatsapp/modelos", json.dumps(modelos))
        self.config.setValue("whatsapp/modelo_padrao", "anteriores")
        self.config.sync()
        recarregado = InterfaceBackend(self.banco, config=self.config)
        self.assertEqual(next(m for m in recarregado.modelosWhatsApp if m["id"] == "anteriores"), modelos[0])
        self.assertEqual(recarregado.modeloWhatsAppPadrao, "anteriores")
        self.assertEqual(recarregado.prepararWhatsAppListagem(vinculos["Antiga"])["modeloId"], "multiplas")
        self.assertEqual(recarregado.prepararWhatsAppListagem(vinculos["Atual"], "anteriores")["mensagem"], "Minha cobrança: Ana.")
        self.assertEqual(json.loads(str(self.config.value("whatsapp/modelos"))), modelos)

    def test_modelos_persistem_campos_e_rejeitam_placeholders_invalidos(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        texto = "{nome_completo} | {codigo} | {cidade} | {listagem} | {referencia} | {vencimento} | {quantidade_anteriores}"
        self.assertTrue(self.backend.salvarModeloWhatsApp("", "Personalizado", texto, True))
        modelo = self.backend.modeloWhatsAppPadrao
        recarregado = InterfaceBackend(self.banco, config=self.config)
        self.assertEqual(recarregado.modeloWhatsAppPadrao, modelo)
        previa = recarregado.prepararWhatsAppListagem(vinculos["Atual"], modelo)
        self.assertEqual(previa["mensagem"], "ANA & JOÃO | WA-MODELOS | não informada | Atual | 01/08/2026 | não informado | 3")
        previa = recarregado.prepararWhatsAppListagem(vinculos["Acordo"], modelo)
        self.assertIn("15/06/2026", previa["mensagem"])
        for invalido in ("{nom}", "{nome.__class__}", "{nome!r}", "{nome:>20}", "{", "{}", "x" * 1201, " "):
            self.assertFalse(recarregado.salvarModeloWhatsApp(modelo, "Personalizado", invalido, True))
        self.assertEqual(recarregado.prepararWhatsAppListagem(vinculos["Atual"], modelo)["mensagem"],
                         self.backend.prepararWhatsAppListagem(vinculos["Atual"], modelo)["mensagem"])
        self.assertFalse(recarregado.salvarModeloWhatsApp("", "Personalizado", "Olá", False))
        self.assertTrue(recarregado.salvarModeloWhatsApp(modelo, "Personalizado", "{{literal}} {nome}", True))
        self.assertEqual(recarregado.prepararWhatsAppListagem(vinculos["Atual"], modelo)["mensagem"], "{literal} Ana")

    def test_mensagens_escolhem_modelo_por_situacao_e_datas_reais(self):
        cliente = self.banco.salvar_cliente("SITUACOES", "MARIA TESTE", telefone="11999998888")
        lista = self.banco.criar_listagem("Situações", "2026-08-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        hoje = date.today()
        ontem = (hoje - timedelta(days=1)).isoformat()
        amanha = (hoje + timedelta(days=1)).isoformat()
        def conferir(situacao):
            previa = self.backend.prepararWhatsAppListagem(vinculo)
            self.assertEqual(previa["situacaoId"], situacao)
            self.assertEqual(previa["modeloId"], self.backend.regrasWhatsApp[situacao])
            return previa
        conferir("cobranca")
        self.banco.atualizar_acompanhamento(vinculo, "cobranca", amanha)
        self.assertIn(self.backend._data_br(amanha), conferir("agendado")["mensagem"])
        self.banco.atualizar_acompanhamento(vinculo, "cobranca", hoje.isoformat())
        conferir("agendado")
        self.banco.atualizar_acompanhamento(vinculo, "cobranca", ontem)
        conferir("agendamento_vencido")
        self.banco.atualizar_acompanhamento(vinculo, "carta_enviada", ontem)
        conferir("carta_enviada")
        self.banco.salvar_negociacao(vinculo, valor_total=100, quantidade=1, primeiro_vencimento=amanha)
        conferir("negociacao")
        with self.banco.conexao() as con:
            con.execute("UPDATE negociacao_parcelas SET vencimento=?", (hoje.isoformat(),))
        conferir("negociacao")  # Vencer hoje não implica atraso.
        with self.banco.conexao() as con:
            con.execute("UPDATE negociacao_parcelas SET vencimento=?", (ontem,))
        self.assertIn(self.backend._data_br(ontem), conferir("negociacao_vencida")["mensagem"])
        with self.banco.conexao() as con:
            con.execute("UPDATE negociacao_parcelas SET status='paga'")
        conferir("negociacao")
        self.banco.atualizar_acompanhamento(vinculo, "spc", ontem)
        conferir("spc")
        outra = self.banco.criar_listagem("Outra situação", "2026-07-01")
        self.banco.adicionar_cliente_listagem(outra, cliente)
        conferir("multiplas")
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])

    def test_regras_mensagens_persistem_sem_perder_modelos_e_rejeitam_ids_invalidos(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        modelos = [dict(m) for m in self.backend.modelosWhatsApp]
        regras = dict(self.backend.regrasWhatsApp, multiplas="padrao", cobranca="anteriores", spc="padrao")
        self.assertTrue(self.backend.salvarRegrasWhatsApp(regras))
        self.config.sync()
        config = QSettings(self.config.fileName(), QSettings.IniFormat)
        outro = InterfaceBackend(self.banco, config=config)
        self.assertEqual(outro.regrasWhatsApp, regras)
        self.assertEqual(outro.modelosWhatsApp, modelos)
        self.assertEqual(outro.prepararWhatsAppListagem(vinculos["SPC"])["modeloId"], "padrao")
        self.assertEqual(outro.prepararWhatsAppListagem(vinculos["SPC"], "multiplas")["modeloId"], "multiplas")
        for invalido in ({}, dict(regras, spc="inexistente"), dict(regras, outra="padrao")):
            self.assertFalse(outro.salvarRegrasWhatsApp(invalido))
        self.assertEqual(outro.regrasWhatsApp, regras)
        self.assertEqual(InterfaceBackend(self.banco, config=config).regrasWhatsApp, regras)

    def test_ultimo_modelo_envio_persiste_por_id_e_preenche_outro_cliente(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        regras = dict(self.backend.regrasWhatsApp)
        inicial = self.backend.prepararUltimaMensagemWhatsAppListagem(vinculos["Atual"])
        self.assertEqual(inicial["modeloId"], "multiplas")
        self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), "multiplas")
        self.assertTrue(self.backend.salvarModeloWhatsApp("", "Meu lembrete", "{nome_completo}: {listagem}", False))
        modelo_id = next(m["id"] for m in self.backend.modelosWhatsApp if m["nome"] == "Meu lembrete")
        self.assertEqual(self.backend.prepararWhatsAppListagem(vinculos["Atual"], modelo_id)["modeloId"], modelo_id)
        self.assertTrue(self.backend.salvarModeloWhatsApp(modelo_id, "Lembrete renomeado", "{nome_completo}: {listagem}", False))
        outro_cliente = self.banco.salvar_cliente("WA-OUTRO", "BEATRIZ SILVA", telefone="11988887777")
        lista = self.banco.criar_listagem("Nova listagem", "2026-10-01")
        self.banco.adicionar_cliente_listagem(lista, outro_cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        outro = InterfaceBackend(self.banco, config=QSettings(self.config.fileName(), QSettings.IniFormat))
        previa = outro.prepararUltimaMensagemWhatsAppListagem(vinculo)
        self.assertEqual(previa["modeloId"], modelo_id)
        self.assertEqual(previa["modelo_nome"], "Lembrete renomeado")
        self.assertEqual(previa["mensagem"], "BEATRIZ SILVA: Nova listagem")
        self.assertEqual(previa["telefone"], "11988887777")
        self.assertEqual(outro.regrasWhatsApp, regras)
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])
        self.assertEqual(self.banco.historico_cobrancas(outro_cliente), [])

    def test_ultimo_modelo_ausente_ou_invalido_usa_regra_da_situacao(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        for salvo in (None, "", "modelo_removido"):
            with self.subTest(salvo=salvo):
                if salvo is None:
                    self.config.remove("whatsapp/ultimo_modelo_envio")
                else:
                    self.config.setValue("whatsapp/ultimo_modelo_envio", salvo)
                previa = self.backend.prepararUltimaMensagemWhatsAppListagem(vinculos["Atual"])
                self.assertEqual(previa["modeloId"], self.backend.regrasWhatsApp["multiplas"])
                self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), previa["modeloId"])

    def test_excluir_modelo_personalizado_atualiza_regras_e_ultima_escolha(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        self.assertTrue(self.backend.salvarModeloWhatsApp("", "Descartável", "Olá, {nome}.", True))
        modelo_id = self.backend.modeloWhatsAppPadrao
        regras = dict(self.backend.regrasWhatsApp, spc=modelo_id, multiplas=modelo_id)
        self.assertTrue(self.backend.salvarRegrasWhatsApp(regras))
        self.backend.prepararWhatsAppListagem(vinculos["Atual"], modelo_id)
        outros = [dict(m) for m in self.backend.modelosWhatsApp if m["id"] != modelo_id]
        self.assertTrue(self.backend.excluirModeloWhatsApp(modelo_id))
        self.assertEqual(self.backend.modelosWhatsApp, outros)
        self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), "")
        self.assertIsNone(self.backend._whatsapp_previa)
        recarregado = InterfaceBackend(self.banco, config=QSettings(self.config.fileName(), QSettings.IniFormat))
        self.assertEqual(recarregado.modelosWhatsApp, outros)
        for situacao, anterior in regras.items():
            self.assertEqual(recarregado.regrasWhatsApp[situacao], "padrao" if anterior == modelo_id else anterior)
        self.assertEqual(recarregado.prepararUltimaMensagemWhatsAppListagem(vinculos["Atual"])["modeloId"], "padrao")

    def test_excluir_modelos_iniciais_nao_recria_ao_reabrir_e_protege_ultimo(self):
        self.assertTrue(self.backend.salvarModeloWhatsApp("", "Único restante", "Meu texto {nome}", False))
        restante = self.backend.modelosWhatsApp[-1]
        for modelo in list(self.backend.modelosWhatsApp[:-1]):
            self.assertTrue(self.backend.excluirModeloWhatsApp(modelo["id"]))
            self.backend = InterfaceBackend(self.banco, config=QSettings(self.config.fileName(), QSettings.IniFormat))
            self.assertNotIn(modelo["id"], {m["id"] for m in self.backend.modelosWhatsApp})
        self.assertEqual(self.backend.modelosWhatsApp, [restante])
        self.assertEqual(set(self.backend.regrasWhatsApp.values()), {restante["id"]})
        salvos = {k: self.backend.config.value(k) for k in self.backend.config.allKeys()}
        for invalido in ("", "inexistente", restante["id"]):
            self.assertFalse(self.backend.excluirModeloWhatsApp(invalido))
        self.assertEqual(self.backend.modelosWhatsApp, [restante])
        self.assertEqual({k: self.backend.config.value(k) for k in self.backend.config.allKeys()}, salvos)

    def test_falha_ao_excluir_modelo_preserva_configuracao_e_previa(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        self.backend.salvarRegrasWhatsApp(dict(self.backend.regrasWhatsApp, cobranca="multiplas"))
        previa = self.backend.prepararWhatsAppListagem(vinculos["Atual"], "multiplas")
        modelos = [dict(m) for m in self.backend.modelosWhatsApp]
        regras = dict(self.backend.regrasWhatsApp)
        salvos = {k: self.config.value(k) for k in self.config.allKeys()}
        with patch.object(self.config, "status", return_value=QSettings.Status.AccessError):
            self.assertFalse(self.backend.excluirModeloWhatsApp("multiplas"))
        self.assertEqual(self.backend.modelosWhatsApp, modelos)
        self.assertEqual(self.backend.regrasWhatsApp, regras)
        self.assertEqual(self.backend._whatsapp_previa, previa)
        self.assertEqual({k: self.config.value(k) for k in self.config.allKeys()}, salvos)
        self.assertEqual(InterfaceBackend(self.banco, config=self.config).modelosWhatsApp, modelos)

    def test_excluir_modelo_preserva_historico_envio_pendente_e_outra_selecao(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        atual = vinculos["Atual"]
        previa = self.backend.prepararWhatsAppListagem(atual, "multiplas")
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"], "11999998888", "multiplas"))
        self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(atual))
        historico = self.banco.historico_cobrancas(cliente)
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"], "11999998888", "multiplas"))
        pendente = dict(self.backend._whatsapp_pendente)
        outra = self.backend.prepararWhatsAppListagem(atual, "padrao")
        self.assertTrue(self.backend.excluirModeloWhatsApp("multiplas"))
        self.assertEqual(self.banco.historico_cobrancas(cliente), historico)
        self.assertEqual(self.backend._whatsapp_pendente, pendente)
        self.assertEqual(self.backend._whatsapp_previa, outra)
        self.assertEqual(self.config.value("whatsapp/ultimo_modelo_envio"), "padrao")
        self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(atual))
        novo = self.banco.historico_cobrancas(cliente)[0]
        self.assertEqual(novo["mensagem"], previa["mensagem"])
        self.assertEqual(novo["modelo_nome"], previa["modelo_nome"])

    def test_falha_na_troca_de_modelo_preserva_ultima_selecao_e_previa(self):
        _, vinculos = self._cenario_modelos_whatsapp()
        anterior = self.backend.prepararWhatsAppListagem(vinculos["Atual"], "padrao")
        salvos = {k: self.config.value(k) for k in self.config.allKeys()}
        with patch.object(self.config, "status", return_value=QSettings.Status.AccessError):
            self.assertEqual(self.backend.prepararWhatsAppListagem(vinculos["Atual"], "multiplas"), {})
        self.assertEqual(self.backend.prepararWhatsAppListagem(vinculos["Atual"], "inexistente"), {})
        self.assertEqual(self.backend.prepararUltimaMensagemWhatsAppListagem(0), {})
        self.assertEqual(self.backend._whatsapp_previa, anterior)
        self.assertEqual({k: self.config.value(k) for k in self.config.allKeys()}, salvos)

    def test_previa_mensagens_e_ficticia_e_nao_modifica_preparacao_ou_historico(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        real = self.backend.prepararWhatsAppListagem(vinculos["Atual"])
        texto = " | ".join("{" + campo + "}" for campo in sorted(self.backend.CAMPOS_WHATSAPP))
        previa = self.backend.previaModeloWhatsApp(texto, "multiplas")
        self.assertTrue(previa["ok"])
        self.assertIn("MARIA EXEMPLO", previa["texto"])
        self.assertIn("julho/2026 e agosto/2026", previa["texto"])
        self.assertEqual(self.backend._whatsapp_previa, real)
        self.assertIsNone(self.backend._whatsapp_pendente)
        for invalido in ("", "{campo_inexistente}", "{nome!r}", "{nome", "x" * 1201):
            self.assertFalse(self.backend.previaModeloWhatsApp(invalido, "cobranca")["ok"])
        self.assertFalse(self.backend.previaModeloWhatsApp("Olá", "inexistente")["ok"])
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])

    def test_configuracao_parcial_preserva_modelos_validos_e_regras_seguras(self):
        validos = {"id": "meu_modelo", "nome": "Meu estilo", "texto": "Olá, {nome}."}
        self.config.setValue("whatsapp/modelos", json.dumps([None, {"id": "erro", "texto": "{x}"}, validos]))
        self.config.setValue("whatsapp/regras_situacao", json.dumps({"spc": "meu_modelo", "multiplas": "ausente"}))
        outro = InterfaceBackend(self.banco, config=self.config)
        self.assertIn(validos, outro.modelosWhatsApp)
        self.assertEqual(outro.regrasWhatsApp["spc"], "meu_modelo")
        self.assertEqual(outro.regrasWhatsApp["multiplas"], "multiplas")
        self.assertTrue(outro.salvarModeloWhatsApp(outro.modeloWhatsAppPadrao, "Padrão revisado", "Texto revisado {nome}", False))
        self.assertEqual(self.config.value("whatsapp/mensagem_padrao"), "Texto revisado {nome}")

    def test_falha_ao_salvar_mensagens_preserva_configuracao_e_modelos(self):
        self.assertTrue(self.backend.salvarMensagemWhatsAppPadrao("Texto anterior {nome}"))
        modelos = [dict(m) for m in self.backend.modelosWhatsApp]
        regras = dict(self.backend.regrasWhatsApp)
        salvos = {k: self.config.value(k) for k in self.config.allKeys()}
        with patch.object(self.config, "status", return_value=QSettings.Status.AccessError):
            self.assertFalse(self.backend.salvarModeloWhatsApp("padrao", "Alterado", "Novo texto", True))
            self.assertFalse(self.backend.salvarRegrasWhatsApp(dict(regras, cobranca="spc")))
        self.assertEqual(self.backend.modelosWhatsApp, modelos)
        self.assertEqual(self.backend.regrasWhatsApp, regras)
        self.assertEqual({k: self.config.value(k) for k in self.config.allKeys()}, salvos)
        self.assertEqual(InterfaceBackend(self.banco, config=self.config).modelosWhatsApp, modelos)

    def test_mudanca_de_agendamento_exige_nova_previa_de_mensagem(self):
        cliente = self.banco.salvar_cliente("AGEND-MSG", "CLIENTE TESTE", telefone="11999998888")
        lista = self.banco.criar_listagem("Agendamento de mensagem", "2026-08-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.banco.atualizar_acompanhamento(vinculo, "cobranca", "2026-09-01")
        previa = self.backend.prepararWhatsAppListagem(vinculo)
        urls = []
        self.backend._abrir_url = lambda url: urls.append(url) or True
        self.banco.atualizar_acompanhamento(vinculo, "cobranca", "2026-09-02")
        self.assertFalse(self.backend.abrirWhatsAppListagem(vinculo, previa["mensagem"], "", previa["modeloId"]))
        self.assertEqual(urls, [])
        nova = self.backend.prepararWhatsAppListagem(vinculo)
        self.assertIn("02/09/2026", nova["mensagem"])
        self.assertTrue(self.backend.abrirWhatsAppListagem(vinculo, nova["mensagem"], "", nova["modeloId"]))
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])
        self.backend.atualizar()
        self.backend.abrirListagem(lista)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "02/09/2026")
        self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(vinculo))
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "Em aguardo")

    def test_whatsapp_chrome_aguarda_abertura_da_aba_e_confirmacao_do_envio(self):
        cliente = self.banco.salvar_cliente("WHATSAPP-CHROME", "CLIENTE TESTE", telefone="11999998888")
        lista = self.banco.criar_listagem("WhatsApp Chrome", "2026-08-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.backend._abrir_url = lambda url: self.fail("O modo Chrome abriu uma nova aba")

        with patch("qml_backend.WhatsAppChrome") as ponte:
            self.assertTrue(self.backend.definirPlataformaWhatsApp("chrome"))
            self.assertEqual(self.config.value("whatsapp/plataforma"), "chrome")
            previa = self.backend.prepararWhatsAppListagem(vinculo)
            abrir = ponte.return_value.abrir
            abrir.side_effect = RuntimeError("Abra o WhatsApp Web no Chrome.")
            self.assertFalse(self.backend.abrirWhatsAppListagem(vinculo, "Olá!", "", previa["modeloId"]))
            self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(vinculo))

            abrir.side_effect = None
            self.assertTrue(self.backend.abrirWhatsAppListagem(vinculo, "Olá!", "", previa["modeloId"]))
            abrir.assert_called_with("https://web.whatsapp.com/send?phone=5511999998888&text=Ol%C3%A1%21")
            self.assertEqual(self.banco.historico_cobrancas(cliente), [])
            self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(vinculo))
            self.assertEqual(len(self.banco.historico_cobrancas(cliente)), 1)

    def test_confirmacao_whatsapp_preserva_snapshot_e_nao_altera_outras_listagens(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        atual = vinculos["Atual"]
        self.banco.marcar_cobranca_enviada(atual)
        legado = self.banco.historico_cobrancas(cliente)[0]
        previa = self.backend.prepararWhatsAppListagem(atual)
        texto = previa["mensagem"] + "\nTexto editado: ação & confirmação ✅"
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(atual))
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, texto, "11999998888", "multiplas"))
        self.assertEqual(len(self.banco.historico_cobrancas(cliente)), 1)
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(vinculos["SPC"]))
        self.backend.abrirListagem(self.banco.contexto_whatsapp(vinculos["SPC"])["listagem_id"])
        self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(atual))
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(atual))
        historico = self.banco.historico_cobrancas(cliente)
        self.assertEqual(len(historico), 2)
        self.assertEqual(historico[1], legado)
        self.assertEqual(historico[0]["mensagem"], texto)
        self.assertEqual(historico[0]["telefone"], "11999998888")
        self.assertEqual(historico[0]["canal"], "whatsapp")
        self.assertEqual(historico[0]["vinculo_id"], atual)
        self.assertEqual(len(json.loads(historico[0]["listagens_contexto"])), 6)
        self.backend.salvarModeloWhatsApp("multiplas", "Renomeado", "Novo texto {nome}", False)
        self.backend.abrirCentralAcoes(atual)
        self.assertEqual(self.backend.centralCobrancas[0]["mensagem"], texto)
        self.assertEqual(self.backend.centralCobrancas[0]["modelo"], "Cobrança de todos os meses em aberto")
        with self.banco.conexao() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM cobrancas_enviadas WHERE vinculo_id<>?", (atual,)).fetchone()[0], 0)
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_cancelamento_falha_e_dados_alterados_nao_criam_cobranca(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        atual = vinculos["Atual"]
        previa = self.backend.prepararWhatsAppListagem(atual)
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"]))
        self.backend.cancelarEnvioWhatsAppListagem()
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(atual))
        self.backend._abrir_url = lambda url: False
        self.assertFalse(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"]))
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(atual))
        self.backend._abrir_url = lambda url: True
        self.banco.excluir_da_listagem(vinculos["Antiga"], "Pagamento", "")
        self.assertFalse(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"]))
        previa = self.backend.prepararWhatsAppListagem(atual)
        self.assertNotIn("Antiga", previa["mensagem"])
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"]))
        self.banco.excluir_da_listagem(atual, "Pagamento", "")
        self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(atual))
        self.assertEqual(self.banco.historico_cobrancas(cliente), [])
        self.assertEqual(self.backend.prepararWhatsAppListagem(atual), {})

    def test_previa_longa_inclui_todas_as_anteriores_sem_truncar(self):
        cliente = self.banco.salvar_cliente("WA-LONGA", "LONGA", telefone="11999998888")
        for ano in range(1980, 2027):
            lista = self.banco.criar_listagem(f"Pendência {ano}", f"{ano}-01-01")
            self.banco.adicionar_cliente_listagem(lista, cliente)
        atual = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        previa = self.backend.prepararWhatsAppListagem(atual)
        self.assertGreater(len(previa["mensagem"]), 1200)
        self.assertEqual(len(previa["listagens"]), 47)
        self.assertIn("Pendência 1980", previa["mensagem"])
        self.assertIn("Pendência 2026", previa["mensagem"])
        from urllib.parse import parse_qs, urlsplit
        urls = []
        self.backend._abrir_url = lambda url: urls.append(url) or True
        self.assertTrue(self.backend.abrirWhatsAppListagem(atual, previa["mensagem"]))
        self.assertEqual(parse_qs(urlsplit(urls[0].toString()).query)["text"][0], previa["mensagem"])
        self.assertFalse(self.backend.abrirWhatsAppListagem(atual, "x" * 20001))
        self.assertEqual(len(urls), 1)

    def test_migracao_historico_whatsapp_preserva_registros_e_cria_backup(self):
        cliente, vinculos = self._cenario_modelos_whatsapp()
        self.banco.marcar_cobranca_enviada(vinculos["Atual"])
        novas = ("canal", "mensagem", "telefone", "modelo_nome", "listagens_contexto", "envio_token")
        with self.banco.conexao() as con:
            con.execute("DROP INDEX idx_cobrancas_envio_token")
            for coluna in novas:
                con.execute(f"ALTER TABLE cobrancas_enviadas DROP COLUMN {coluna}")
            antigas = [r[1] for r in con.execute("PRAGMA table_info(cobrancas_enviadas)")]
            antes = [tuple(r) for r in con.execute("SELECT * FROM cobrancas_enviadas")]
        for _ in range(2):
            migrado = Banco(self.banco.caminho, criar_se_ausente=True)
            with migrado.conexao() as con:
                self.assertEqual([tuple(r) for r in con.execute(f"SELECT {','.join(antigas)} FROM cobrancas_enviadas")], antes)
                self.assertEqual(tuple(con.execute(f"SELECT {','.join(novas)} FROM cobrancas_enviadas").fetchone()), (None,) * 6)
                self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
        backups = list((Path(self.tmp.name) / "manuais").glob("antes_historico_whatsapp_*.db"))
        self.assertEqual(len(backups), 1)

    def test_telefone_invalido_e_marcacao_manual_separada_da_situacao_e_do_cadastro(self):
        cliente = self.banco.salvar_cliente(
            "FONE-MANUAL", "CLIENTE TELEFONE MANUAL", telefone="11999998888"
        )
        listagem = self.banco.criar_listagem("Telefone manual", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]

        self.assertFalse(self.backend.clientesListagem[0]["telefoneInvalido"])
        self.assertFalse(self.backend.clientesListagem[0]["semTelefone"])
        self.assertTrue(self.backend.definirTelefoneInvalidoListagem(vinculo, True))

        registro = self.backend.clientesListagem[0]
        self.assertTrue(registro["telefoneInvalido"])
        self.assertTrue(registro["telefoneInvalidoEm"])
        self.assertEqual(registro["totalCobrancas"], 1)
        self.assertEqual(registro["acompanhamento"], "Em aguardo")
        self.assertEqual(registro["status"], "Em aberto")
        self.assertEqual(registro["ultimoResultado"], "")
        self.assertEqual(self.banco.cliente(cliente)["telefone"], "11999998888")

        with self.banco.conexao() as con:
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM telefones_invalidos "
                    "WHERE vinculo_id=? AND resolvido_em IS NULL",
                    (vinculo,),
                ).fetchone()[0],
                1,
            )

        self.assertTrue(self.backend.definirTelefoneInvalidoListagem(vinculo, False))
        registro = self.backend.clientesListagem[0]
        self.assertFalse(registro["telefoneInvalido"])
        self.assertEqual(registro["totalCobrancas"], 1)
        self.assertEqual(registro["status"], "Em aberto")
        self.assertEqual(registro["ultimoResultado"], "")
        eventos = self.banco.linha_tempo(cliente)
        self.assertTrue(any(
            item["tipo"] == "Contato" and "Sem número" in item["descricao"]
            for item in eventos
        ))
        self.assertTrue(any(item["tipo"] == "Contato restabelecido" for item in eventos))

    def test_excluir_cobranca_sem_numero_tambem_retira_marcacao_ativa(self):
        cliente = self.banco.salvar_cliente("FONE-EXCLUIR", "CLIENTE SEM NUMERO")
        listagem = self.banco.criar_listagem("Excluir Sem número", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.definir_telefone_invalido(vinculo, True)
        cobranca = self.banco.historico_cobrancas(cliente)[0]

        self.assertEqual(cobranca["tipo_registro"], "telefone_invalido")
        self.assertTrue(self.banco.excluir_cobranca(cobranca["id"]))

        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertFalse(registro["telefone_invalido_em"])
        self.assertEqual(registro["total_cobrancas"], 0)

    def test_listagem_exige_data_somente_para_promessa(self):
        cliente = self.banco.salvar_cliente("LIST-DATA", "CLIENTE ACOMPANHAMENTO LISTAGEM")
        listagem = self.banco.criar_listagem("Acompanhamento pela listagem", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        vinculo = self.backend.clientesListagem[0]["vinculoId"]

        self.assertFalse(
            self.backend.salvarAcompanhamentoListagem(
                vinculo, "", "Prometeu pagamento", "Sem data", "100,00"
            )
        )
        self.assertEqual(self.banco.promessas_cliente(cliente), [])

        self.assertTrue(
            self.backend.salvarAcompanhamentoListagem(
                vinculo, "2026-08-20", "Não respondeu", "Sem contato", "999,00"
            )
        )
        self.assertEqual(self.banco.promessas_cliente(cliente), [])
        self.assertEqual(self.backend.clientesListagem[0]["agendadoIso"], "")

        self.assertTrue(
            self.backend.salvarAcompanhamentoListagem(
                vinculo, "2026-08-20", "Prometeu pagamento", "Compromisso confirmado", "100,00"
            )
        )
        promessas = self.banco.promessas_cliente(cliente)
        self.assertEqual(len(promessas), 1)
        self.assertEqual(promessas[0]["data_prometida"], "2026-08-20")

    def test_indicador_whatsapp_conta_clientes_unicos_com_pagamento_nos_tres_dias_seguintes(self):
        hoje = date(2026, 7, 15)
        origem = self.banco.criar_listagem("Listagem cobrada", "2026-06-01")
        destino = self.banco.criar_listagem("Listagem de pagamento", "2026-07-01")

        def registrar_caso(nome, envio, pagamento, *, canal="whatsapp", tipo="cobranca",
                           classificacao="detectado", inicio_periodo=None):
            cliente = self.banco.salvar_cliente(nome, nome)
            self.banco.adicionar_cliente_listagem(origem, cliente)
            self.banco.adicionar_cliente_listagem(destino, cliente)
            with self.banco.conexao() as con:
                vinculos = dict(con.execute("SELECT listagem_id,id FROM listagem_clientes WHERE cliente_id=?",
                                            (cliente,)))
                vinculo_pagamento = vinculos[destino]
                con.execute("""INSERT INTO cobrancas_enviadas
                    (vinculo_id,cliente_id,listagem_id,enviada_em,canal,tipo_registro)
                    VALUES (?,?,?,?,?,?)""", (vinculos[origem], cliente, origem, envio + "T17:00:00", canal, tipo))
                if inicio_periodo:
                    lote = self.banco.criar_importacao(pagamento, nome, _con=con, inicio_periodo=inicio_periodo)
                    periodo = self.banco.periodo_importacao_pagamentos(lote, _con=con)
                    self.banco.registrar_pagamento_detectado(vinculo_pagamento, periodo["detectado_em"],
                                                            _con=con, periodo_id=periodo["id"])
                else:
                    self.banco.registrar_pagamento_detectado(vinculo_pagamento, pagamento, _con=con)
                    con.execute("UPDATE historico_pagamentos SET classificacao=? WHERE vinculo_id=?",
                                (classificacao, vinculo_pagamento))

        self.assertEqual(self.banco.pagamentos_apos_whatsapp(hoje), (0, 0))
        casos = [
            ("primeiro dia", "2026-07-11", "2026-07-12", {}, (1, 1)),
            ("terceiro dia", "2026-07-11", "2026-07-14", {"classificacao": "total"}, (2, 2)),
            ("dia do envio", "2026-07-11", "2026-07-11", {}, (3, 2)),
            ("quarto dia", "2026-07-10", "2026-07-14", {}, (4, 2)),
            ("dia anterior", "2026-07-11", "2026-07-10", {}, (5, 2)),
            ("pagamento descartado", "2026-07-11", "2026-07-12", {"classificacao": "nao_realizado"}, (6, 2)),
            ("registro manual", "2026-07-11", "2026-07-12", {"canal": None}, (6, 2)),
            ("sem número", "2026-07-11", "2026-07-12", {"tipo": "telefone_invalido"}, (6, 2)),
            ("janela aberta", "2026-07-12", "2026-07-13", {}, (6, 2)),
            ("período dentro", "2026-07-11", "2026-07-14", {"inicio_periodo": "2026-07-12"}, (7, 3)),
            ("período sobreposto", "2026-07-11", "2026-07-14", {"inicio_periodo": "2026-07-11"}, (8, 3)),
        ]
        for nome, envio, pagamento, opcoes, esperado in casos:
            with self.subTest(caso=nome):
                registrar_caso(nome, envio, pagamento, **opcoes)
                self.assertEqual(self.banco.pagamentos_apos_whatsapp(hoje), esperado)

        with self.banco.conexao() as con:
            con.execute("""INSERT INTO cobrancas_enviadas
                (vinculo_id,cliente_id,listagem_id,enviada_em,canal)
                SELECT lc.id,lc.cliente_id,lc.listagem_id,'2026-07-10T17:00:00','whatsapp'
                FROM listagem_clientes lc JOIN clientes c ON c.id=lc.cliente_id
                WHERE lc.listagem_id=? AND c.codigo_erp='primeiro dia'""", (destino,))
            con.execute("UPDATE listagens SET arquivada=1 WHERE id=?", (origem,))
        with patch("database.date", wraps=date) as data:
            data.today.return_value = hoje
            self.backend.carregarIndicadores()
        indicadores = self.backend.indicadoresCompletos
        self.assertEqual(indicadores["clientesCobradosWhatsApp"], 8)
        self.assertEqual(indicadores["clientesComPagamentoAposWhatsApp"], 3)
        self.assertEqual(indicadores["percentualPagamentoAposWhatsApp"], 37.5)

    def test_metricas_possuem_contrato_estavel(self):
        esperadas = {"clientesAbertos", "totalClientes", "pagamentosDetectados", "negociacoesAtivas", "cobrancasHoje", "listagens", "atualizadoEm"}
        self.assertEqual(set(self.backend.metricas), esperadas)
        self.assertTrue(all(isinstance(self.backend.metricas[chave], int) for chave in esperadas - {"atualizadoEm"}))

    def test_pesquisa_de_clientes_e_vinculos_nativos(self):
        cliente = self.banco.salvar_cliente("CLI-QML", "CLIENTE PESQUISAVEL", telefone="11999990000", cidade="Cidade Norte")
        listagem = self.banco.criar_listagem("Vínculo QML", "2026-06-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        self.backend.buscarClientes("PESQUISAVEL")
        self.assertEqual(len(self.backend.clientes), 1)
        self.backend.selecionarCliente(cliente)
        self.assertEqual(self.backend.clienteSelecionado["codigo"], "CLI-QML")
        self.assertEqual(self.backend.vinculosCliente[0]["listagem"], "Vínculo QML")

    def test_central_qml_registra_cobranca_contato_promessa_e_edita_cliente(self):
        cliente = self.banco.salvar_cliente("CENTRAL-1", "CLIENTE CENTRAL", telefone="11911112222", cidade="Cidade Central")
        listagem = self.banco.criar_listagem("Central QML", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]

        self.backend.abrirCentralAcoes(vinculo)
        self.assertTrue(self.backend.centralAberta)
        self.assertEqual(self.backend.centralCliente["nome"], "CLIENTE CENTRAL")
        self.backend.registrarCobrancaCentral()
        self.assertEqual(len(self.backend.centralCobrancas), 1)

        self.assertTrue(
            self.backend.salvarAcompanhamentoCentral(
                "2026-07-30", "Prometeu pagamento", "Retorno combinado", "123,45"
            )
        )
        self.assertEqual(self.backend.centralCliente["agendadoPara"], "2026-07-30")
        self.assertEqual(len(self.backend.centralPromessas), 1)
        promessa = self.backend.centralPromessas[0]
        self.backend.atualizarPromessaCentral(promessa["id"], "cumprida")
        self.assertEqual(self.backend.centralPromessas[0]["status"], "cumprida")

        self.backend.salvarCadastroCentral("CENTRAL-1", "CLIENTE CENTRAL EDITADO", "123", "11999990000", "Cidade Exemplo")
        self.assertEqual(self.backend.centralCliente["nome"], "CLIENTE CENTRAL EDITADO")
        self.assertTrue(any(item["tipo"] in {"Cobrança", "Contato", "Promessa", "Cadastro"} for item in self.backend.centralEventos))

    def test_promessa_mais_recente_substitui_anterior_e_preserva_historico(self):
        cliente = self.banco.salvar_cliente("PROM-NOVA", "CLIENTE NOVA PROMESSA")
        lista = self.banco.criar_listagem("Promessas", "2026-07-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.backend.atualizar()
        self.backend.abrirListagem(lista)
        self.backend.abrirCentralAcoes(vinculo)
        for data in ("2026-08-15", "2026-09-20", "2026-08-10", "2026-08-10"):
            with self.subTest(data=data):
                self.assertTrue(self.backend.salvarPromessaCentral(data, "123,45", "Combinado " + data))
                self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"],
                                 self.backend._data_br(data))
                promessas = self.banco.promessas_cliente(cliente)
                self.assertEqual(promessas[0]["data_prometida"], data)
                self.assertEqual(promessas[0]["status"], "aguardando")
                self.assertTrue(all(p["status"] == "substituida" for p in promessas[1:]))
        self.assertEqual(len(promessas), 4)
        self.assertEqual(promessas[-1]["valor"], 123.45)
        self.assertEqual(promessas[-1]["observacao"], "Combinado 2026-08-15")
        self.assertEqual(sum(e["tipo"] == "Promessa" for e in self.backend.centralEventos), 4)
        with self.assertRaisesRegex(ValueError, "substituída"):
            self.banco.atualizar_promessa(promessas[-1]["id"], "aguardando")
        self.backend.atualizarPromessaCentral(promessas[0]["id"], "cumprida")
        self.assertIsNone(self.banco.clientes_da_listagem(lista)[0]["agendado_para"])
        self.assertTrue(all(p["status"] == "substituida" for p in self.banco.promessas_cliente(cliente)[1:]))

    def test_promessas_legadas_sao_preservadas_com_backup_e_migracao_idempotente(self):
        cliente = self.banco.salvar_cliente("PROM-LEG", "CLIENTE PROMESSA LEGADA")
        lista = self.banco.criar_listagem("Promessas antigas", "2026-07-01")
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]["vinculo_id"]
        self.banco.salvar_promessa(vinculo, "2026-08-15", 10, "Antiga")
        self.banco.salvar_promessa(vinculo, "2026-09-20", 20, "Nova")
        with self.banco.conexao() as con:
            con.execute("UPDATE promessas_pagamento SET status='aguardando',encerrada_em=NULL,encerrada_motivo=NULL")
            con.execute("UPDATE listagem_clientes SET agendado_para='2026-08-15'")
        Banco(self.banco.caminho, criar_se_ausente=True)
        promessas = self.banco.promessas_cliente(cliente)
        self.assertEqual([p["status"] for p in promessas], ["aguardando", "substituida"])
        self.assertEqual(self.banco.clientes_da_listagem(lista)[0]["agendado_para"], "2026-09-20")
        backups = list(Path(self.tmp.name).rglob("antes_promessas_substituidas_*.db"))
        self.assertEqual(len(backups), 1)
        from contextlib import closing
        with closing(sqlite3.connect(backups[0])) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM promessas_pagamento WHERE status='aguardando'").fetchone()[0], 2)
        Banco(self.banco.caminho, criar_se_ausente=True)
        self.assertEqual(self.banco.promessas_cliente(cliente), promessas)
        self.assertEqual(len(list(Path(self.tmp.name).rglob("antes_promessas_substituidas_*.db"))), 1)
        with self.banco.conexao() as con:
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_central_permite_incluir_promessa_diretamente(self):
        cliente = self.banco.salvar_cliente("PROM-DIRETA", "CLIENTE PROMESSA DIRETA")
        listagem = self.banco.criar_listagem("Promessa direta", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.abrirCentralAcoes(vinculo)

        self.assertTrue(
            self.backend.salvarPromessaCentral(
                "2026-08-15", "345,67", "Combinado diretamente pela Central"
            )
        )

        self.assertEqual(len(self.backend.centralPromessas), 1)
        promessa = self.backend.centralPromessas[0]
        self.assertEqual(promessa["dataIso"], "2026-08-15")
        self.assertEqual(promessa["valor"], "R$ 345,67")
        self.assertEqual(promessa["status"], "aguardando")
        self.assertEqual(promessa["observacao"], "Combinado diretamente pela Central")
        self.assertEqual(self.backend.centralCliente["agendadoPara"], "2026-08-15")
        self.assertTrue(any(item["tipo"] == "Promessa" for item in self.backend.centralEventos))

        self.assertFalse(self.backend.salvarPromessaCentral("", "", "Sem data"))
        self.assertFalse(self.backend.salvarPromessaCentral("2026-08-16", "-1,00", "Valor inválido"))
        self.assertEqual(len(self.backend.centralPromessas), 1)

    def test_acompanhamento_exige_data_somente_para_promessa(self):
        cliente = self.banco.salvar_cliente("ACOMP-DATA", "CLIENTE ACOMPANHAMENTO")
        listagem = self.banco.criar_listagem("Acompanhamento condicional", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.abrirCentralAcoes(vinculo)

        self.assertFalse(
            self.backend.salvarAcompanhamentoCentral(
                "", "Prometeu pagamento", "Sem data", "100,00"
            )
        )
        self.assertEqual(self.backend.centralPromessas, [])

        self.assertTrue(
            self.backend.salvarAcompanhamentoCentral(
                "2026-08-20", "Não respondeu", "Sem contato", "999,00"
            )
        )
        self.assertEqual(self.backend.centralPromessas, [])
        self.assertEqual(self.backend.centralCliente["agendadoPara"], "")

        self.assertTrue(
            self.backend.salvarAcompanhamentoCentral(
                "2026-08-20", "Prometeu pagamento", "Compromisso confirmado", "100,00"
            )
        )
        self.assertEqual(len(self.backend.centralPromessas), 1)
        self.assertEqual(self.backend.centralCliente["agendadoPara"], "2026-08-20")

    def test_central_qml_abre_cliente_excluido_da_listagem(self):
        cliente = self.banco.salvar_cliente("CENTRAL-EXC", "CLIENTE EXCLUÍDO")
        listagem = self.banco.criar_listagem("Central excluídos", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.excluir_da_listagem(vinculo, "Outro", "Teste da Central")

        self.backend.abrirCentralAcoes(vinculo)

        self.assertTrue(self.backend.centralAberta)
        self.assertEqual(self.backend.centralCliente["vinculoId"], vinculo)
        self.assertEqual(self.backend.centralCliente["nome"], "CLIENTE EXCLUÍDO")
        self.assertEqual(self.backend.centralCliente["status"], "excluido")

    def test_central_exclui_cliente_de_todas_as_listagens_sem_apagar_historico(self):
        cliente = self.banco.salvar_cliente("CENTRAL-DEL", "CLIENTE EXCLUIR")
        listagem_spc = self.banco.criar_listagem("Excluir SPC", "2026-07-02")
        listagem_negociacao = self.banco.criar_listagem("Excluir Negociação", "2026-06-02")
        self.banco.adicionar_cliente_listagem(listagem_spc, cliente)
        self.banco.adicionar_cliente_listagem(listagem_negociacao, cliente)
        vinculo_spc = self.banco.clientes_da_listagem(listagem_spc)[0]["vinculo_id"]
        vinculo_negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]["vinculo_id"]
        self.banco.registrar_spc(vinculo_spc, "2026-07-10")
        self.banco.salvar_negociacao(vinculo_negociacao, 200, 100, 2, "", "", "2026-07-15", "2026-07-01")
        self.banco.marcar_cobranca_enviada(vinculo_spc)
        self.backend.abrirCentralAcoes(vinculo_spc)
        self.backend.prepararExclusaoClienteCentral()
        self.assertEqual(self.backend.centralResumoExclusao["totalListagens"], 2)
        self.assertEqual([item["nome"] for item in self.backend.centralResumoExclusao["listagens"]],
                         ["Excluir SPC", "Excluir Negociação"])
        self.assertTrue(self.backend.centralResumoExclusao["emSpc"])
        self.assertTrue(self.backend.centralResumoExclusao["sugerirRetiradaSpc"])
        self.assertTrue(self.backend.centralResumoExclusao["emNegociacao"])

        self.backend.excluirClienteCentral()

        self.assertIsNotNone(self.banco.cliente(cliente))
        vinculos = self.banco.vinculos_cliente_para_central(cliente)
        self.assertEqual({item["status"] for item in vinculos}, {"excluido"})
        self.assertEqual({item["etapa_cobranca"] for item in vinculos}, {"spc", "negociacao"})
        self.assertEqual(len(self.banco.historico_cobrancas(cliente)), 1)
        self.assertEqual(len(self.banco.parcelas_negociacao(vinculo_negociacao)), 2)
        self.assertEqual(
            [item["vinculo_id"] for item in self.banco.painel_acompanhamento("spc")],
            [vinculo_spc],
        )
        self.assertEqual(
            [item["vinculo_id"] for item in self.banco.painel_acompanhamento("negociacao")],
            [vinculo_negociacao],
        )
        self.assertFalse(self.backend.centralAberta)

    def test_exclusao_da_listagem_preserva_carta_spc_negociacao_e_permite_restaurar(self):
        configuracoes = [
            ("PRES-CARTA", "Carta preservada", "carta_enviada"),
            ("PRES-SPC", "SPC preservado", "spc"),
            ("PRES-NEG", "Negociação preservada", "negociacao"),
        ]
        vinculos = {}
        for indice, (codigo, nome_listagem, etapa) in enumerate(configuracoes, start=1):
            cliente = self.banco.salvar_cliente(codigo, f"CLIENTE {etapa.upper()}")
            listagem = self.banco.criar_listagem(nome_listagem, f"2026-0{indice + 4}-15")
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
            vinculos[etapa] = vinculo
            if etapa == "carta_enviada":
                self.banco.registrar_carta(vinculo, "2026-07-01")
            elif etapa == "spc":
                self.banco.registrar_spc(vinculo, "2026-07-02")
            else:
                self.banco.salvar_negociacao(
                    vinculo, 300, 100, 3, "", "", "2026-08-10", "2026-07-03"
                )
            self.assertTrue(self.banco.excluir_da_listagem(vinculo, "Outro", "Exclusão mensal"))

        for etapa, vinculo in vinculos.items():
            registros = self.banco.painel_acompanhamento(etapa)
            registro = next(item for item in registros if item["vinculo_id"] == vinculo)
            self.assertEqual(registro["status"], "excluido")
            self.assertEqual(registro["etapa_cobranca"], etapa)

        self.backend.carregarEtapaOperacional("cartas")
        carta = next(item for item in self.backend.operacionalRegistros
                     if item["vinculoId"] == vinculos["carta_enviada"])
        self.assertEqual(carta["statusCodigo"], "excluido")
        self.assertEqual(carta["statusListagem"], "Excluído")
        self.assertTrue(self.backend.restaurarClienteOperacional(vinculos["carta_enviada"]))

        restaurado = next(item for item in self.banco.painel_acompanhamento("carta_enviada")
                          if item["vinculo_id"] == vinculos["carta_enviada"])
        self.assertEqual(restaurado["status"], "em_aberto")
        self.assertEqual(restaurado["etapa_cobranca"], "carta_enviada")

    def test_pagamento_total_nao_remove_carta_e_excluido_especial_continua_analisavel(self):
        cliente = self.banco.salvar_cliente("PRES-PAG-CARTA", "CLIENTE CARTA E PAGAMENTO")
        listagem = self.banco.criar_listagem("Carta com pagamento", "2026-07-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_carta(vinculo, "2026-07-20")
        self.banco.registrar_pagamento_detectado(vinculo, "2026-07-21")
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo)

        self.assertTrue(self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "total"))
        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual((registro["status"], registro["etapa_cobranca"]),
                         ("em_aberto", "carta_enviada"))

        self.banco.excluir_da_listagem(vinculo, "Outro", "Exclusão posterior")
        self.banco.registrar_pagamento_detectado(vinculo, "2026-07-22")
        pagamento_excluido = next(item for item in self.banco.pagamentos_pendentes()
                                  if item["vinculo_id"] == vinculo)
        self.assertTrue(self.banco.classificar_pagamento_central(
            pagamento_excluido["pagamento_id"], "parcial"
        ))
        self.assertEqual(self.banco.clientes_da_listagem(listagem)[0]["status"], "excluido")
        self.assertEqual(
            [item["vinculo_id"] for item in self.banco.painel_acompanhamento("carta_enviada")],
            [vinculo],
        )

    def test_carta_spc_negociacao_e_parcelas_sao_operados_pela_central_qml(self):
        cliente = self.banco.salvar_cliente("OPER-1", "CLIENTE OPERACIONAL")
        listagem = self.banco.criar_listagem("Operações QML", "2025-01-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.abrirCentralAcoes(vinculo)

        self.backend.registrarCartaCentral("2026-07-01", 25)
        self.assertEqual(self.backend.centralCliente["etapa"], "carta_enviada")
        self.assertEqual(self.backend.centralCliente["prazoSpc"], "2026-07-26")
        self.backend.registrarSpcCentral("2026-07-10")
        self.assertEqual(self.backend.centralCliente["etapa"], "spc")
        self.backend.definirInicioAtrasoCentral("2025-01-15")
        self.assertEqual(self.backend.centralCliente["atrasoInicio"], "2025-01-01")

        self.backend.salvarNegociacaoCentral("300,00", 2, "2026-08-05", "2026-07-18")
        self.assertEqual(self.backend.centralCliente["etapa"], "negociacao")
        self.assertEqual(len(self.backend.centralParcelas), 2)
        primeira = self.backend.centralParcelas[0]
        self.backend.pagarParcelaCentral(primeira["id"], "2026-08-04")
        self.assertEqual(self.backend.centralParcelas[0]["status"], "paga")
        self.backend.reabrirParcelaCentral(primeira["id"])
        self.assertEqual(self.backend.centralParcelas[0]["status"], "aberta")

        self.backend.salvarParcelaCentral(0, 3, "75,50", "2026-10-05", "2026-07-18")
        self.assertEqual(len(self.backend.centralParcelas), 3)
        terceira = next(item for item in self.backend.centralParcelas if item["numero"] == 3)
        self.backend.salvarParcelaCentral(terceira["id"], 3, "80,00", "2026-10-06", "2026-07-18")
        self.assertEqual(next(item for item in self.backend.centralParcelas if item["numero"] == 3)["valorNumero"], 80.0)
        self.backend.excluirParcelaCentral(terceira["id"])
        self.assertEqual(len(self.backend.centralParcelas), 2)

    def test_validacoes_rejeitam_datas_e_valores_invalidos_sem_persistir(self):
        cliente = self.banco.salvar_cliente("VALID-1", "CLIENTE VALIDADO")
        listagem = self.banco.criar_listagem("Validações", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.abrirCentralAcoes(vinculo)

        self.assertFalse(self.backend.registrarCartaCentral("", 25))
        self.assertFalse(self.backend.registrarSpcCentral("2026-02-30"))
        self.assertFalse(self.backend.salvarPromessaCentral("2026-09-10", "NaN", ""))
        self.assertFalse(
            self.backend.salvarNegociacaoCentral("Infinity", 2, "2026-09-10", "2026-08-24")
        )
        self.assertFalse(
            self.backend.salvarNegociacaoCentral("200,00", 2, "", "2026-08-24")
        )

        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual(registro["etapa_cobranca"], "cobranca")
        self.assertIsNone(registro["carta_enviada_em"])
        self.assertIsNone(registro["spc_incluido_em"])
        self.assertEqual(self.banco.promessas_cliente(cliente), [])
        self.assertIsNone(self.banco.negociacao(vinculo))
        self.assertEqual(self.backend._numero_monetario("1.000"), 1000.0)

    def test_reabertura_de_parcela_registra_remocao_do_pagamento_no_historico(self):
        cliente = self.banco.salvar_cliente("NEG-AUDIT", "CLIENTE AUDITORIA")
        listagem = self.banco.criar_listagem("Auditoria de parcela", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo, 100, 100, 1, "", "", "2026-09-10", "2026-08-24"
        )
        parcela = self.banco.parcelas_negociacao(vinculo)[0]
        self.banco.atualizar_pagamento_parcela(parcela["id"], "2026-09-05")

        self.banco.restaurar_negociacao(vinculo)
        self.assertTrue(self.banco.marcar_parcela_paga(parcela["id"], False))

        with self.banco.conexao() as con:
            evento = con.execute(
                """SELECT tipo,descricao FROM eventos_cliente
                   WHERE vinculo_id=? ORDER BY id DESC LIMIT 1""",
                (vinculo,),
            ).fetchone()
        self.assertEqual(evento["tipo"], "Parcela")
        self.assertIn("pagamento de 05/09/2026 removido", evento["descricao"])

    def test_registros_operacionais_expoem_chaves_cronologicas_para_ordenacao(self):
        cliente = self.banco.salvar_cliente("SORT-ISO", "CLIENTE ORDEM CRONOLÓGICA")
        listagem = self.banco.criar_listagem("Ordenação cronológica", "2025-12-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_carta(vinculo, "2026-01-20", 25)

        self.backend.carregarEtapaOperacional("cartas")

        registro = self.backend.operacionalRegistros[0]
        self.assertEqual(registro["referencia"], "15/12/2025")
        self.assertEqual(registro["referenciaIso"], "2025-12-15")
        self.assertEqual(registro["detalhe1"], "20/01/2026")
        self.assertEqual(registro["detalhe1Ordem"], "2026-01-20")
        self.assertEqual(registro["detalhe2Ordem"], "2026-02-14")

    def test_parcelas_da_central_ficam_separadas_por_cliente(self):
        cliente_a = self.banco.salvar_cliente("NEG-A", "CLIENTE NEGOCIAÇÃO A")
        cliente_b = self.banco.salvar_cliente("NEG-B", "CLIENTE NEGOCIAÇÃO B")
        listagem = self.banco.criar_listagem("Controle por cliente", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente_a)
        self.banco.adicionar_cliente_listagem(listagem, cliente_b)
        vinculos = {item["codigo_erp"]: item["vinculo_id"] for item in self.banco.clientes_da_listagem(listagem)}
        self.banco.salvar_negociacao(vinculos["NEG-A"], 300, 100, 3, "", "", "2026-08-10", "2026-07-18")
        self.banco.salvar_negociacao(vinculos["NEG-B"], 400, 200, 2, "", "", "2026-08-15", "2026-07-18")

        self.backend.abrirCentralAcoes(vinculos["NEG-A"])
        self.assertEqual(self.backend.centralCliente["nome"], "CLIENTE NEGOCIAÇÃO A")
        self.assertEqual(len(self.backend.centralParcelas), 3)
        primeira_a = self.backend.centralParcelas[0]
        self.backend.pagarParcelaCentral(primeira_a["id"], "2026-08-08")
        self.assertEqual(self.backend.centralParcelas[0]["pagamentoIso"], "2026-08-08")

        self.backend.abrirCentralAcoes(vinculos["NEG-B"])
        self.assertEqual(self.backend.centralCliente["nome"], "CLIENTE NEGOCIAÇÃO B")
        self.assertEqual(len(self.backend.centralParcelas), 2)
        self.assertTrue(all(item["status"] == "aberta" for item in self.backend.centralParcelas))

        self.backend.abrirCentralAcoes(vinculos["NEG-A"])
        self.assertEqual(len(self.backend.centralParcelas), 3)
        self.assertEqual(self.backend.centralParcelas[0]["pagamentoIso"], "2026-08-08")

    def test_parcela_manual_e_exibida_em_ordem_de_vencimento(self):
        cliente = self.banco.salvar_cliente("NEG-ORDEM", "CLIENTE ORDEM PARCELAS")
        listagem = self.banco.criar_listagem("Ordem das parcelas", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]

        self.backend.abrirCentralAcoes(vinculo)
        self.backend.salvarNegociacaoCentral("300,00", 2, "2026-08-05", "2026-07-18")
        self.backend.salvarParcelaCentral(0, 3, "100,00", "2026-07-05", "2026-07-18")

        self.assertEqual(
            [item["vencimentoIso"] for item in self.backend.centralParcelas],
            ["2026-07-05", "2026-08-05", "2026-09-05"],
        )
        self.assertEqual([item["numero"] for item in self.backend.centralParcelas], [3, 1, 2])

    def test_ajuste_de_negociacao_preserva_parcela_paga_e_redistribui_saldo(self):
        cliente = self.banco.salvar_cliente("NEG-PAGA", "CLIENTE PARCELA PAGA")
        listagem = self.banco.criar_listagem("Parcela paga preservada", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo, 100, 50, 2, "", "", "2026-09-10", "2026-08-01"
        )
        primeira = self.banco.parcelas_negociacao(vinculo)[0]
        self.banco.atualizar_pagamento_parcela(primeira["id"], "2026-09-05")

        resultado = self.banco.salvar_negociacao(
            vinculo, 120, 60, 2, "", "", "2026-10-10", "2026-08-02"
        )
        parcelas = {item["numero"]:item for item in self.banco.parcelas_negociacao(vinculo)}
        self.assertEqual(resultado["parcelas_pagas_preservadas"], 1)
        self.assertEqual(
            (parcelas[1]["valor"], parcelas[1]["vencimento"], parcelas[1]["pagamento_em"]),
            (50.0, "2026-09-10", "2026-09-05"),
        )
        self.assertEqual((parcelas[2]["valor"], parcelas[2]["vencimento"]),
                         (70.0, "2026-11-10"))
        self.assertEqual(self.banco.negociacao(vinculo)["valor_total"], 120.0)

    def test_falha_ao_editar_parcela_nao_altera_data_da_negociacao(self):
        cliente = self.banco.salvar_cliente("NEG-ATOM", "CLIENTE NEGOCIAÇÃO ATÔMICA")
        listagem = self.banco.criar_listagem("Negociação atômica", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo, 100, 50, 2, "", "", "2026-09-10", "2026-08-01"
        )
        parcelas = self.banco.parcelas_negociacao(vinculo)
        self.backend.abrirCentralAcoes(vinculo)
        self.backend.salvarParcelaCentral(
            parcelas[1]["id"], 1, "55,00", "2026-10-10", "2026-08-15"
        )

        self.assertEqual(self.banco.negociacao(vinculo)["data_negociacao"], "2026-08-01")
        self.assertEqual(self.banco.parcelas_negociacao(vinculo)[1]["numero"], 2)

    def test_parcela_paga_precisa_ser_reaberta_antes_da_exclusao(self):
        cliente = self.banco.salvar_cliente("NEG-DEL-PAGA", "CLIENTE PAGAMENTO PRESERVADO")
        listagem = self.banco.criar_listagem("Excluir paga", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo, 100, 100, 1, "", "", "2026-09-10", "2026-08-01"
        )
        parcela = self.banco.parcelas_negociacao(vinculo)[0]
        self.banco.atualizar_pagamento_parcela(parcela["id"], "2026-09-05")

        self.banco.restaurar_negociacao(vinculo)
        with self.assertRaisesRegex(ValueError, "Reabra a parcela"):
            self.banco.excluir_parcela_negociacao(parcela["id"])
        self.assertEqual(self.banco.parcelas_negociacao(vinculo)[0]["status"], "paga")

    def test_negociacoes_monitoram_parcelas_vencidas_e_atualizam_ao_pagar(self):
        cliente = self.banco.salvar_cliente("NEG-MON", "CLIENTE COM PARCELA VENCIDA")
        listagem = self.banco.criar_listagem("Monitor de negociações", date.today().isoformat())
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo, 200, 100, 2, "", "", date.today().isoformat(), date.today().isoformat()
        )

        self.backend.carregarEtapaOperacional("negociacoes")
        registro = self.backend.operacionalRegistros[0]
        self.assertEqual(self.backend.operacionalMetricas["parcelasVencidasAbertas"], 1)
        self.assertTrue(registro["parcelaVencidaEmAberto"])
        self.assertEqual(registro["parcelasVencidasAbertas"], 1)

        self.backend.abrirCentralAcoes(vinculo)
        parcela_vencida = next(
            item for item in self.backend.centralParcelas
            if item["vencimentoIso"] == date.today().isoformat()
        )
        self.backend.pagarParcelaCentral(parcela_vencida["id"], date.today().isoformat())

        self.assertEqual(self.backend.operacionalMetricas["parcelasVencidasAbertas"], 0)
        self.assertFalse(self.backend.operacionalRegistros[0]["parcelaVencidaEmAberto"])

    def test_contador_de_clientes_cadastrados_independe_da_pesquisa(self):
        self.banco.salvar_cliente("TOTAL-1", "CLIENTE TOTAL UM")
        self.banco.salvar_cliente("TOTAL-2", "CLIENTE TOTAL DOIS")
        self.backend.atualizar()
        self.backend.buscarClientes("sem correspondencia")

        self.assertEqual(self.backend.clientes, [])
        self.assertEqual(self.backend.metricas["totalClientes"], 2)

    def test_paginas_operacionais_indicadores_e_atualizacoes_tem_dados_nativos(self):
        cliente = self.banco.salvar_cliente("PAGES-1", "CLIENTE DAS PAGINAS", cidade="Cidade Sul")
        listagem = self.banco.criar_listagem("Páginas QML", "2026-06-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]

        self.banco.registrar_carta(vinculo, date.today().isoformat(), 25)
        self.backend.carregarEtapaOperacional("cartas")
        self.assertEqual(self.backend.operacionalChave, "cartas")
        self.assertEqual(len(self.backend.operacionalRegistros), 1)
        self.banco.salvar_negociacao(vinculo, 200, 100, 2, "", "", "2026-08-01", date.today().isoformat())
        self.backend.carregarEtapaOperacional("negociacoes")
        self.assertEqual(self.backend.operacionalRegistros[0]["detalhe2"], "R$ 200,00")
        self.banco.registrar_spc(vinculo, date.today().isoformat())
        self.backend.carregarEtapaOperacional("spc")
        self.assertEqual(len(self.backend.operacionalRegistros), 1)

        self.banco.marcar_cobranca_enviada(vinculo)
        primeira = self.banco.parcelas_negociacao(vinculo)[0]
        self.banco.atualizar_pagamento_parcela(primeira["id"], date.today().isoformat())
        self.backend.carregarIndicadores()
        self.assertIn("valorPagoMes", self.backend.indicadoresCompletos)
        self.assertTrue(any(item["id"] == listagem for item in self.backend.indicadoresListagens))
        self.backend.carregarAtualizacoes(date.today().isoformat())
        self.assertEqual(self.backend.atualizacoesData, date.today().isoformat())
        self.assertGreater(self.backend.atualizacoesMetricas["total"], 0)
        self.assertTrue(any(item["tipo"] == "Cobrança" for item in self.backend.atualizacoesRegistros))

    def test_central_pagamentos_nativa_classifica_e_atualiza(self):
        cliente = self.banco.salvar_cliente("PAG-QML", "CLIENTE COM PAGAMENTO")
        listagem = self.banco.criar_listagem("Pagamentos QML", "2026-05-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo, "2026-07-10"))
        self.backend.atualizarPagamentos()
        self.assertEqual(len(self.backend.pagamentosPendentes), 1)
        pagamento = self.backend.pagamentosPendentes[0]
        self.backend.classificarPagamento(pagamento["pagamentoId"], "parcial")
        self.assertEqual(self.backend.pagamentosPendentes, [])
        self.assertEqual(self.banco.clientes_da_listagem(listagem)[0]["status"], "em_aberto")

    def test_pagamentos_do_mesmo_cliente_sao_exibidos_da_listagem_mais_antiga(self):
        cliente = self.banco.salvar_cliente("PAG-CRONO", "CLIENTE EM VARIAS LISTAGENS")
        referencias = ("2026-07-15", "2026-05-15", "2026-06-15")
        vinculos_por_referencia = {}
        for referencia in referencias:
            listagem = self.banco.criar_listagem(f"Listagem {referencia}", referencia)
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculos_por_referencia[referencia] = self.banco.clientes_da_listagem(listagem)[0][
                "vinculo_id"
            ]

        for referencia in reversed(referencias):
            self.banco.registrar_pagamento_detectado(
                vinculos_por_referencia[referencia], "2026-08-20"
            )

        pendentes = [
            item for item in self.banco.pagamentos_pendentes()
            if item["cliente_id"] == cliente
        ]
        self.assertEqual(
            [item["data_referencia"] for item in pendentes],
            ["2026-05-15", "2026-06-15", "2026-07-15"],
        )

        self.backend.atualizarPagamentos()
        convertidos = [
            item for item in self.backend.pagamentosPendentes
            if item["codigo"] == "PAG-CRONO"
        ]
        self.assertEqual(
            [item["referenciaIso"] for item in convertidos],
            ["2026-05-15", "2026-06-15", "2026-07-15"],
        )

    def test_pagamento_classificado_pode_ser_corrigido_e_fica_auditado(self):
        cliente = self.banco.salvar_cliente("PAG-CORR", "CLIENTE PAGAMENTO CORRIGIVEL")
        listagem = self.banco.criar_listagem("Pagamento corrigível", "2026-05-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo, "2026-07-10"))
        self.backend.atualizar()
        self.backend.abrirListagem(listagem)
        self.backend.atualizarPagamentos()
        pagamento_id = self.backend.pagamentosPendentes[0]["pagamentoId"]

        self.backend.classificarPagamento(pagamento_id, "parcial")
        self.assertEqual(self.backend.pagamentosClassificados[0]["classificacao"], "parcial")
        self.backend.reclassificarPagamento(pagamento_id, "total")
        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual((registro["status"], registro["motivo_exclusao"]),
                         ("excluido", "Pagamento"))
        self.assertEqual(registro["origem_exclusao"], "controle_pagamento")
        self.assertEqual(self.backend.clientesListagem[0]["dataExclusaoIso"], registro["data_exclusao"])
        self.assertEqual(self.backend.clientesListagem[0]["status"], "Excluído")

        self.backend.reclassificarPagamento(pagamento_id, "parcial")
        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual(registro["status"], "em_aberto")
        self.assertIsNone(registro["motivo_exclusao"])
        self.assertIsNone(registro["origem_exclusao"])
        self.assertIsNone(registro["data_exclusao"])
        self.assertEqual(self.backend.clientesListagem[0]["status"], "Em aberto")
        self.assertEqual(self.backend.pagamentosClassificados[0]["classificacao"], "parcial")
        with self.banco.conexao() as con:
            auditoria = con.execute("""SELECT classificacao_anterior,classificacao_nova
                FROM historico_reclassificacoes_pagamento WHERE pagamento_id=? ORDER BY id""",
                (pagamento_id,)).fetchall()
        self.assertEqual([tuple(item) for item in auditoria],
                         [("parcial", "total"), ("total", "parcial")])

    def test_classificados_expiram_em_dois_dias_sem_perder_auditoria_manual(self):
        listagem = self.banco.criar_listagem("Prazo de classificados", date.today().isoformat())
        ids = []
        for indice in range(2):
            cliente = self.banco.salvar_cliente(
                f"PRAZO-{indice}", f"CLIENTE PRAZO {indice}"
            )
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = next(
                item["vinculo_id"] for item in self.banco.clientes_da_listagem(listagem)
                if item["cliente_id"] == cliente
            )
            self.banco.registrar_pagamento_detectado(vinculo, date.today().isoformat())
            pagamento_id = next(
                item["pagamento_id"] for item in self.banco.pagamentos_pendentes()
                if item["vinculo_id"] == vinculo
            )
            self.banco.classificar_pagamento_central(pagamento_id, "parcial")
            ids.append((cliente, pagamento_id))

        recente = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        expirado = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
        with self.banco.conexao() as con:
            con.execute(
                "UPDATE historico_pagamentos SET analisado_em=? WHERE id=?",
                (recente, ids[0][1]),
            )
            con.execute(
                "UPDATE historico_pagamentos SET analisado_em=? WHERE id=?",
                (expirado, ids[1][1]),
            )

        classificados = self.banco.pagamentos_classificados()
        self.assertEqual([item["pagamento_id"] for item in classificados], [ids[0][1]])
        self.assertTrue(self.banco.reclassificar_pagamento_central(ids[0][1], "total"))
        with self.assertRaisesRegex(ValueError, "prazo de 2 dias corridos"):
            self.banco.reclassificar_pagamento_central(ids[1][1], "total")

        self.backend.atualizarPagamentos()
        self.assertEqual([item["pagamentoId"] for item in self.backend.pagamentosClassificados],
                         [ids[0][1]])
        self.assertTrue(self.backend.pagamentosClassificados[0]["alteracaoManual"])
        self.assertTrue(self.backend.pagamentosClassificados[0]["ajusteAte"])
        eventos = self.banco.linha_tempo(ids[0][0])
        correcoes = [item for item in eventos if item["tipo"] == "Correção manual"]
        self.assertEqual(len(correcoes), 1)
        self.assertIn("alterada manualmente", correcoes[0]["descricao"])

    def test_correcao_de_total_para_parcial_preserva_negociacao_e_parcelas(self):
        cliente = self.banco.salvar_cliente("PAG-CORR-NEG", "CLIENTE CORRECAO NEGOCIACAO")
        listagem_negociacao = self.banco.criar_listagem("Negociação da correção", "2026-05-15")
        listagem_mensal = self.banco.criar_listagem("Mensal da correção", "2026-07-15")
        self.banco.adicionar_cliente_listagem(listagem_negociacao, cliente)
        self.banco.adicionar_cliente_listagem(listagem_mensal, cliente)
        vinculo_negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]["vinculo_id"]
        vinculo_mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]["vinculo_id"]
        self.banco.salvar_negociacao(vinculo_negociacao, 400, 100, 4, "", "", "2026-07-15", "2026-05-15")
        self.banco.registrar_pagamento_detectado(vinculo_negociacao, "2026-07-18")
        self.banco.registrar_pagamento_detectado(vinculo_mensal, "2026-07-18")
        pagamento_id = next(item["pagamento_id"] for item in self.banco.pagamentos_pendentes()
                            if item["vinculo_id"] == vinculo_mensal)
        self.banco.classificar_pagamento_central(pagamento_id, "total")

        representante = self.banco.pagamentos_classificados()[0]["pagamento_id"]
        self.assertTrue(self.banco.reclassificar_pagamento_central(representante, "parcial"))
        negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]
        mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]
        self.assertEqual((negociacao["status"], negociacao["etapa_cobranca"]),
                         ("em_aberto", "negociacao"))
        self.assertEqual(mensal["status"], "em_aberto")
        self.assertTrue(all(item["status"] == "aberta"
                            for item in self.banco.parcelas_negociacao(vinculo_negociacao)))

    def test_listagem_identifica_pagamento_parcial_historico_no_mes_correto(self):
        cliente = self.banco.salvar_cliente("PARCIAL-MES", "CLIENTE PARCIAL DO MES")
        listagem_junho = self.banco.criar_listagem("Junho parcial", "2026-06-01")
        listagem_julho = self.banco.criar_listagem("Julho parcial", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem_junho, cliente)
        self.banco.adicionar_cliente_listagem(listagem_julho, cliente)
        vinculo_junho = self.banco.clientes_da_listagem(listagem_junho)[0]["vinculo_id"]

        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo_junho, "2026-06-20"))
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo_junho)
        self.assertTrue(self.banco.classificar_pagamento_central(
            pagamento["pagamento_id"], "parcial"))

        self.backend.atualizar()
        self.backend.abrirListagem(listagem_junho)
        self.assertTrue(self.backend.clientesListagem[0]["pagamentoParcial"])
        self.backend.abrirListagem(listagem_julho)
        self.assertFalse(self.backend.clientesListagem[0]["pagamentoParcial"])

    def test_pagamentos_classificam_conta_aberta_pelo_mes_atual_da_analise(self):
        hoje = date.today()
        mes_anterior = date(hoje.year - 1, 12, 15) if hoje.month == 1 else date(hoje.year, hoje.month - 1, 15)
        mes_futuro = date(hoje.year + 1, 1, 15) if hoje.month == 12 else date(hoje.year, hoje.month + 1, 15)
        referencias = {
            "CLIENTE MES ATUAL": (hoje.replace(day=15), "mes_atual"),
            "CLIENTE MES ANTERIOR": (mes_anterior, "mes_anterior"),
            "CLIENTE MES FUTURO": (mes_futuro, "mes_futuro"),
        }

        for indice, (nome, (referencia, _)) in enumerate(referencias.items(), start=1):
            cliente = self.banco.salvar_cliente(f"COMP-{indice}", nome)
            listagem = self.banco.criar_listagem(f"Competência {indice}", referencia.isoformat())
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
            self.banco.registrar_pagamento_detectado(vinculo, hoje.isoformat())

        self.backend.atualizarPagamentos()

        pagamentos = {item["nome"]: item for item in self.backend.pagamentosPendentes}
        for nome, (_, competencia) in referencias.items():
            self.assertEqual(pagamentos[nome]["competenciaAberta"], competencia)
        self.assertEqual(
            pagamentos["CLIENTE MES ATUAL"]["competenciaDescricao"],
            "Conta em aberto no mês atual",
        )
        self.assertEqual(
            pagamentos["CLIENTE MES ANTERIOR"]["competenciaDescricao"],
            "Conta em aberto de mês anterior",
        )

    def test_excluir_importacao_recupera_deteccao_anterior_ainda_valida(self):
        cliente = self.banco.salvar_cliente("PAG-FALLBACK", "CLIENTE COM DOIS PAGAMENTOS")
        listagem = self.banco.criar_listagem("Fallback de pagamentos", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]

        importacao_antiga = self.banco.criar_importacao("2026-07-10", "10072026.xlsx")
        self.banco.registrar_pagamento(importacao_antiga, "PAG-FALLBACK", "2026-07-10", "10072026.xlsx")
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo, "2026-07-10"))
        importacao_nova = self.banco.criar_importacao("2026-07-11", "11072026.xlsx")
        self.banco.registrar_pagamento(importacao_nova, "PAG-FALLBACK", "2026-07-11", "11072026.xlsx")
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo, "2026-07-11"))

        self.assertIsNotNone(self.banco.excluir_importacao_pagamentos(importacao_nova))

        pendentes = self.banco.pagamentos_pendentes()
        self.assertEqual([item["detectado_em"] for item in pendentes], ["2026-07-10"])
        self.assertEqual(self.banco.clientes_da_listagem(listagem)[0]["pagamento_detectado_em"], "2026-07-10")
        self.assertEqual(self.banco.listar_importacoes()[0]["id"], importacao_antiga)

    def test_excluir_ultima_cobranca_preserva_contatos_e_agendamento(self):
        cliente = self.banco.salvar_cliente("COB-PRESERVA", "CLIENTE COM HISTORICO")
        listagem = self.banco.criar_listagem("Histórico preservado", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_resultado_contato(vinculo, "Atendeu", "Retornar depois")
        self.banco.salvar_promessa(vinculo, "2026-07-30", observacao="Confirmado")
        self.banco.marcar_cobranca_enviada(vinculo)
        self.banco.marcar_cobranca_enviada(vinculo)
        recente, anterior = self.banco.historico_cobrancas(cliente)
        self.backend.atualizar()

        self.assertTrue(self.banco.excluir_cobranca(recente["id"]))
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "Em aguardo")
        self.assertTrue(self.banco.excluir_cobranca(anterior["id"]))
        self.backend.abrirListagem(listagem)
        self.assertEqual(self.backend.clientesListagem[0]["acompanhamento"], "30/07/2026")

        with self.banco.conexao() as con:
            registro = con.execute(
                "SELECT cobranca_enviada_em,agendado_para,agendamento_observacao "
                "FROM listagem_clientes WHERE id=?", (vinculo,)
            ).fetchone()
            contatos = con.execute(
                "SELECT COUNT(*) FROM contatos_resultados WHERE vinculo_id=?", (vinculo,)
            ).fetchone()[0]
            auditoria = con.execute(
                """SELECT descricao FROM eventos_cliente
                   WHERE vinculo_id=? AND tipo='Cobrança removida'
                   ORDER BY id DESC LIMIT 1""",
                (vinculo,),
            ).fetchone()
        self.assertIsNone(registro["cobranca_enviada_em"])
        self.assertEqual((registro["agendado_para"], registro["agendamento_observacao"]),
                         ("2026-07-30", "Confirmado"))
        self.assertEqual(contatos, 1)
        self.assertIn("removido manualmente", auditoria["descricao"])

    def test_linha_tempo_nao_duplica_contato_pagamento_ou_exclusao(self):
        cliente = self.banco.salvar_cliente("TIME-UNICO", "CLIENTE DA LINHA DO TEMPO")
        listagem = self.banco.criar_listagem("Linha do tempo", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_resultado_contato(vinculo, "Atendeu", "Contato único")
        self.banco.registrar_pagamento_detectado(vinculo, "2026-07-20")
        pagamento = self.banco.pagamentos_pendentes()[0]
        self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "parcial")
        self.banco.excluir_cliente_de_todas_listagens(cliente)

        with self.banco.conexao() as con:
            momento = datetime.now().isoformat(timespec="seconds")
            con.executemany(
                "INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                [(cliente, vinculo, "contato", "legado duplicado", momento),
                 (cliente, vinculo, "pagamento", "legado duplicado", momento),
                 (cliente, vinculo, "Exclusão", "legado duplicado", momento)],
            )

        tipos = [item["tipo"].lower() for item in self.banco.linha_tempo(cliente)]
        self.assertEqual(tipos.count("contato"), 1)
        self.assertEqual(tipos.count("pagamento"), 1)
        self.assertEqual(tipos.count("exclusão"), 1)

    def test_linha_tempo_identifica_a_listagem_de_cada_acao(self):
        cliente = self.banco.salvar_cliente("TIME-LIST", "CLIENTE EM DUAS LISTAGENS")
        listagem_anterior = self.banco.criar_listagem("Cobrança de junho", "2026-06-01")
        listagem_atual = self.banco.criar_listagem("Cobrança de julho", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem_anterior, cliente)
        self.banco.adicionar_cliente_listagem(listagem_atual, cliente)
        vinculo_anterior = self.banco.clientes_da_listagem(listagem_anterior)[0]["vinculo_id"]
        vinculo_atual = self.banco.clientes_da_listagem(listagem_atual)[0]["vinculo_id"]

        self.banco.registrar_resultado_contato(vinculo_anterior, "Atendeu", "Contato de junho")
        self.banco.salvar_promessa(vinculo_anterior, "2026-08-10", 100, "Promessa de junho")
        self.banco.marcar_cobranca_enviada(vinculo_atual)
        self.banco.registrar_pagamento_detectado(vinculo_atual, "2026-07-20")
        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo_atual)
        self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "parcial")
        self.banco.reclassificar_pagamento_central(pagamento["pagamento_id"], "total")

        eventos = self.banco.linha_tempo(cliente)
        self.assertTrue(any(
            item["tipo"] == "Contato" and item["listagem"] == "Cobrança de junho"
            for item in eventos
        ))
        self.assertTrue(any(
            item["tipo"] == "Promessa" and item["listagem"] == "Cobrança de junho"
            for item in eventos
        ))
        self.assertTrue(any(
            item["tipo"] == "Cobrança" and item["listagem"] == "Cobrança de julho"
            for item in eventos
        ))
        self.assertTrue(any(
            item["tipo"] == "Pagamento" and item["listagem"] == "Cobrança de julho"
            for item in eventos
        ))
        self.assertTrue(any(
            item["tipo"] == "Correção manual" and item["listagem"] == "Cobrança de julho"
            for item in eventos
        ))

        self.backend.abrirCentralAcoes(vinculo_atual)
        self.assertTrue(all("listagem" in item for item in self.backend.centralEventos))
        self.assertEqual(
            {item["listagem"] for item in self.backend.centralEventos if item["tipo"] == "Contato"},
            {"Cobrança de junho"},
        )

    def test_indicador_de_negociacao_reflete_etapa_operacional_aberta(self):
        cliente = self.banco.salvar_cliente("NEG-METRICA", "CLIENTE NEGOCIADO")
        listagem = self.banco.criar_listagem("Métrica de negociação", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_negociacao(vinculo, 300, 100, 3, "", "", "2026-08-01", "2026-07-20")
        self.assertEqual(self.banco.indicadores()["negociacoes"], 1)

        self.banco.registrar_spc(vinculo, "2026-07-21")

        self.assertEqual(self.banco.indicadores()["negociacoes"], 0)
        self.assertEqual(self.banco.indicadores()["renegociado"], 0)

    def test_atualizar_tudo_recarrega_contexto_operacional_e_preserva_busca(self):
        cliente = self.banco.salvar_cliente("REFRESH-1", "CLIENTE REFRESH")
        listagem = self.banco.criar_listagem("Atualização global", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.buscarClientes("REFRESH-1")
        self.backend.carregarEtapaOperacional("cartas")
        self.assertEqual(self.backend.operacionalRegistros, [])

        self.banco.registrar_carta(vinculo, "2026-07-22", 20)
        self.backend.selecionarPaginaPorChave("cartas")
        self.backend.atualizarTudo()

        self.assertEqual(len(self.backend.clientes), 1)
        self.assertEqual(self.backend.clientes[0]["codigo"], "REFRESH-1")
        self.assertEqual(len(self.backend.operacionalRegistros), 1)

    def test_pagamento_total_preserva_negociacao_e_exclui_apenas_listagem_mensal(self):
        cliente = self.banco.salvar_cliente("PAG-NEG", "CLIENTE EM NEGOCIACAO")
        listagem_negociacao = self.banco.criar_listagem("Negociacao anterior", "2026-06-15")
        listagem_mensal = self.banco.criar_listagem("Mensal atual", "2026-07-15")
        self.banco.adicionar_cliente_listagem(listagem_negociacao, cliente)
        self.banco.adicionar_cliente_listagem(listagem_mensal, cliente)
        vinculo_negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]["vinculo_id"]
        vinculo_mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]["vinculo_id"]
        self.banco.salvar_negociacao(vinculo_negociacao, 400, 100, 4, "", "", "2026-07-15", "2026-06-15")
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo_negociacao, "2026-07-18"))
        self.assertTrue(self.banco.registrar_pagamento_detectado(vinculo_mensal, "2026-07-18"))

        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo_mensal)
        self.assertTrue(self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "total"))

        negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]
        mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]
        self.assertEqual(negociacao["status"], "em_aberto")
        self.assertEqual(negociacao["etapa_cobranca"], "negociacao")
        self.assertEqual(mensal["status"], "excluido")
        self.assertEqual(mensal["motivo_exclusao"], "Pagamento")
        pendentes = self.banco.pagamentos_pendentes()
        self.assertEqual([item["vinculo_id"] for item in pendentes], [vinculo_negociacao])
        self.assertTrue(all(item["status"] == "aberta"
                            for item in self.banco.parcelas_negociacao(vinculo_negociacao)))

    def test_pagamento_total_preserva_spc_mesmo_classificado_pela_listagem_mensal(self):
        cliente = self.banco.salvar_cliente("PAG-SPC", "CLIENTE EM SPC")
        listagem_spc = self.banco.criar_listagem("SPC anterior", "2026-05-15")
        listagem_mensal = self.banco.criar_listagem("Mensal SPC", "2026-07-15")
        self.banco.adicionar_cliente_listagem(listagem_spc, cliente)
        self.banco.adicionar_cliente_listagem(listagem_mensal, cliente)
        vinculo_spc = self.banco.clientes_da_listagem(listagem_spc)[0]["vinculo_id"]
        vinculo_mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]["vinculo_id"]
        self.banco.registrar_spc(vinculo_spc, "2026-06-01")
        self.banco.registrar_pagamento_detectado(vinculo_spc, "2026-07-18")
        self.banco.registrar_pagamento_detectado(vinculo_mensal, "2026-07-18")

        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo_mensal)
        self.banco.classificar_pagamento_central(pagamento["pagamento_id"], "total")

        spc = self.banco.clientes_da_listagem(listagem_spc)[0]
        mensal = self.banco.clientes_da_listagem(listagem_mensal)[0]
        self.assertEqual((spc["status"], spc["etapa_cobranca"]), ("em_aberto", "spc"))
        self.assertEqual((mensal["status"], mensal["motivo_exclusao"]), ("excluido", "Pagamento"))
        pendentes = self.banco.pagamentos_pendentes()
        self.assertEqual([item["vinculo_id"] for item in pendentes], [vinculo_spc])

    def test_retirada_do_spc_e_sugerida_apenas_para_baixa_em_listagem_atrasada(self):
        hoje = date.today()
        primeiro_dia = hoje.replace(day=1)
        anterior = primeiro_dia - timedelta(days=1)
        cliente = self.banco.salvar_cliente("SAI-SPC", "CLIENTE SAIDA SPC")
        listagem_spc = self.banco.criar_listagem("SPC principal", anterior.isoformat())
        listagem_atrasada = self.banco.criar_listagem("Atrasada", anterior.isoformat())
        listagem_atual = self.banco.criar_listagem("Atual", hoje.isoformat())
        for listagem in (listagem_spc, listagem_atrasada, listagem_atual):
            self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo_spc = self.banco.clientes_da_listagem(listagem_spc)[0]["vinculo_id"]
        vinculo_atrasado = self.banco.clientes_da_listagem(listagem_atrasada)[0]["vinculo_id"]
        vinculo_atual = self.banco.clientes_da_listagem(listagem_atual)[0]["vinculo_id"]
        self.banco.registrar_spc(vinculo_spc, anterior.isoformat())

        atrasado = self.backend.prepararRetiradaSpcAposBaixa(vinculo_atrasado)
        atual = self.backend.prepararRetiradaSpcAposBaixa(vinculo_atual)

        self.assertTrue(atrasado["devePerguntar"])
        self.assertEqual(atrasado["quantidadeSpc"], 1)
        self.assertEqual(atrasado["vinculoOrigem"], vinculo_atrasado)
        self.assertFalse(atual["devePerguntar"])

    def test_retirar_cliente_do_spc_remove_todos_os_registros_e_preserva_datas(self):
        cliente = self.banco.salvar_cliente("MULTI-SPC", "CLIENTE MULTIPLO SPC")
        listagens = [self.banco.criar_listagem(f"SPC {indice}", f"2026-0{indice + 4}-15")
                     for indice in (1, 2)]
        vinculos = []
        for indice, listagem in enumerate(listagens, start=1):
            self.banco.adicionar_cliente_listagem(listagem, cliente)
            vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
            self.banco.registrar_spc(vinculo, f"2026-07-0{indice}")
            vinculos.append(vinculo)

        self.assertTrue(self.backend.retirarClienteSpc(
            vinculos[0], "Exclusão confirmada no SPC", False
        ))

        registros = [self.banco.clientes_da_listagem(listagem)[0] for listagem in listagens]
        self.assertEqual({item["etapa_cobranca"] for item in registros}, {"cobranca"})
        self.assertEqual({item["status"] for item in registros}, {"em_aberto"})
        self.assertEqual([item["spc_incluido_em"] for item in registros],
                         ["2026-07-01", "2026-07-02"])
        eventos = [item for item in self.banco.linha_tempo(cliente)
                   if item["tipo"] == "Retirada do SPC"]
        self.assertEqual(len(eventos), 2)
        self.assertTrue(all("Exclusão confirmada no SPC" in item["descricao"]
                            for item in eventos))

    def test_cancelamento_spc_por_evento_preserva_outros_vinculos_e_historico(self):
        cliente = self.banco.salvar_cliente("CANCELA-SPC", "CANCELAMENTO SPC")
        vinculos = []
        for mes in (5, 6):
            lista = self.banco.criar_listagem(f"SPC {mes}", f"2026-{mes:02d}-01")
            self.banco.adicionar_cliente_listagem(lista, cliente)
            vinculo = self.banco.clientes_da_listagem(lista)[0]['vinculo_id']
            self.banco.registrar_spc(vinculo, '2026-06-10')
            vinculos.append(vinculo)
        self.banco.excluir_da_listagem(vinculos[0], 'Outro', 'Preservar baixa')
        self.banco.retirar_cliente_do_spc(vinculos[0])
        with self.banco.conexao() as con:
            antes = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (vinculos[0],)).fetchone())
            evento = con.execute("SELECT id FROM eventos_cliente WHERE vinculo_id=? AND tipo='Retirada do SPC'", (vinculos[0],)).fetchone()[0]
        self.backend.abrirCentralAcoes(vinculos[1])
        self.assertTrue(next(e for e in self.backend.centralEventos if e['eventoId'] == evento)['podeCancelarRetiradaSpc'])
        self.assertTrue(self.backend.cancelarRetiradaSpcCentral(evento))
        self.assertFalse(self.backend.cancelarRetiradaSpcCentral(evento))
        self.banco.retirar_cliente_do_spc(vinculos[0])
        self.assertFalse(self.backend.cancelarRetiradaSpcCentral(evento))
        with self.banco.conexao() as con:
            novo = con.execute("SELECT MAX(id) FROM eventos_cliente WHERE vinculo_id=? AND tipo='Retirada do SPC'", (vinculos[0],)).fetchone()[0]
        self.assertTrue(self.backend.cancelarRetiradaSpcCentral(novo))
        with self.banco.conexao() as con:
            depois = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (vinculos[0],)).fetchone())
            outro = con.execute('SELECT etapa_cobranca FROM listagem_clientes WHERE id=?', (vinculos[1],)).fetchone()[0]
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])
        antes['etapa_cobranca'] = 'spc'
        self.assertEqual(antes, depois)
        self.assertEqual(outro, 'cobranca')
        original = next(e for e in self.backend.centralEventos if e['eventoId'] == evento)
        self.assertTrue(original['retiradaSpcCancelada'])
        self.assertFalse(original['podeCancelarRetiradaSpc'])
        self.assertEqual(sum(e['tipo'] == 'Cancelamento de retirada do SPC' for e in self.backend.centralEventos), 2)

    def test_cancelamento_spc_rejeita_evento_invalido_cliente_diferente_e_estado_alterado(self):
        cliente = self.banco.salvar_cliente('SPC-BLOQUEIO', 'SPC BLOQUEIO')
        lista = self.banco.criar_listagem('SPC bloqueio', '2026-05-01')
        self.banco.adicionar_cliente_listagem(lista, cliente)
        vinculo = self.banco.clientes_da_listagem(lista)[0]['vinculo_id']
        self.banco.registrar_spc(vinculo, '2026-06-10')
        self.banco.retirar_cliente_do_spc(vinculo)
        evento = next(e['evento_id'] for e in self.banco.linha_tempo(cliente) if e['tipo'] == 'Retirada do SPC')
        for eid, cid in ((0, cliente), (evento, cliente + 100)):
            with self.assertRaises(ValueError):
                self.banco.cancelar_retirada_spc(eid, cid)
        with self.banco.conexao() as con:
            con.execute('UPDATE listagens SET arquivada=1 WHERE id=?', (lista,))
        with self.assertRaises(ValueError):
            self.banco.cancelar_retirada_spc(evento, cliente)
        with self.banco.conexao() as con:
            con.execute('UPDATE listagens SET arquivada=0 WHERE id=?', (lista,))
        self.banco.atualizar_acompanhamento(vinculo, 'negociacao')
        with self.assertRaises(ValueError):
            self.banco.cancelar_retirada_spc(evento, cliente)
        self.banco.atualizar_acompanhamento(vinculo, 'cobranca')
        with self.assertRaises(ValueError):
            self.banco.cancelar_retirada_spc(evento, cliente)

    def test_pagamento_total_no_proprio_vinculo_spc_e_baixado_ao_confirmar_saida(self):
        cliente = self.banco.salvar_cliente("PAG-SAI-SPC", "CLIENTE PAGO NO SPC")
        listagem = self.banco.criar_listagem("SPC pago", "2026-05-15")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_spc(vinculo, "2026-06-01")
        self.banco.registrar_pagamento_detectado(vinculo, "2026-07-18")
        pagamento = self.banco.pagamentos_pendentes()[0]["pagamento_id"]
        self.backend.atualizarPagamentos()

        sugestao = self.backend.prepararRetiradaSpcPagamento(pagamento)
        self.assertTrue(sugestao["devePerguntar"])
        self.assertTrue(self.backend.classificarPagamento(pagamento, "total"))
        ainda_spc = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual((ainda_spc["status"], ainda_spc["etapa_cobranca"]),
                         ("em_aberto", "spc"))

        self.assertTrue(self.backend.retirarClienteSpc(
            vinculo, "Pagamento total confirmado", True
        ))
        baixado = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual((baixado["status"], baixado["etapa_cobranca"],
                          baixado["motivo_exclusao"], baixado["origem_exclusao"]),
                         ("excluido", "cobranca", "Pagamento", "controle_pagamento"))

        self.backend.abrirCentralAcoes(vinculo)
        evento = next(e['eventoId'] for e in self.backend.centralEventos if e['tipo'] == 'Retirada do SPC')
        self.assertTrue(self.backend.cancelarRetiradaSpcCentral(evento))
        restaurado = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual((restaurado['status'], restaurado['etapa_cobranca'], restaurado['origem_exclusao']),
                         ('excluido', 'spc', 'controle_pagamento'))
        with self.banco.conexao() as con:
            self.assertEqual(con.execute('SELECT classificacao FROM historico_pagamentos WHERE id=?',
                                         (pagamento,)).fetchone()[0], 'total')

    def test_pagamento_total_altera_somente_a_listagem_selecionada(self):
        cliente = self.banco.salvar_cliente("PAG-ESCOPO", "CLIENTE COM TRES LISTAGENS")
        listagem_negociacao = self.banco.criar_listagem("Negociação preservada", "2026-05-15")
        listagem_selecionada = self.banco.criar_listagem("Mensal selecionada", "2026-06-15")
        listagem_outra = self.banco.criar_listagem("Mensal ainda aberta", "2026-07-15")
        for listagem in (listagem_negociacao, listagem_selecionada, listagem_outra):
            self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo_negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]["vinculo_id"]
        vinculo_selecionado = self.banco.clientes_da_listagem(listagem_selecionada)[0]["vinculo_id"]
        vinculo_outra = self.banco.clientes_da_listagem(listagem_outra)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo_negociacao, 400, 100, 4, "", "", "2026-07-15", "2026-05-15"
        )
        for vinculo in (vinculo_negociacao, vinculo_selecionado, vinculo_outra):
            self.banco.registrar_pagamento_detectado(vinculo, "2026-07-18")

        pagamento = next(item for item in self.banco.pagamentos_pendentes()
                         if item["vinculo_id"] == vinculo_selecionado)
        self.assertTrue(self.banco.classificar_pagamento_central(
            pagamento["pagamento_id"], "total"))

        negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]
        selecionada = self.banco.clientes_da_listagem(listagem_selecionada)[0]
        outra = self.banco.clientes_da_listagem(listagem_outra)[0]
        self.assertEqual((negociacao["status"], outra["status"]), ("em_aberto", "em_aberto"))
        self.assertEqual((selecionada["status"], selecionada["motivo_exclusao"]),
                         ("excluido", "Pagamento"))
        self.assertEqual(
            {item["vinculo_id"] for item in self.banco.pagamentos_pendentes()},
            {vinculo_negociacao, vinculo_outra},
        )
        classificados = self.banco.pagamentos_classificados()
        self.assertEqual([item["vinculo_id"] for item in classificados], [vinculo_selecionado])
        self.assertEqual(
            {item["nome_listagem"] for item in classificados[0]["listagens_abertas"]},
            {"Negociação preservada", "Mensal ainda aberta"},
        )
        self.backend.atualizarPagamentos()
        marcado = self.backend.pagamentosClassificados[0]
        self.assertEqual(marcado["listagemNome"], "Mensal selecionada")
        self.assertIn("Mensal selecionada", marcado["listagemGrupo"])
        self.assertEqual(
            {item["nome"] for item in marcado["listagensAbertas"]},
            {"Negociação preservada", "Mensal ainda aberta"},
        )
        self.assertIn("Negociação preservada", marcado["listagensAbertasDescricao"])
        self.assertIn("Mensal ainda aberta", marcado["listagensAbertasDescricao"])

    def test_correcao_manual_altera_somente_o_pagamento_marcado(self):
        cliente = self.banco.salvar_cliente("PAG-CORR-ESCOPO", "CLIENTE CORRECAO POR LISTAGEM")
        listagem_negociacao = self.banco.criar_listagem("Negociação da análise", "2026-05-15")
        listagem_selecionada = self.banco.criar_listagem("Mensal para corrigir", "2026-06-15")
        listagem_outra = self.banco.criar_listagem("Mensal sem correção", "2026-07-15")
        for listagem in (listagem_negociacao, listagem_selecionada, listagem_outra):
            self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo_negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]["vinculo_id"]
        vinculo_selecionado = self.banco.clientes_da_listagem(listagem_selecionada)[0]["vinculo_id"]
        vinculo_outra = self.banco.clientes_da_listagem(listagem_outra)[0]["vinculo_id"]
        self.banco.salvar_negociacao(
            vinculo_negociacao, 300, 100, 3, "", "", "2026-07-15", "2026-05-15"
        )
        for vinculo in (vinculo_negociacao, vinculo_selecionado, vinculo_outra):
            self.banco.registrar_pagamento_detectado(vinculo, "2026-07-18")
        pagamento_id = next(item["pagamento_id"] for item in self.banco.pagamentos_pendentes()
                            if item["vinculo_id"] == vinculo_selecionado)
        self.banco.classificar_pagamento_central(pagamento_id, "parcial")

        self.assertTrue(self.banco.reclassificar_pagamento_central(pagamento_id, "total"))
        selecionada = self.banco.clientes_da_listagem(listagem_selecionada)[0]
        outra = self.banco.clientes_da_listagem(listagem_outra)[0]
        negociacao = self.banco.clientes_da_listagem(listagem_negociacao)[0]
        self.assertEqual(selecionada["status"], "excluido")
        self.assertEqual((outra["status"], negociacao["status"]), ("em_aberto", "em_aberto"))
        self.assertEqual(
            {item["vinculo_id"] for item in self.banco.pagamentos_pendentes()},
            {vinculo_negociacao, vinculo_outra},
        )

        self.assertTrue(self.banco.reclassificar_pagamento_central(pagamento_id, "parcial"))
        self.assertEqual(
            self.banco.clientes_da_listagem(listagem_selecionada)[0]["status"], "em_aberto"
        )
        with self.banco.conexao() as con:
            classificacoes = {
                item["vinculo_id"]: item["classificacao"]
                for item in con.execute(
                    "SELECT vinculo_id,classificacao FROM historico_pagamentos "
                    "WHERE cliente_id=? AND detectado_em=?",
                    (cliente, "2026-07-18"),
                )
            }
        self.assertEqual(classificacoes[vinculo_selecionado], "parcial")
        self.assertEqual(classificacoes[vinculo_negociacao], "detectado")
        self.assertEqual(classificacoes[vinculo_outra], "detectado")

    def test_pagamento_total_encerra_promessa_e_correcao_reabre_apenas_futura(self):
        cliente = self.banco.salvar_cliente("PROM-PAG", "CLIENTE COM PROMESSA")
        listagem = self.banco.criar_listagem("Promessa auditável", date.today().isoformat())
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        data_futura = (date.today() + timedelta(days=5)).isoformat()
        self.banco.salvar_promessa(vinculo, data_futura, observacao="Retorno combinado")
        self.banco.registrar_pagamento_detectado(vinculo, date.today().isoformat())
        pagamento_id = self.banco.pagamentos_pendentes()[0]["pagamento_id"]

        self.assertTrue(self.banco.classificar_pagamento_central(pagamento_id, "total"))
        with self.banco.conexao() as con:
            promessa = con.execute(
                "SELECT * FROM promessas_pagamento WHERE vinculo_id=?", (vinculo,)
            ).fetchone()
            agenda = con.execute(
                "SELECT agendado_para FROM listagem_clientes WHERE id=?", (vinculo,)
            ).fetchone()[0]
        self.assertEqual(promessa["status"], "encerrada_pagamento")
        self.assertEqual(promessa["encerrada_pagamento_id"], pagamento_id)
        self.assertIsNone(agenda)

        self.assertTrue(self.banco.reclassificar_pagamento_central(pagamento_id, "parcial"))
        with self.banco.conexao() as con:
            promessa = con.execute(
                "SELECT * FROM promessas_pagamento WHERE vinculo_id=?", (vinculo,)
            ).fetchone()
            agenda = con.execute(
                "SELECT agendado_para FROM listagem_clientes WHERE id=?", (vinculo,)
            ).fetchone()[0]
        self.assertEqual(promessa["status"], "aguardando")
        self.assertIsNone(promessa["encerrada_pagamento_id"])
        self.assertEqual(agenda, data_futura)

    def test_negociacao_ativa_continua_detectavel_apos_arquivar_listagem(self):
        cliente = self.banco.salvar_cliente("NEG-ARQ", "CLIENTE NEGOCIACAO ARQUIVADA")
        listagem = self.banco.criar_listagem("Origem arquivada", date.today().isoformat())
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        vencimento = (date.today() + timedelta(days=10)).isoformat()
        self.banco.salvar_negociacao(
            vinculo, 200, 100, 2, "", "", vencimento, date.today().isoformat()
        )
        with self.banco.conexao() as con:
            con.execute("UPDATE listagens SET arquivada=1 WHERE id=?", (listagem,))

        self.assertTrue(self.banco.registrar_pagamento_detectado(
            vinculo, date.today().isoformat()
        ))
        pendentes = self.banco.pagamentos_pendentes()
        self.assertEqual([item["vinculo_id"] for item in pendentes], [vinculo])
        self.assertEqual(self.banco.painel_acompanhamento(vinculo_id=vinculo)[0]["vinculo_id"], vinculo)
        self.assertEqual(
            [item["vinculo_id"] for item in self.banco.painel_acompanhamento("negociacao")],
            [vinculo],
        )
        self.assertEqual(
            [item["vinculo_id"] for item in self.banco.vinculos_cliente_para_central(cliente)],
            [vinculo],
        )
        self.assertEqual(self.banco.indicadores()["negociacoes"], 1)
        self.assertEqual(self.banco.painel_indicadores()["clientes_abertos"], 1)

    def test_indicador_de_detectados_ignora_historico_sem_acao_operacional(self):
        cliente = self.banco.salvar_cliente("PAG-RESIDUAL", "CLIENTE RESIDUAL")
        listagem = self.banco.criar_listagem("Residual", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.registrar_pagamento_detectado(vinculo, "2026-08-21")
        self.banco.excluir_da_listagem(vinculo, "Pagamento", "Conferência manual")

        self.assertEqual(self.banco.pagamentos_pendentes(), [])
        self.assertEqual(self.banco.painel_indicadores()["pagamentos_detectados"], 0)
        with self.banco.conexao() as con:
            historico = con.execute(
                "SELECT classificacao FROM historico_pagamentos WHERE vinculo_id=?",
                (vinculo,),
            ).fetchone()[0]
        self.assertEqual(historico, "detectado")

    def test_contato_posterior_nao_oculta_promessa_aguardando(self):
        cliente = self.banco.salvar_cliente("PROM-AGENDA", "CLIENTE AGENDA PRESERVADA")
        listagem = self.banco.criar_listagem("Agenda preservada", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.banco.salvar_promessa(vinculo, "2026-09-15", 100, "Promessa ativa")

        self.backend.atualizar(); self.backend.abrirListagem(listagem)
        self.assertTrue(self.backend.salvarAcompanhamentoListagem(
            vinculo, "", "Não respondeu", "Nova tentativa", ""
        ))

        registro = self.banco.clientes_da_listagem(listagem)[0]
        self.assertEqual(registro["agendado_para"], "2026-09-15")
        self.assertEqual(registro["agendamento_observacao"], "Promessa ativa")
        self.assertEqual(self.banco.promessas_cliente(cliente)[0]["status"], "aguardando")

    def test_acompanhamento_com_promessa_faz_rollback_integral_em_falha(self):
        cliente = self.banco.salvar_cliente("PROM-ROLL", "CLIENTE PROMESSA ATÔMICA")
        listagem = self.banco.criar_listagem("Promessa atômica", "2026-08-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.atualizar(); self.backend.abrirListagem(listagem)
        original = self.banco.salvar_promessa

        def falhar_promessa(*args, **kwargs):
            raise RuntimeError("falha simulada na promessa")

        self.banco.salvar_promessa = falhar_promessa
        try:
            self.assertFalse(self.backend.salvarAcompanhamentoListagem(
                vinculo, "2026-09-15", "Prometeu pagamento", "Teste", "100,00"
            ))
        finally:
            self.banco.salvar_promessa = original

        with self.banco.conexao() as con:
            registro = con.execute("""SELECT agendado_para,agendamento_observacao
                FROM listagem_clientes WHERE id=?""",(vinculo,)).fetchone()
            contatos = con.execute(
                "SELECT COUNT(*) FROM contatos_resultados WHERE vinculo_id=?",(vinculo,)
            ).fetchone()[0]
        self.assertIsNone(registro["agendado_para"])
        self.assertIn(registro["agendamento_observacao"], (None, ""))
        self.assertEqual(contatos, 0)

    def test_formularios_invalidos_informam_falha_sem_apagar_estado(self):
        cliente = self.banco.salvar_cliente("FORM-NEG", "CLIENTE FORMULÁRIO")
        listagem = self.banco.criar_listagem("Formulário de negociação", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]
        self.backend.abrirCentralAcoes(vinculo)
        self.assertFalse(self.backend.salvarNegociacaoCentral("", 1, "2026-08-01", "2026-07-22"))
        self.assertEqual(self.backend.centralNegociacao, {})

    def test_novo_motivo_fica_disponivel_imediatamente(self):
        cliente = self.banco.salvar_cliente("MOTIVO-NOVO", "CLIENTE NOVO MOTIVO")
        listagem = self.banco.criar_listagem("Motivos", "2026-07-01")
        self.banco.adicionar_cliente_listagem(listagem, cliente)
        vinculo = self.banco.clientes_da_listagem(listagem)[0]["vinculo_id"]

        self.backend.excluirClienteListagem(vinculo, "Motivo criado no teste", "")

        self.assertIn("Motivo criado no teste", self.backend.motivosExclusao)


if __name__ == "__main__":
    unittest.main()
