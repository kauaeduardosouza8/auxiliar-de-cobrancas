import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QSettings

from database import Banco
from qml_backend import InterfaceBackend


class NegociacoesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.banco = Banco(Path(self.tmp.name) / 'teste.db', criar_se_ausente=True)
        self.config = QSettings(str(Path(self.tmp.name) / 'teste.ini'), QSettings.IniFormat)
        self.backend = InterfaceBackend(self.banco, config=self.config)
        self.cliente = self.banco.salvar_cliente('NEG', 'CLIENTE TESTE')
        self.v1 = self.vinculo(self.cliente, '2026-06-15')
        self.v2 = self.vinculo(self.cliente, '2026-07-15')

    def tearDown(self):
        self.tmp.cleanup()

    def vinculo(self, cliente, data):
        lista = self.banco.criar_listagem(data, data)
        self.banco.adicionar_cliente_listagem(lista, cliente)
        return self.banco.clientes_da_listagem(lista)[0]['vinculo_id']

    def acordo(self, vinculo, total=100, quantidade=3):
        return self.banco.salvar_negociacao(vinculo, total, quantidade=quantidade,
                                           primeiro_vencimento='2026-01-31', data_negociacao='2026-01-10')

    def duplicata_legada(self):
        self.acordo(self.v1)
        # Reproduz base antiga, anterior à proteção entre listagens.
        with self.banco.conexao() as con:
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='cobranca' WHERE id=?", (self.v1,))
        self.acordo(self.v2)
        with self.banco.conexao() as con:
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='negociacao' WHERE id=?", (self.v1,))

    def test_nova_negociacao_consulta_listagens_e_cria_sem_central(self):
        por_cpf = self.banco.salvar_cliente('CPF', 'CLIENTE CPF', cpf='123.456.789-00')
        self.assertEqual([r['id'] for r in self.backend.buscarClientesNovaNegociacao('123.456.789-00')], [por_cpf])
        encontrados = self.backend.buscarClientesNovaNegociacao('NEG')
        self.assertIn(self.cliente, [r['id'] for r in encontrados])
        contexto = self.backend.prepararNovaNegociacao(self.cliente)
        self.assertEqual([r['vinculoId'] for r in contexto['listagens']], [self.v2, self.v1])
        self.assertTrue(all(r['elegivel'] for r in contexto['listagens']))
        self.assertIsNone(self.banco.negociacao(self.v1))
        resultado = self.backend.criarNegociacaoOperacional(self.cliente, self.v1, '100,00', 3, '2026-09-30', '2026-09-11')
        self.assertTrue(resultado['ok'], resultado)
        parcelas = self.banco.parcelas_negociacao(self.v1)
        self.assertEqual(len(parcelas), 3)
        self.assertAlmostEqual(sum(p['valor'] for p in parcelas), 100)
        self.assertIsNone(self.banco.negociacao(self.v2))
        self.assertEqual(self.backend.operacionalChave, 'negociacoes')
        self.assertFalse(self.backend.centralAberta)

    def test_nova_negociacao_recusa_acordo_duplicado_e_preserva_parcelas(self):
        self.acordo(self.v1)
        antes = self.banco.parcelas_negociacao(self.v1)
        contexto = self.backend.prepararNovaNegociacao(self.cliente)
        self.assertIn('já possui', contexto['erro'])
        self.assertFalse(any(r['elegivel'] for r in contexto['listagens']))
        for vinculo in (self.v1, self.v2):
            resultado = self.backend.criarNegociacaoOperacional(self.cliente, vinculo, '900', 9, '2026-09-30', '2026-09-11')
            self.assertFalse(resultado['ok'])
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), antes)
        self.assertIsNone(self.banco.negociacao(self.v2))

    def test_nova_negociacao_revalida_cliente_exclusao_e_arquivamento(self):
        outro = self.banco.salvar_cliente('OUTRO', 'OUTRO CLIENTE')
        resultado = self.backend.criarNegociacaoOperacional(outro, self.v1, '100', 2, '2026-09-30', '2026-09-11')
        self.assertFalse(resultado['ok'])
        self.banco.excluir_da_listagem(self.v1, 'Outro', 'Teste')
        with self.banco.conexao() as con:
            con.execute('UPDATE listagens SET arquivada=1 WHERE id=(SELECT listagem_id FROM listagem_clientes WHERE id=?)', (self.v2,))
        contexto = self.backend.prepararNovaNegociacao(self.cliente)
        self.assertEqual(len(contexto['listagens']), 2)
        self.assertFalse(any(r['elegivel'] for r in contexto['listagens']))
        for vinculo in (self.v1, self.v2):
            self.assertFalse(self.backend.criarNegociacaoOperacional(self.cliente, vinculo, '100', 2, '2026-09-30', '2026-09-11')['ok'])
            self.assertIsNone(self.banco.negociacao(vinculo))
        self.assertIn('nenhuma listagem', self.backend.prepararNovaNegociacao(outro)['erro'])

    def test_nova_negociacao_simultanea_no_mesmo_vinculo_nao_sobrescreve(self):
        def criar(total):
            try:
                self.banco.salvar_negociacao(self.v1, total, quantidade=2,
                    primeiro_vencimento='2026-09-30', somente_nova=True, cliente_esperado=self.cliente)
                return total
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(criar, [100, 200]))
        salvos = [valor for valor in resultados if valor is not None]
        self.assertEqual(len(salvos), 1)
        self.assertEqual(self.banco.negociacao(self.v1)['valor_total'], salvos[0])

    def test_nova_negociacao_campos_invalidos_nao_gravam(self):
        for valor, qtd, vencimento in [('0', 2, '2026-09-30'), ('nan', 2, '2026-09-30'), ('100', 0, '2026-09-30'), ('100', 2, '2026-02-30')]:
            self.assertFalse(self.backend.criarNegociacaoOperacional(self.cliente, self.v1, valor, qtd, vencimento, '2026-09-11')['ok'])
            self.assertIsNone(self.banco.negociacao(self.v1))

    def test_bloqueia_duplicacao_mesmo_em_listagem_arquivada(self):
        self.acordo(self.v1)
        self.banco.excluir_listagem(self.banco.negociacao(self.v1)['listagem_id'])
        with self.assertRaisesRegex(ValueError, 'já possui'):
            self.acordo(self.v2)
        self.assertIsNone(self.banco.negociacao(self.v2))
        self.acordo(self.v1, 120)
        self.assertEqual(self.banco.negociacao(self.v1)['valor_total'], 120)

    def test_duas_gravacoes_simultaneas_criam_apenas_um_acordo(self):
        def salvar(vinculo):
            try:
                self.acordo(vinculo)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(salvar, [self.v1, self.v2])), [False, True])

    def test_arquivamento_de_duplicata_preserva_historico_e_corrige_indicadores(self):
        self.duplicata_legada()
        parcela = self.banco.parcelas_negociacao(self.v1)[0]
        self.banco.atualizar_pagamento_parcela(parcela['id'], '2026-02-01')
        parcelas = self.banco.parcelas_negociacao(self.v1)
        with self.banco.conexao() as con:
            vinculo = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (self.v1,)).fetchone())
        self.backend.carregarEtapaOperacional('negociacoes')
        self.assertEqual(self.backend.operacionalMetricas['duplicados'], 1)
        self.assertTrue(self.backend.arquivarNegociacaoOperacional(self.v1, 'Cadastro duplicado'))
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), parcelas)
        self.assertEqual(self.backend.operacionalMetricas['total'], 1)
        self.assertEqual(self.backend.operacionalMetricas['arquivadas'], 1)
        self.assertEqual(self.backend.operacionalMetricas['duplicados'], 0)
        self.assertEqual(self.banco.indicadores()['negociacoes'], 1)
        with self.banco.conexao() as con:
            depois = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (self.v1,)).fetchone())
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])
        vinculo['etapa_cobranca'] = 'cobranca'
        self.assertEqual(vinculo, depois)
        self.assertTrue(any(e['tipo'] == 'Negociação arquivada' for e in self.banco.linha_tempo(self.cliente)))
        self.assertFalse(self.backend.restaurarNegociacaoOperacional(self.v1))
        self.assertTrue(self.backend.arquivarNegociacaoOperacional(self.v2, 'Substituído'))
        self.assertTrue(self.backend.restaurarNegociacaoOperacional(self.v1))
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), parcelas)

    def test_arquivamento_exige_motivo_e_acesso_historico_funciona(self):
        self.acordo(self.v1)
        with self.assertRaises(ValueError):
            self.banco.arquivar_negociacao(self.v1, '')
        self.banco.excluir_listagem(self.banco.negociacao(self.v1)['listagem_id'])
        self.banco.arquivar_negociacao(self.v1, 'Duplicado')
        self.backend.abrirCentralAcoes(self.v1)
        self.assertEqual(self.backend.centralCliente['vinculoId'], self.v1)
        self.assertEqual(self.backend.centralNegociacao['status'], 'arquivada')
        self.assertEqual(self.banco.painel_acompanhamento('negociacao'), [])
        with self.assertRaises(ValueError):
            self.acordo(self.v1)
        self.banco.restaurar_negociacao(self.v1)
        self.assertEqual(len(self.banco.painel_acompanhamento('negociacao')), 1)

    def test_parcelas_nao_podem_ser_alteradas_por_outra_central_ou_arquivadas(self):
        self.acordo(self.v1)
        outra = self.banco.salvar_cliente('OUTRO', 'OUTRO CLIENTE')
        v3 = self.vinculo(outra, '2026-08-15')
        self.acordo(v3)
        parcela = self.banco.parcelas_negociacao(self.v1)[0]['id']
        original = self.banco.parcelas_negociacao(self.v1)
        self.backend.abrirCentralAcoes(v3)
        self.assertFalse(self.backend.pagarParcelaCentral(parcela, '2026-02-01'))
        self.assertFalse(self.backend.excluirParcelaCentral(parcela))
        self.assertFalse(self.backend.reabrirParcelaCentral(parcela))
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), original)
        self.banco.arquivar_negociacao(self.v1, 'Conferência')
        for alterar in [lambda: self.banco.excluir_parcela_negociacao(parcela),
                        lambda: self.banco.atualizar_pagamento_parcela(parcela, '2026-02-01'),
                        lambda: self.banco.marcar_parcela_paga(parcela, False)]:
            with self.assertRaises(ValueError):
                alterar()

    def test_valores_pequenos_nao_geram_parcela_zero_ou_negativa(self):
        self.acordo(self.v1, .08, 6)
        parcelas = self.banco.parcelas_negociacao(self.v1)
        self.assertTrue(all(p['valor'] > 0 for p in parcelas))
        self.assertEqual(round(sum(p['valor'] for p in parcelas), 2), .08)
        with self.assertRaises(ValueError):
            self.acordo(self.v1, .03, 6)
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), parcelas)

    def test_ultima_parcela_arquiva_somente_o_acordo_pago_e_preserva_dados(self):
        self.duplicata_legada()
        self.banco.excluir_da_listagem(self.v1, 'Outro', 'Preservar esta observação')
        parcelas = self.banco.parcelas_negociacao(self.v1)
        outro_acordo = self.banco.negociacao(self.v2)
        outras_parcelas = self.banco.parcelas_negociacao(self.v2)
        with self.banco.conexao() as con:
            vinculo = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (self.v1,)).fetchone())
        self.backend.carregarEtapaOperacional('negociacoes')
        self.backend.abrirCentralAcoes(self.v1)
        mensagens = []
        self.backend.mensagem.connect(lambda *args: mensagens.append(args))
        # Paga fora da ordem: somente a última pendência deve arquivar o acordo.
        for parcela in [parcelas[2], parcelas[0]]:
            self.assertTrue(self.backend.pagarParcelaCentral(parcela['id'], '2026-02-01'))
            self.assertEqual(self.banco.negociacao(self.v1)['status'], 'ativa')
        self.assertTrue(self.backend.pagarParcelaCentral(parcelas[1]['id'], '2026-02-02'))
        self.assertEqual(self.backend.centralNegociacao['status'], 'arquivada')
        self.assertEqual(self.backend.operacionalMetricas['total'], 1)
        self.assertEqual(self.backend.operacionalMetricas['arquivadas'], 1)
        self.assertEqual(self.backend.operacionalMetricas['duplicados'], 0)
        self.assertEqual(mensagens[-1][0], 'Negociação arquivada automaticamente')
        self.assertEqual(self.banco.negociacao(self.v2), outro_acordo)
        self.assertEqual(self.banco.parcelas_negociacao(self.v2), outras_parcelas)
        for original, paga in zip(parcelas, self.banco.parcelas_negociacao(self.v1)):
            self.assertEqual(paga['status'], 'paga')
            self.assertEqual(paga['pagamento_em'], '2026-02-02' if paga['numero'] == 2 else '2026-02-01')
            for campo in ['id', 'negociacao_id', 'numero', 'valor', 'vencimento']:
                self.assertEqual(original[campo], paga[campo])
        with self.banco.conexao() as con:
            depois = dict(con.execute('SELECT * FROM listagem_clientes WHERE id=?', (self.v1,)).fetchone())
            vinculo['etapa_cobranca'] = 'cobranca'
            self.assertEqual(vinculo, depois)
            self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(), [])
        eventos = [e for e in self.banco.linha_tempo(self.cliente) if e['tipo'] == 'Negociação arquivada']
        self.assertEqual(len(eventos), 1)
        self.assertIn('Arquivamento automático', eventos[0]['descricao'])
        self.assertEqual(eventos[0]['listagem'], '2026-06-15')

    def test_acordo_quitado_pode_ser_restaurado_para_corrigir_pagamento(self):
        self.acordo(self.v1, quantidade=1)
        parcela = self.banco.parcelas_negociacao(self.v1)[0]['id']
        self.assertTrue(self.banco.marcar_parcela_paga(parcela, data_pagamento='2026-02-01'))
        self.assertEqual(self.banco.negociacao(self.v1)['status'], 'arquivada')
        with self.assertRaisesRegex(ValueError, 'Restaure'):
            self.banco.marcar_parcela_paga(parcela, False)
        with self.assertRaisesRegex(ValueError, 'Restaure'):
            self.banco.atualizar_pagamento_parcela(parcela, '2026-02-02')
        self.banco.restaurar_negociacao(self.v1)
        self.assertTrue(self.banco.marcar_parcela_paga(parcela, False))
        self.assertEqual(self.banco.negociacao(self.v1)['status'], 'ativa')
        self.assertIsNone(self.banco.parcelas_negociacao(self.v1)[0]['pagamento_em'])
        self.assertTrue(self.banco.atualizar_pagamento_parcela(parcela, '2026-02-03'))
        self.assertEqual(self.banco.negociacao(self.v1)['status'], 'arquivada')
        eventos = [e for e in self.banco.linha_tempo(self.cliente) if e['tipo'] == 'Negociação arquivada']
        self.assertEqual(len(eventos), 2)

    def test_pagamento_e_arquivamento_revertem_juntos_se_historico_falhar(self):
        self.acordo(self.v1, quantidade=1)
        parcelas = self.banco.parcelas_negociacao(self.v1)
        acordo = self.banco.negociacao(self.v1)
        with self.banco.conexao() as con:
            con.execute("""CREATE TRIGGER falha_arquivamento BEFORE INSERT ON eventos_cliente
                WHEN NEW.tipo='Negociação arquivada'
                BEGIN SELECT RAISE(ABORT, 'Falha simulada no histórico'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'Falha simulada'):
            self.banco.atualizar_pagamento_parcela(parcelas[0]['id'], '2026-02-01')
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), parcelas)
        self.assertEqual(self.banco.negociacao(self.v1), acordo)
        self.assertEqual(len(self.banco.painel_acompanhamento('negociacao')), 1)

    def test_exclusao_de_parcelas_nao_e_confirmacao_de_pagamento(self):
        self.acordo(self.v1, quantidade=2)
        parcelas = self.banco.parcelas_negociacao(self.v1)
        self.banco.atualizar_pagamento_parcela(parcelas[0]['id'], '2026-02-01')
        self.banco.excluir_parcela_negociacao(parcelas[1]['id'])
        self.assertEqual(self.banco.negociacao(self.v1)['status'], 'ativa')
        self.banco.marcar_parcela_paga(parcelas[0]['id'], False)
        self.banco.excluir_parcela_negociacao(parcelas[0]['id'])
        self.assertEqual(self.banco.parcelas_negociacao(self.v1), [])
        self.assertEqual(self.banco.negociacao(self.v1)['status'], 'ativa')

    def test_parcela_paga_nao_perde_valor_e_duplicidade_manual_e_legivel(self):
        self.acordo(self.v1)
        parcela = self.banco.parcelas_negociacao(self.v1)[0]
        self.banco.atualizar_pagamento_parcela(parcela['id'], '2026-02-01')
        with self.assertRaisesRegex(ValueError, 'Reabra'):
            self.banco.salvar_parcela_negociacao(self.v1, 1, 200, '2026-02-10', parcela['id'])
        with self.assertRaisesRegex(ValueError, 'Já existe'):
            self.banco.salvar_parcela_negociacao(self.v1, 1, 200, '2026-02-10')

    def test_coluna_parcela_esperada_prioriza_data_aberta_e_agendamento_da_parcela(self):
        self.acordo(self.v1)
        parcelas = self.banco.parcelas_negociacao(self.v1)

        def linha():
            self.backend.carregarEtapaOperacional('negociacoes')
            return next(r for r in self.backend.operacionalRegistros if r['vinculoId'] == self.v1)

        self.assertEqual(linha()['parcelaEsperadaIso'], '2026-01-31')
        self.banco.marcar_parcela_paga(parcelas[0]['id'], True, '2026-02-01')
        self.assertEqual(linha()['parcelaEsperadaId'], parcelas[1]['id'])
        self.assertEqual(linha()['parcelaEsperadaBr'], '28/02/2026')
        # Uma promessa geral não muda a data esperada de uma parcela específica.
        self.banco.salvar_promessa(self.v1, '2026-01-01')
        self.assertEqual(linha()['parcelaEsperadaIso'], '2026-02-28')
        self.banco.agendar_parcela_negociacao(parcelas[2]['id'], '2026-02-10')
        atual = linha()
        self.assertEqual(atual['parcelaEsperadaId'], parcelas[2]['id'])
        self.assertEqual(atual['parcelaEsperadaBr'], '10/02/2026')
        self.assertIn('3ª parcela', atual['parcelaEsperadaDescricao'])
        self.assertIn('31/03/2026', atual['parcelaEsperadaDescricao'])
        # Ao adiar uma parcela vencida, a outra pendência mais antiga passa à frente.
        self.banco.agendar_parcela_negociacao(parcelas[2]['id'], '2027-01-15')
        self.assertEqual(linha()['parcelaEsperadaId'], parcelas[1]['id'])
        self.banco.marcar_parcela_paga(parcelas[1]['id'], True, '2026-03-01')
        self.assertEqual(linha()['parcelaEsperadaIso'], '2027-01-15')
        self.banco.cancelar_agendamento_parcela(parcelas[2]['id'])
        self.assertEqual(linha()['parcelaEsperadaIso'], '2026-03-31')
        self.banco.marcar_parcela_paga(parcelas[2]['id'], True, '2026-04-01')
        self.assertEqual(linha()['parcelaEsperadaBr'], '—')
        self.assertEqual(linha()['parcelaEsperadaId'], 0)

    def test_coluna_parcela_esperada_proxima_futura_isolada_por_acordo(self):
        self.acordo(self.v1)
        parcelas = self.banco.parcelas_negociacao(self.v1)
        self.banco.salvar_parcela_negociacao(self.v1, 1, 100, '2030-12-15', parcelas[0]['id'])
        self.banco.salvar_parcela_negociacao(self.v1, 2, 100, '2030-11-20', parcelas[1]['id'])
        self.banco.salvar_parcela_negociacao(self.v1, 3, 100, '2030-10-10', parcelas[2]['id'])
        outro = self.banco.salvar_cliente('OUTRO', 'OUTRO ACORDO')
        outro_vinculo = self.vinculo(outro, '2026-08-15')
        self.acordo(outro_vinculo)
        linha = self.banco.painel_acompanhamento(vinculo_id=self.v1)[0]
        self.assertEqual(linha['parcela_esperada_data'], '2030-10-10')
        self.assertEqual(linha['parcela_esperada_id'], parcelas[2]['id'])
        for p in parcelas:
            self.banco.excluir_parcela_negociacao(p['id'])
        linha = self.banco.painel_acompanhamento(vinculo_id=self.v1)[0]
        self.assertIsNone(linha['parcela_esperada_data'])


if __name__ == '__main__':
    unittest.main()
