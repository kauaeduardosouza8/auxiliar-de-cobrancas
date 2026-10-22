import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings
from database import Banco
from qml_backend import InterfaceBackend


class AgendamentoParcelaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.banco = Banco(self.path / 'teste.db', criar_se_ausente=True)
        cliente = self.banco.salvar_cliente('AGENDA', 'CLIENTE AGENDAMENTO')
        self.lista = self.banco.criar_listagem('Acordo', '2026-08-01')
        self.banco.adicionar_cliente_listagem(self.lista, cliente)
        self.vinculo = self.banco.clientes_da_listagem(self.lista)[0]['vinculo_id']
        self.banco.salvar_negociacao(self.vinculo, 300, quantidade=3, primeiro_vencimento='2026-08-05')
        self.parcelas = self.banco.parcelas_negociacao(self.vinculo)
        self.p1, self.p2, self.p3 = [p['id'] for p in self.parcelas]

    def linha(self):
        return self.banco.clientes_da_listagem(self.lista)[0]

    def test_vinculo_vencimento_historico_e_reagendamento(self):
        self.banco.agendar_parcela_negociacao(self.p2, '2026-10-08', 'Primeiro contato', self.vinculo)
        depois = self.banco.parcelas_negociacao(self.vinculo)
        self.assertEqual(depois[0], self.parcelas[0])
        self.assertEqual(depois[1]['vencimento'], self.parcelas[1]['vencimento'])
        self.assertEqual(depois[1]['agendado_para'], '2026-10-08')
        self.assertEqual(self.linha()['agendado_para'], '2026-10-08')
        self.banco.agendar_parcela_negociacao(self.p2, '2026-10-10', 'Cliente pediu alteração')
        self.assertEqual(self.linha()['agendado_para'], '2026-10-10')
        with self.banco.conexao() as con:
            eventos = con.execute("SELECT descricao FROM eventos_cliente WHERE tipo='Agendamento de parcela'").fetchall()
            self.assertEqual(len(eventos), 2)
            self.assertIn('2026-10-08', eventos[-1][0])
            self.assertIn('Primeiro contato', eventos[-1][0])
            self.assertEqual(con.execute('SELECT COUNT(*) FROM promessas_pagamento').fetchone()[0], 0)

    def test_mais_proximo_coexiste_com_promessa_e_pagamento_encerra_so_parcela(self):
        self.banco.agendar_parcela_negociacao(self.p1, '2026-09-10')
        self.banco.agendar_parcela_negociacao(self.p2, '2026-10-10')
        self.banco.salvar_promessa(self.vinculo, '2026-09-20', observacao='Compromisso geral')
        self.assertEqual(self.linha()['agendado_para'], '2026-09-10')
        self.banco.marcar_parcela_paga(self.p1, True, '2026-09-10')
        self.assertEqual(self.linha()['agendado_para'], '2026-09-20')
        self.assertIsNone(self.banco.parcelas_negociacao(self.vinculo)[0]['agendado_para'])
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo)[1]['agendado_para'], '2026-10-10')
        self.banco.marcar_parcela_paga(self.p1, False)
        self.assertIsNone(self.banco.parcelas_negociacao(self.vinculo)[0]['agendado_para'])

    def test_validacoes_nao_modificam_dados(self):
        for data in ('', '2026-02-30'):
            with self.assertRaises(ValueError):
                self.banco.agendar_parcela_negociacao(self.p1, data)
        with self.assertRaisesRegex(ValueError, 'nesta negociação'):
            self.banco.agendar_parcela_negociacao(self.p1, '2026-09-10', vinculo_id=self.vinculo + 1)
        self.banco.marcar_parcela_paga(self.p1, True)
        with self.assertRaisesRegex(ValueError, 'em aberto'):
            self.banco.agendar_parcela_negociacao(self.p1, '2026-09-10')
        self.banco.arquivar_negociacao(self.vinculo, 'Teste')
        with self.assertRaisesRegex(ValueError, 'Restaure'):
            self.banco.agendar_parcela_negociacao(self.p2, '2026-09-10')
        self.assertIsNone(self.linha()['agendado_para'])

    def test_edicao_preserva_agendamento_e_exclusao_exige_cancelamento(self):
        self.banco.agendar_parcela_negociacao(self.p3, '2026-12-10')
        with self.assertRaisesRegex(ValueError, 'Cancele'):
            self.banco.salvar_negociacao(self.vinculo, 200, quantidade=2, primeiro_vencimento='2026-08-05')
        with self.assertRaisesRegex(ValueError, 'Cancele'):
            self.banco.excluir_parcela_negociacao(self.p3)
        self.banco.salvar_parcela_negociacao(self.vinculo, 4, 100, '2026-11-15', self.p3)
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo)[2]['agendado_para'], '2026-12-10')
        self.assertIn('nº 4', self.linha()['agendamento_observacao'])
        self.banco.cancelar_agendamento_parcela(self.p3)
        self.assertIsNone(self.linha()['agendado_para'])
        self.assertTrue(self.banco.excluir_parcela_negociacao(self.p3))

    def test_arquivamento_e_restauracao_e_quitacao(self):
        self.banco.agendar_parcela_negociacao(self.p1, '2026-09-10')
        self.banco.arquivar_negociacao(self.vinculo, 'Teste')
        self.assertIsNone(self.linha()['agendado_para'])
        self.banco.restaurar_negociacao(self.vinculo)
        self.assertEqual(self.linha()['agendado_para'], '2026-09-10')
        for parcela in (self.p1, self.p2, self.p3):
            self.banco.marcar_parcela_paga(parcela, True)
        self.assertEqual(self.banco.negociacao(self.vinculo)['status'], 'arquivada')
        self.assertIsNone(self.linha()['agendado_para'])

    def test_migracao_cria_backup_sem_alterar_parcelas_anteriores(self):
        with self.banco.conexao() as con:
            for campo in ('agendado_para', 'agendamento_observacao'):
                con.execute(f'ALTER TABLE negociacao_parcelas DROP COLUMN {campo}')
        with patch('database.pasta_backups', return_value=self.path / 'backups' / 'automaticos'):
            migrado = Banco(self.banco.caminho, criar_se_ausente=True)
            self.assertEqual(migrado.parcelas_negociacao(self.vinculo), self.parcelas)
            Banco(self.banco.caminho, criar_se_ausente=True)
        backups = list((self.path / 'backups' / 'manuais').glob('antes_agendamento_parcelas_*.db'))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_backend_atualiza_tabelas_e_recusa_parcela_de_outro_vinculo(self):
        config = QSettings(str(self.path / 'interface.ini'), QSettings.IniFormat)
        backend = InterfaceBackend(self.banco, config=config)
        backend.abrirListagem(self.lista)
        backend.carregarEtapaOperacional('negociacoes')
        backend.abrirCentralAcoes(self.vinculo)
        self.assertTrue(backend.agendarParcelaCentral(self.p2, '2026-10-08', 'Combinado'))
        self.assertEqual(backend.centralParcelas[1]['agendadoBr'], '08/10/2026')
        self.assertEqual(backend.centralCliente['agendadoPara'], '2026-10-08')
        self.assertEqual(backend.clientesListagem[0]['agendadoIso'], '2026-10-08')
        self.assertTrue(backend.cancelarAgendamentoParcelaCentral(self.p2))
        self.assertEqual(backend.centralParcelas[1]['agendadoIso'], '')
        backend._central_cliente['vinculoId'] = self.vinculo + 1
        self.assertFalse(backend.agendarParcelaCentral(self.p2, '2026-10-08', ''))
