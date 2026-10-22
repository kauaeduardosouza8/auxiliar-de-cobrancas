import json
import os
import sqlite3
import tempfile
import unittest
import threading
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

from database import Banco


class ProtecaoDadosTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {'AUXILIAR_COBRANCAS_BACKUPS': str(self.pasta / 'backups')})
        self.env.start()
        self.banco = Banco(self.pasta / 'teste.db', criar_se_ausente=True)
        self.cliente = self.banco.salvar_cliente('TESTE', 'CLIENTE TESTE')
        lista = self.banco.criar_listagem('LISTA', '2026-08-01')
        self.banco.adicionar_cliente_listagem(lista, self.cliente)
        self.vinculo = self.banco.clientes_da_listagem(lista)[0]['vinculo_id']

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def acordo(self, quantidade=3):
        self.banco.salvar_negociacao(self.vinculo, 300, quantidade=quantidade,
                                    primeiro_vencimento='2026-09-10', data_negociacao='2026-09-01')

    def test_abertura_normal_recusa_arquivo_ausente_sem_criar_base(self):
        ausente = self.pasta / 'ausente.db'
        with self.assertRaises(FileNotFoundError):
            Banco(ausente)
        self.assertFalse(ausente.exists())
        vazio = self.pasta / 'vazio.db'
        vazio.touch()
        with self.assertRaises(FileNotFoundError):
            Banco(vazio)
        self.assertEqual(vazio.stat().st_size, 0)

    def test_banco_removido_durante_sessao_nao_e_recriado(self):
        original = Path(self.banco.caminho)
        original.rename(self.pasta / 'preservado.db')
        with self.assertRaises(sqlite3.OperationalError):
            self.banco.salvar_cliente('NOVO', 'NOVO')
        self.assertFalse(original.exists())

    def test_abertura_existente_preserva_registros_e_recusa_outro_tipo_de_banco(self):
        reaberto = Banco(self.pasta / 'teste.db')
        self.assertEqual(reaberto.cliente(self.cliente)['nome'], 'CLIENTE TESTE')
        outro = self.pasta / 'outro.db'
        with closing(sqlite3.connect(outro)) as con:
            con.execute('CREATE TABLE outro (id INTEGER)')
            con.commit()
        with self.assertRaisesRegex(ValueError, 'estrutura'):
            Banco(outro)

    def test_pasta_oficial_ausente_nao_redireciona_para_raiz_antiga(self):
        import app_paths
        with patch.object(app_paths, 'RAIZ_PROJETO', self.pasta), patch.object(app_paths, 'executando_compilado', return_value=False), patch.dict(os.environ, {'AUXILIAR_COBRANCAS_DADOS': ''}):
            self.assertEqual(app_paths.pasta_dados(), self.pasta / 'Sistema Auxiliar de Cobrancas' / 'dados')

    def test_novo_backup_no_mesmo_dia_inclui_operacoes_recentes(self):
        primeiro = self.banco.criar_backup_automatico()
        self.banco.salvar_cliente('NOVO', 'CLIENTE NOVO')
        segundo = self.banco.criar_backup_automatico()
        self.assertNotEqual(primeiro, segundo)
        with closing(sqlite3.connect(segundo)) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM clientes').fetchone()[0], 2)
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        with closing(sqlite3.connect(primeiro)) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM clientes').fetchone()[0], 1)

    def test_backup_corrompido_do_dia_nao_impede_copia_nova_valida(self):
        pasta = self.pasta / 'backups'
        pasta.mkdir()
        invalido = pasta / f'crediario_{date.today()}_000000.db'
        invalido.write_bytes(b'backup invalido')
        novo = self.banco.criar_backup_automatico()
        self.assertNotEqual(novo, invalido)
        self.assertTrue(invalido.exists())
        with closing(sqlite3.connect(novo)) as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_retencao_de_copias_frequentes_preserva_dias_anteriores(self):
        pasta = self.pasta / 'backups'
        pasta.mkdir()
        dados = Path(self.banco.caminho).read_bytes()
        dias_anteriores = []
        for dias in range(1, 15):
            copia = pasta / f'crediario_{date.today()-timedelta(days=dias)}_080000.db'
            copia.write_bytes(dados)
            dias_anteriores.append(copia)
        for numero in range(100):
            (pasta / f'crediario_{date.today()}_000000_{numero:06d}.db').write_bytes(dados)
        self.banco.criar_backup_automatico()
        self.assertTrue(all(p.exists() for p in dias_anteriores))
        self.assertEqual(len(list(pasta.glob('*.db'))), 110)

    def test_falha_de_backup_impede_operacao_destrutiva(self):
        self.acordo()
        antigas = self.banco.parcelas_negociacao(self.vinculo)
        self.banco.backups_em_alteracoes = True
        with patch.object(self.banco, 'criar_backup_automatico', side_effect=OSError('disco indisponivel')):
            with self.assertRaises(OSError):
                self.banco.excluir_parcela_negociacao(antigas[-1]['id'], self.vinculo)
            with self.assertRaises(OSError):
                self.acordo(1)
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo), antigas)

    def test_backup_antes_exclusao_contem_parcela_original(self):
        self.acordo()
        p = self.banco.parcelas_negociacao(self.vinculo)[-1]
        self.banco.backups_em_alteracoes = True
        self.banco.excluir_parcela_negociacao(p['id'], self.vinculo)
        backup = next((self.pasta / 'backups').glob('*.db'))
        with closing(sqlite3.connect(backup)) as con:
            self.assertEqual(con.execute('SELECT numero FROM negociacao_parcelas WHERE id=?', (p['id'],)).fetchone()[0], p['numero'])

    def test_backup_periodico_usa_worker_e_timer_e_registra_cadastro_durante_sessao(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from backups_automaticos import BackupsAutomaticos
        ProtecaoDadosTest.app = QApplication.instance() or QApplication([])
        self.banco.criar_backup_automatico()
        self.banco.salvar_cliente('DURANTE', 'CADASTRO DURANTE SESSAO')
        servico = BackupsAutomaticos(self.banco, intervalo_ms=20)
        principal = threading.get_ident()
        threads = []
        rotina = self.banco.criar_backup_automatico
        def copiar():
            threads.append(threading.get_ident())
            return rotina()
        try:
            with patch.object(self.banco, 'criar_backup_automatico', side_effect=copiar):
                servico.iniciar()
                for _ in range(100):
                    QTest.qWait(10)
                    if servico.pendente and servico.pendente.done():
                        break
                self.assertTrue(servico.pendente and servico.pendente.done())
                novo = servico.pendente.result()
            self.assertTrue(threads and all(t != principal for t in threads))
            with closing(sqlite3.connect(novo)) as con:
                self.assertEqual(con.execute('SELECT COUNT(*) FROM clientes').fetchone()[0], 2)
        finally:
            servico.encerrar()
        self.assertFalse(servico.timer.isActive())

    def test_exclusao_preserva_snapshot_e_identidade_nao_reutilizada_apos_reabertura(self):
        self.acordo()
        anterior = self.banco.parcelas_negociacao(self.vinculo)[-1]
        self.banco.excluir_parcela_negociacao(anterior['id'], self.vinculo)
        self.banco = Banco(self.pasta / 'teste.db', criar_se_ausente=True)
        self.banco.salvar_parcela_negociacao(self.vinculo, 9, 777, '2026-12-31')
        nova = self.banco.parcelas_negociacao(self.vinculo)[-1]
        self.assertGreater(nova['id'], anterior['id'])
        with self.assertRaises(ValueError):
            self.banco.excluir_parcela_negociacao(anterior['id'], self.vinculo)
        with self.banco.conexao() as con:
            dados = con.execute('SELECT dados_json FROM historico_parcelas_excluidas WHERE parcela_id=?', (anterior['id'],)).fetchone()[0]
            self.assertEqual(json.loads(dados), anterior)
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertTrue(any(e['tipo'] == 'Parcela excluída' for e in self.banco.linha_tempo(self.cliente)))
        self.assertIn(nova, self.banco.parcelas_negociacao(self.vinculo))

    def test_confirmacao_antiga_rejeita_parcela_alterada(self):
        self.acordo()
        p = self.banco.parcelas_negociacao(self.vinculo)[0]
        assinatura = self.banco.assinatura_parcela(p)
        self.banco.salvar_parcela_negociacao(self.vinculo, p['numero'], 150, p['vencimento'], p['id'])
        with self.assertRaisesRegex(ValueError, 'mudou'):
            self.banco.excluir_parcela_negociacao(p['id'], self.vinculo, assinatura)
        self.assertEqual(len(self.banco.parcelas_negociacao(self.vinculo)), 3)

    def test_reducao_acordo_preserva_parcelas_removidas_e_nao_reusa_ids(self):
        self.acordo()
        antigas = self.banco.parcelas_negociacao(self.vinculo)
        self.acordo(1)
        with self.banco.conexao() as con:
            historico = [json.loads(r[0]) for r in con.execute('SELECT dados_json FROM historico_parcelas_excluidas ORDER BY parcela_id')]
        self.assertEqual(historico, antigas[1:])
        self.acordo(3)
        novas = self.banco.parcelas_negociacao(self.vinculo)
        self.assertEqual(novas[0]['id'], antigas[0]['id'])
        self.assertTrue(all(p['id'] > antigas[-1]['id'] for p in novas[1:]))

    def test_falha_de_historico_reverte_exclusao_e_snapshot(self):
        self.acordo()
        antigas = self.banco.parcelas_negociacao(self.vinculo)
        with self.banco.conexao() as con:
            con.execute("""CREATE TRIGGER bloquear_historico BEFORE INSERT ON eventos_cliente
                WHEN NEW.tipo='Parcela excluída' BEGIN SELECT RAISE(ABORT,'falha simulada'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.banco.excluir_parcela_negociacao(antigas[-1]['id'], self.vinculo)
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo), antigas)
        with self.banco.conexao() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM historico_parcelas_excluidas').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
