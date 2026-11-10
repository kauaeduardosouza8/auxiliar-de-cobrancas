import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from PySide6.QtCore import QSettings

from database import Banco
from qml_backend import InterfaceBackend


class RetiradaCartasTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.banco = Banco(Path(self.tmp.name) / 'cartas.db', criar_se_ausente=True)
        self.backend = InterfaceBackend(self.banco, config=QSettings(
            str(Path(self.tmp.name) / 'interface.ini'), QSettings.IniFormat))
        self.cliente = self.banco.salvar_cliente('CARTA', 'CLIENTE TESTE', telefone='11999998888')
        self.vinculos = []
        for i in range(1, 5):
            lista = self.banco.criar_listagem(f'Listagem {i}', f'2026-0{i}-15')
            self.banco.adicionar_cliente_listagem(lista, self.cliente)
            self.vinculos.append(self.banco.clientes_da_listagem(lista)[0]['vinculo_id'])
        self.alvo, self.outra_carta, self.spc, self.negociacao = self.vinculos
        self.banco.registrar_carta(self.alvo, '2026-07-01')
        self.banco.registrar_carta(self.outra_carta, '2026-07-02')
        self.banco.registrar_spc(self.spc, '2026-07-03')
        self.banco.salvar_negociacao(self.negociacao, 100, quantidade=2,
                                    primeiro_vencimento='2026-08-01', data_negociacao='2026-07-04')

    def tearDown(self):
        self.tmp.cleanup()

    def registros(self, tabela):
        with self.banco.conexao() as con:
            return [dict(row) for row in con.execute(f'SELECT * FROM {tabela} ORDER BY id')]

    def test_retira_apenas_vinculo_escolhido_sem_apagar_dados(self):
        self.banco.excluir_da_listagem(self.alvo, 'Outro', 'Observação preservada')
        self.banco.registrar_pagamento_detectado(self.alvo, '2026-07-10')
        tabelas = ['clientes', 'listagens', 'listagem_clientes', 'negociacoes',
                   'negociacao_parcelas', 'historico_pagamentos', 'cobrancas_enviadas']
        antes = {t: self.registros(t) for t in tabelas}
        eventos = self.registros('eventos_cliente')
        self.assertTrue(self.banco.retirar_de_cartas_enviadas(self.alvo, 'Acompanhamento encerrado'))
        next(r for r in antes['listagem_clientes'] if r['id'] == self.alvo)['etapa_cobranca'] = 'cobranca'
        self.assertEqual({t: self.registros(t) for t in tabelas}, antes)
        depois = self.registros('eventos_cliente')
        self.assertEqual(depois[:-1], eventos)
        self.assertEqual(depois[-1]['vinculo_id'], self.alvo)
        self.assertIn('Acompanhamento encerrado', depois[-1]['descricao'])
        self.assertIn('2026-07-01', depois[-1]['descricao'])
        self.assertEqual([r['vinculo_id'] for r in self.banco.painel_acompanhamento('carta_enviada')],
                         [self.outra_carta])
        timeline = self.banco.linha_tempo(self.cliente)
        self.assertTrue(any(e['tipo'] == 'Carta' and e['listagem'] == 'Listagem 1' for e in timeline))
        self.assertTrue(any(e['tipo'] == 'Retirada de Cartas enviadas' and e['listagem'] == 'Listagem 1'
                            for e in timeline))

    def test_registro_inexistente_ou_outra_etapa_nao_e_alterado(self):
        antes = self.registros('listagem_clientes')
        for alvo in [0, 999999, self.spc, self.negociacao]:
            with self.subTest(alvo=alvo), self.assertRaisesRegex(ValueError, 'não está mais'):
                self.banco.retirar_de_cartas_enviadas(alvo)
        self.assertEqual(self.registros('listagem_clientes'), antes)
        self.banco.retirar_de_cartas_enviadas(self.alvo)
        eventos = self.registros('eventos_cliente')
        with self.assertRaises(ValueError):
            self.banco.retirar_de_cartas_enviadas(self.alvo)
        self.assertEqual(self.registros('eventos_cliente'), eventos)

    def test_falha_no_historico_desfaz_retirada(self):
        antes = self.registros('listagem_clientes')
        with self.banco.conexao() as con:
            con.execute("""CREATE TRIGGER falha_retirada BEFORE INSERT ON eventos_cliente
                WHEN NEW.tipo='Retirada de Cartas enviadas'
                BEGIN SELECT RAISE(ABORT, 'Falha simulada'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'Falha simulada'):
            self.banco.retirar_de_cartas_enviadas(self.alvo)
        self.assertEqual(self.registros('listagem_clientes'), antes)

    def test_backend_atualiza_etapa_contagem_central_e_permite_registrar_nova_carta(self):
        self.backend.carregarEtapaOperacional('cartas')
        self.backend.abrirCentralAcoes(self.alvo)
        self.assertEqual(self.backend.operacionalMetricas['total'], 2)
        self.assertTrue(self.backend.retirarClienteCartas(self.alvo, ''))
        self.assertEqual(self.backend.operacionalMetricas['total'], 1)
        self.assertEqual(self.backend.centralCliente['etapa'], 'cobranca')
        self.assertFalse(self.backend.retirarClienteCartas(self.alvo, 'Repetido'))
        self.assertTrue(self.backend.registrarCartaCentral('2026-08-31', 25))
        self.assertEqual(self.backend.operacionalMetricas['total'], 2)
        self.assertEqual(self.backend.centralCliente['etapa'], 'carta_enviada')
        with self.banco.conexao() as con:
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])


class SugestoesCobrancaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.arquivo = Path(self.tmp.name) / 'sugestoes.db'
        self.banco = Banco(self.arquivo, criar_se_ausente=True)
        self.cliente = self.banco.salvar_cliente('SUG-1', 'CLIENTE SUGESTÃO')

    def vinculo(self, referencia):
        lista = self.banco.criar_listagem(referencia, referencia)
        self.banco.adicionar_cliente_listagem(lista, self.cliente)
        return self.banco.clientes_da_listagem(lista)[0]['vinculo_id']

    def ids(self, etapa, hoje):
        return [item['vinculo_id'] for item in self.banco.sugestoes_cobranca(etapa, hoje)]

    def test_carta_usa_quatro_meses_completos_da_listagem_em_aberto_mais_antiga(self):
        atual = self.vinculo('2026-02-01')
        antiga = self.vinculo('2025-10-31')
        paga = self.vinculo('2025-09-30')
        self.banco.excluir_da_listagem(paga, 'Pagamento total', '')
        self.assertEqual(self.ids('carta_enviada', date(2026, 2, 27)), [])
        hoje = date(2026, 2, 28)
        self.assertEqual(self.ids('carta_enviada', hoje), [antiga])
        with self.assertRaisesRegex(ValueError, 'deixou de estar disponível'):
            self.banco.resolver_sugestao_cobranca('carta_enviada', atual, hoje=hoje)
        self.assertEqual(self.banco.resolver_sugestao_cobranca(
            'carta_enviada', antiga, data_registro='2026-02-28', hoje=hoje), '2026-03-25')
        self.assertEqual(self.ids('carta_enviada', date(2026, 7, 1)), [])
        self.assertEqual([item['vinculo_id'] for item in self.banco.painel_acompanhamento('carta_enviada')],
                         [antiga])

    def test_descarte_persiste_sem_transferir_sugestao_para_outro_vinculo(self):
        antiga = self.vinculo('2025-10-15')
        outra = self.vinculo('2025-11-15')
        hoje = date(2026, 5, 20)
        self.banco.resolver_sugestao_cobranca('carta_enviada', antiga, hoje=hoje)
        self.banco = Banco(self.arquivo)
        self.assertEqual(self.ids('carta_enviada', hoje), [])
        self.assertEqual(self.banco.painel_acompanhamento(vinculo_id=antiga)[0]['status'], 'em_aberto')
        self.banco.excluir_da_listagem(antiga, 'Pagamento total', '')
        self.assertEqual(self.ids('carta_enviada', hoje), [outra])

    def test_spc_exige_carta_em_aberto_com_prazo_atingido_e_deduplica_por_cliente(self):
        antiga = self.vinculo('2025-10-15')
        outra = self.vinculo('2025-11-15')
        self.assertEqual(self.ids('spc', date(2026, 5, 1)), [])
        self.banco.registrar_carta(antiga, '2026-04-01', 12)
        self.banco.registrar_carta(outra, '2026-04-01', 12)
        self.assertEqual(self.ids('spc', date(2026, 4, 12)), [])
        hoje = date(2026, 4, 13)
        self.assertEqual(self.ids('spc', hoje), [antiga])
        self.banco.excluir_da_listagem(antiga, 'Pagamento total', '')
        with self.assertRaisesRegex(ValueError, 'deixou de estar disponível'):
            self.banco.resolver_sugestao_cobranca('spc', antiga, data_registro='2026-04-13', hoje=hoje)
        self.assertEqual(self.ids('spc', hoje), [outra])
        self.banco.resolver_sugestao_cobranca('spc', outra, data_registro='2026-04-13', hoje=hoje)
        self.banco.restaurar_na_listagem(antiga)
        self.assertEqual(self.ids('spc', hoje), [])
        spc = self.banco.painel_acompanhamento('spc')
        self.assertEqual([(item['vinculo_id'], item['carta_enviada_em']) for item in spc],
                         [(outra, '2026-04-01')])


if __name__ == '__main__':
    unittest.main()
