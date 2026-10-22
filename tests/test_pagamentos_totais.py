import os
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSettings

from database import Banco
from qml_backend import InterfaceBackend


class PagamentosTotaisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.anterior = os.environ.get('AUXILIAR_COBRANCAS_BACKUPS')
        os.environ['AUXILIAR_COBRANCAS_BACKUPS'] = str(Path(self.tmp.name) / 'backups')
        self.banco = Banco(Path(self.tmp.name) / 'teste.db', criar_se_ausente=True)
        self.cliente = self.banco.salvar_cliente('00123', 'CLIENTE QUITADO')

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop('AUXILIAR_COBRANCAS_BACKUPS', None)
        else:
            os.environ['AUXILIAR_COBRANCAS_BACKUPS'] = self.anterior
        self.tmp.cleanup()

    def vinculo(self, nome, referencia='2026-06-01'):
        listagem = self.banco.criar_listagem(nome, referencia)
        self.banco.adicionar_cliente_listagem(listagem, self.cliente)
        return self.banco.clientes_da_listagem(listagem)[0]['vinculo_id']

    def pagamento(self, vinculo, tipo='total', dia=None):
        self.banco.registrar_pagamento_detectado(vinculo, dia or date.today().isoformat())
        with self.banco.conexao() as con:
            pid = con.execute('SELECT MAX(id) FROM historico_pagamentos WHERE vinculo_id=?', (vinculo,)).fetchone()[0]
        if tipo != 'detectado':
            self.assertTrue(self.banco.classificar_pagamento_central(pid, tipo))
        return pid

    def test_exige_total_em_todos_vinculos_e_agrupa_sem_perder_datas(self):
        novo = self.vinculo('Julho', '2026-07-01')
        antigo = self.vinculo('Junho')
        self.pagamento(novo)
        self.assertEqual(self.banco.pagamentos_totais(), [])
        pid = self.pagamento(antigo, 'parcial')
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.assertTrue(self.banco.reclassificar_pagamento_central(pid, 'total'))
        config = QSettings(str(Path(self.tmp.name) / 'teste.ini'), QSettings.IniFormat)
        backend = InterfaceBackend(self.banco, config=config)
        self.assertEqual(len(backend.pagamentosTotais), 1)
        cliente = backend.pagamentosTotais[0]
        self.assertEqual(cliente['codigo'], '00123')
        self.assertEqual([l['nome'] for l in cliente['listagens']], ['Junho', 'Julho'])
        self.assertTrue(all(l['confirmadoEm'] != 'Não informada' for l in cliente['listagens']))
        self.assertTrue(backend.reclassificarPagamento(pid, 'parcial'))
        self.assertEqual(backend.pagamentosTotais, [])

    def test_recorte_inicial_exclui_antigos_e_respeita_data_da_correcao(self):
        vinculo = self.vinculo('Histórico')
        pid = self.pagamento(vinculo, 'parcial')
        inicio = datetime.now() - timedelta(days=20)
        correcao = inicio + timedelta(hours=2)
        with self.banco.conexao() as con:
            con.execute('UPDATE historico_pagamentos SET analisado_em=? WHERE id=?', (inicio.isoformat(timespec='seconds'), pid))
        self.banco.reclassificar_pagamento_central(pid, 'total', agora=correcao)
        self.assertEqual(self.banco.pagamentos_classificados(), [])
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.assertTrue(any(e['tipo'] == 'Pagamento' for e in self.banco.linha_tempo(self.cliente)))
        with self.banco.conexao() as con:
            con.execute('UPDATE historico_reclassificacoes_pagamento SET alterado_em=? WHERE pagamento_id=?',
                        (datetime.now().isoformat(timespec='seconds'), pid))
        self.assertEqual(len(self.banco.pagamentos_totais()), 1)
        with self.banco.conexao() as con:
            con.execute('UPDATE historico_pagamentos SET analisado_em=NULL WHERE id=?', (pid,))
            con.execute('DELETE FROM historico_reclassificacoes_pagamento WHERE pagamento_id=?', (pid,))
        config = QSettings(str(Path(self.tmp.name) / 'teste.ini'), QSettings.IniFormat)
        backend = InterfaceBackend(self.banco, config=config)
        self.assertEqual(backend.pagamentosTotais, [])

    def test_arquivamento_ocultacao_e_exclusao_manual_nao_comprovam_pagamento(self):
        self.pagamento(self.vinculo('Paga'))
        pendente = self.vinculo('Oculta e arquivada')
        self.banco.excluir_da_listagem(pendente, 'Pagamento', 'Exclusão manual')
        with self.banco.conexao() as con:
            con.execute('UPDATE listagens SET arquivada=1,visivel_listagens=0 WHERE id=(SELECT listagem_id FROM listagem_clientes WHERE id=?)', (pendente,))
        self.assertEqual(self.banco.pagamentos_totais(), [])

    def test_nova_ocorrencia_pendente_ou_parcial_retira_cliente(self):
        vinculo = self.vinculo('SPC')
        self.banco.registrar_spc(vinculo, '2026-06-01')
        self.pagamento(vinculo, dia='2026-06-02')
        self.assertEqual(len(self.banco.pagamentos_totais()), 1)
        pid = self.pagamento(vinculo, 'detectado', '2026-06-03')
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.banco.classificar_pagamento_central(pid, 'parcial')
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.banco.reclassificar_pagamento_central(pid, 'total')
        self.assertEqual(len(self.banco.pagamentos_totais()[0]['listagens']), 1)
        # Nova listagem sem confirmação também retira o cliente da conferência.
        self.vinculo('Nova dívida')
        self.assertEqual(self.banco.pagamentos_totais(), [])

    def test_sem_pagamento_e_nao_realizado_nao_entram(self):
        vinculo = self.vinculo('Sem pagamento')
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.pagamento(vinculo, 'nao_realizado')
        self.assertEqual(self.banco.pagamentos_totais(), [])

    def test_totais_arquivados_permanecem_e_clientes_homonimos_sao_distintos(self):
        vinculo = self.vinculo('Quitada arquivada')
        primeiro = self.pagamento(vinculo)
        self.cliente = self.banco.salvar_cliente('00456', 'CLIENTE QUITADO')
        segundo = self.pagamento(self.vinculo('Outra listagem'))
        with self.banco.conexao() as con:
            con.execute('UPDATE listagens SET arquivada=1,visivel_listagens=0')
            con.execute('UPDATE historico_pagamentos SET analisado_em=? WHERE id=?', ((datetime.now()-timedelta(days=1)).isoformat(timespec='seconds'), primeiro))
            con.execute('UPDATE historico_pagamentos SET analisado_em=? WHERE id=?', (datetime.now().isoformat(timespec='seconds'), segundo))
        resultado = self.banco.pagamentos_totais()
        self.assertEqual([item['codigo_erp'] for item in resultado], ['00456', '00123'])
        self.assertTrue(all(len(item['listagens']) == 1 for item in resultado))
        with self.banco.conexao() as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_corte_inclui_cinco_dias_e_nao_avanca_ao_reabrir(self):
        pid = self.pagamento(self.vinculo('Recorte inicial'))
        corte = self.banco.inicio_controle_liberacoes()
        self.assertEqual(corte, (date.today()-timedelta(days=4)).isoformat())
        with self.banco.conexao() as con:
            con.execute('UPDATE historico_pagamentos SET analisado_em=? WHERE id=?',
                        ((datetime.fromisoformat(corte)-timedelta(seconds=1)).isoformat(), pid))
        self.assertEqual(self.banco.pagamentos_totais(), [])
        with self.banco.conexao() as con:
            con.execute('UPDATE historico_pagamentos SET analisado_em=? WHERE id=?', (corte+'T00:00:00', pid))
        self.assertEqual(len(self.banco.pagamentos_totais()), 1)
        with patch('database.datetime', wraps=datetime) as relogio:
            relogio.now.return_value = datetime.now()+timedelta(days=30)
            reaberto = Banco(self.banco.caminho)
            self.assertEqual(reaberto.inicio_controle_liberacoes(), corte)
            self.assertEqual(len(reaberto.pagamentos_totais()), 1)

    def test_liberacao_persistente_auditavel_sem_alterar_pagamentos(self):
        self.pagamento(self.vinculo('Listagem conferida'))
        config = QSettings(str(Path(self.tmp.name) / 'teste.ini'), QSettings.IniFormat)
        backend = InterfaceBackend(self.banco, config=config)
        registro = backend.pagamentosTotais[0]
        with self.banco.conexao() as con:
            antes = [tuple(r) for r in con.execute('SELECT * FROM historico_pagamentos')]
        self.assertTrue(backend.marcarCreditoLiberado(self.cliente, registro['estadoPagamentos']))
        self.assertEqual(backend.pagamentosTotais, [])
        reaberto = Banco(self.banco.caminho)
        self.assertEqual(reaberto.pagamentos_totais(), [])
        self.assertFalse(reaberto.marcar_credito_liberado(self.cliente, registro['estadoPagamentos']))
        eventos = [e for e in reaberto.linha_tempo(self.cliente) if e['tipo']=='Crédito liberado']
        self.assertEqual(len(eventos), 1)
        self.assertIn('Listagem conferida', eventos[0]['descricao'])
        self.assertIn('00123', eventos[0]['descricao'])
        self.assertTrue(eventos[0]['ocorrido_em'])
        with reaberto.conexao() as con:
            self.assertEqual([tuple(r) for r in con.execute('SELECT * FROM historico_pagamentos')], antes)
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_reclassificacao_e_nova_quitacao_exigem_nova_liberacao(self):
        pid = self.pagamento(self.vinculo('Primeira dívida'))
        estado = self.banco.pagamentos_totais()[0]['estado_pagamentos']
        self.banco.marcar_credito_liberado(self.cliente, estado)
        self.banco.reclassificar_pagamento_central(pid, 'parcial')
        self.assertEqual(self.banco.pagamentos_totais(), [])
        self.banco.reclassificar_pagamento_central(pid, 'total')
        novo = self.banco.pagamentos_totais()[0]['estado_pagamentos']
        self.assertNotEqual(novo, estado)
        self.assertTrue(self.banco.marcar_credito_liberado(self.cliente, novo))
        self.pagamento(self.vinculo('Nova dívida'))
        self.assertEqual(len(self.banco.pagamentos_totais()), 1)
        self.assertEqual(len([e for e in self.banco.linha_tempo(self.cliente) if e['tipo']=='Crédito liberado']), 2)

    def test_confirmacao_desatualizada_e_falha_na_gravacao_nao_marcam_liberacao(self):
        pid = self.pagamento(self.vinculo('Confirmar'))
        estado = self.banco.pagamentos_totais()[0]['estado_pagamentos']
        self.banco.reclassificar_pagamento_central(pid, 'parcial')
        with self.assertRaisesRegex(ValueError, 'mudaram'):
            self.banco.marcar_credito_liberado(self.cliente, estado)
        self.banco.reclassificar_pagamento_central(pid, 'total')
        novo = self.banco.pagamentos_totais()[0]['estado_pagamentos']
        with self.assertRaisesRegex(ValueError, 'mudaram'):
            self.banco.marcar_credito_liberado(self.cliente, estado)
        with self.banco.conexao() as con:
            con.execute("CREATE TRIGGER falhar_liberacao BEFORE INSERT ON liberacoes_credito BEGIN SELECT RAISE(ABORT,'falha simulada'); END")
        with self.assertRaisesRegex(Exception, 'falha simulada'):
            self.banco.marcar_credito_liberado(self.cliente, novo)
        self.assertEqual(len(self.banco.pagamentos_totais()), 1)
        self.assertFalse(any(e['tipo']=='Crédito liberado' for e in self.banco.linha_tempo(self.cliente)))

    def test_inicializacao_do_controle_preserva_base_e_e_idempotente(self):
        self.pagamento(self.vinculo('Pagamento preservado'))
        tabelas = ('clientes','listagens','listagem_clientes','historico_pagamentos','eventos_cliente')
        with self.banco.conexao() as con:
            antes = {t: [tuple(r) for r in con.execute('SELECT * FROM '+t)] for t in tabelas}
            con.execute('DROP TABLE liberacoes_credito')
            con.execute('DROP TABLE controle_liberacoes_credito')
        migrado = Banco(self.banco.caminho)
        corte = migrado.inicio_controle_liberacoes()
        self.assertTrue(list((Path(self.tmp.name)/'manuais').glob('antes_controle_liberacoes_*.db')))
        reaberto = Banco(self.banco.caminho)
        self.assertEqual(reaberto.inicio_controle_liberacoes(), corte)
        with reaberto.conexao() as con:
            self.assertEqual({t: [tuple(r) for r in con.execute('SELECT * FROM '+t)] for t in tabelas}, antes)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM controle_liberacoes_credito').fetchone()[0], 1)
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])


if __name__ == '__main__':
    unittest.main()
