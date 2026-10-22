import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from PySide6.QtCore import QSettings
from database import Banco
from qml_backend import InterfaceBackend


class CobrancaParcelaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.banco = Banco(Path(self.tmp.name) / 'teste.db', criar_se_ausente=True)
        self.config = QSettings(str(Path(self.tmp.name) / 'interface.ini'), QSettings.IniFormat)
        self.urls = []
        self.backend = InterfaceBackend(self.banco, config=self.config, abrir_url=lambda u: self.urls.append(u) or True)
        self.cliente = self.banco.salvar_cliente('PARC', 'CLIENTE PARCELAMENTO', telefone='11999998888', telefone_2='11988887777')
        self.lista = self.banco.criar_listagem('Acordo', '2026-06-15')
        self.banco.adicionar_cliente_listagem(self.lista, self.cliente)
        self.vinculo = self.banco.clientes_da_listagem(self.lista)[0]['vinculo_id']
        self.banco.salvar_negociacao(self.vinculo, 400, quantidade=4,
                                    primeiro_vencimento='2026-08-05', data_negociacao='2026-07-30')
        self.parcelas = self.banco.parcelas_negociacao(self.vinculo)
        self.parcela = self.parcelas[1]['id']
        self.backend.abrirCentralAcoes(self.vinculo)

    def tearDown(self):
        self.tmp.cleanup()

    def abrir(self):
        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
        self.assertTrue(previa.get('ok'), previa)
        self.assertTrue(self.backend.abrirWhatsAppParcelaCentral(self.parcela, previa['mensagem'], previa['telefone']))
        return previa

    def test_plataforma_persistida_validada_e_revertida_em_falha(self):
        self.assertEqual(self.backend.plataformaWhatsApp, 'web')
        self.assertTrue(self.backend.definirPlataformaWhatsApp('desktop'))
        self.assertEqual(InterfaceBackend(self.banco, config=self.config).plataformaWhatsApp, 'desktop')
        self.assertFalse(self.backend.definirPlataformaWhatsApp('automatico'))
        with patch.object(self.config, 'status', return_value=QSettings.Status.AccessError):
            self.assertFalse(self.backend.definirPlataformaWhatsApp('web'))
        self.assertEqual(self.backend.plataformaWhatsApp, 'desktop')
        self.assertEqual(self.config.value('whatsapp/plataforma'), 'desktop')
        self.config.setValue('whatsapp/plataforma', 'invalida')
        self.assertEqual(InterfaceBackend(self.banco, config=self.config).plataformaWhatsApp, 'web')

    def test_destino_explicito_nos_dois_fluxos_preserva_numero_texto_e_confirmacao(self):
        for plataforma in ('web', 'desktop'):
            for parcela in (False, True):
                with self.subTest(plataforma=plataforma, parcela=parcela):
                    self.assertTrue(self.backend.definirPlataformaWhatsApp(plataforma))
                    if parcela:
                        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
                    else:
                        previa = self.backend.prepararWhatsAppListagem(self.vinculo, 'padrao')
                    texto = previa['mensagem'] + '\nAção & + ? # 100% ✅'
                    if parcela:
                        ok = self.backend.abrirWhatsAppParcelaCentral(self.parcela, texto, '11988887777')
                        pendente = self.backend._whatsapp_parcela_pendente
                    else:
                        ok = self.backend.abrirWhatsAppListagem(self.vinculo, texto, '11988887777', 'padrao')
                        pendente = self.backend._whatsapp_pendente
                    self.assertTrue(ok)
                    url = urlsplit(self.urls[-1].toString())
                    self.assertEqual((url.scheme, url.netloc, url.path),
                                     ('https', 'web.whatsapp.com', '/send') if plataforma == 'web'
                                     else ('whatsapp', 'send', ''))
                    self.assertEqual(parse_qs(url.query), {'phone': ['5511988887777'], 'text': [texto]})
                    self.assertEqual(pendente['plataforma'], plataforma)
                    self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])
                    self.backend.cancelarEnvioWhatsAppListagem()
                    self.backend.cancelarEnvioWhatsAppParcelaCentral()

    def test_falha_na_plataforma_nao_abre_alternativa_nem_registra(self):
        self.backend._abrir_url = lambda url: self.urls.append(url) or False
        for plataforma in ('web', 'desktop'):
            self.backend.definirPlataformaWhatsApp(plataforma)
            previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
            antes = len(self.urls)
            self.assertFalse(self.backend.abrirWhatsAppParcelaCentral(self.parcela, previa['mensagem'], previa['telefone']))
            self.assertEqual(len(self.urls), antes + 1)
            self.assertIsNone(self.backend._whatsapp_parcela_pendente)
            self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
            previa = self.backend.prepararWhatsAppListagem(self.vinculo, 'padrao')
            antes = len(self.urls)
            self.assertFalse(self.backend.abrirWhatsAppListagem(self.vinculo, previa['mensagem'], previa['telefone'], 'padrao'))
            self.assertEqual(len(self.urls), antes + 1)
            self.assertIsNone(self.backend._whatsapp_pendente)
            self.assertFalse(self.backend.confirmarEnvioWhatsAppListagem(self.vinculo))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])

    def test_usa_parcela_selecionada_mesmo_com_outras_listagens_e_parcelas_anteriores(self):
        outra = self.banco.criar_listagem('Outra pendência', '2026-08-15')
        self.banco.adicionar_cliente_listagem(outra, self.cliente)
        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
        self.assertEqual(previa['modeloId'], 'parcela_selecionada')
        self.assertEqual(previa['parcela']['id'], self.parcela)
        self.assertIn('parcela nº 2', previa['mensagem'])
        self.assertIn('R$ 100,00', previa['mensagem'])
        self.assertIn('05/09/2026', previa['mensagem'])
        self.assertIn('30/07/2026', previa['mensagem'])
        self.assertNotIn('05/08/2026', previa['mensagem'])
        self.assertNotIn('Outra pendência', previa['mensagem'])
        self.assertEqual(self.urls, [])
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])

    def test_envio_confirmado_preserva_texto_editado_numero_e_snapshot_da_parcela(self):
        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
        texto = previa['mensagem'] + '\nConfirmação & atenção ✅'
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        self.assertTrue(self.backend.abrirWhatsAppParcelaCentral(self.parcela, texto, '11988887777'))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])
        url = urlsplit(self.urls[0].toString())
        self.assertEqual(url.netloc, 'web.whatsapp.com')
        self.assertEqual(parse_qs(url.query)['phone'][0], '5511988887777')
        self.assertEqual(parse_qs(url.query)['text'][0], texto)
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcelas[0]['id']))
        self.assertTrue(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        historico = self.banco.historico_cobrancas(self.cliente)
        self.assertEqual(len(historico), 1)
        self.assertEqual(historico[0]['mensagem'], texto)
        self.assertEqual(historico[0]['telefone'], '11988887777')
        self.assertEqual(json.loads(historico[0]['listagens_contexto'])[0]['parcela']['id'], self.parcela)
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo), self.parcelas)
        self.assertEqual(self.backend.centralCobrancas[0]['mensagem'], texto)

    def test_cancelamento_e_falha_na_abertura_nao_registram(self):
        self.abrir()
        self.backend.cancelarEnvioWhatsAppParcelaCentral()
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
        self.backend._abrir_url = lambda u: False
        self.assertFalse(self.backend.abrirWhatsAppParcelaCentral(self.parcela, previa['mensagem'], previa['telefone']))
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])

    def test_mudancas_entre_previa_abertura_e_confirmacao_sao_bloqueadas(self):
        previa = self.backend.prepararCobrancaParcelaCentral(self.parcela)
        self.banco.salvar_parcela_negociacao(self.vinculo, 2, 120, '2026-09-10', self.parcela)
        self.assertFalse(self.backend.abrirWhatsAppParcelaCentral(self.parcela, previa['mensagem'], previa['telefone']))
        self.assertEqual(self.urls, [])
        self.abrir()
        self.banco.atualizar_pagamento_parcela(self.parcela, '2026-09-01')
        self.assertFalse(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])

    def test_parcela_de_outro_cliente_paga_arquivada_ou_sem_telefone_nao_abre(self):
        outro = self.banco.salvar_cliente('OUTRO-PARC', 'OUTRO CLIENTE')
        self.banco.adicionar_cliente_listagem(self.lista, outro)
        v2 = next(r['vinculo_id'] for r in self.banco.clientes_da_listagem(self.lista) if r['cliente_id'] == outro)
        self.backend.abrirCentralAcoes(v2)
        self.assertEqual(self.backend.prepararCobrancaParcelaCentral(self.parcela), {})
        self.backend.abrirCentralAcoes(self.vinculo)
        self.banco.atualizar_pagamento_parcela(self.parcela, '2026-09-01')
        self.assertEqual(self.backend.prepararCobrancaParcelaCentral(self.parcela), {})
        self.banco.marcar_parcela_paga(self.parcela, False)
        self.banco.definir_telefone_invalido(self.vinculo)
        self.assertEqual(self.backend.prepararCobrancaParcelaCentral(self.parcela), {})
        self.banco.definir_telefone_invalido(self.vinculo, False)
        self.banco.arquivar_negociacao(self.vinculo, 'Teste')
        self.assertEqual(self.backend.prepararCobrancaParcelaCentral(self.parcela), {})
        self.assertEqual(self.urls, [])

    def test_acordo_ativo_em_listagem_excluida_arquivada_continua_cobravel(self):
        self.banco.excluir_da_listagem(self.vinculo, 'Outro', '')
        self.banco.excluir_listagem(self.lista)
        self.abrir()
        self.assertTrue(self.backend.confirmarEnvioWhatsAppParcelaCentral(self.parcela))
        self.assertEqual(len(self.banco.historico_cobrancas(self.cliente)), 1)
        self.assertEqual(self.banco.parcelas_negociacao(self.vinculo), self.parcelas)

    def test_modelo_especifico_editavel_persistente_e_previa_ficticia(self):
        modelo = next(m for m in self.backend.modelosWhatsApp if m['id'] == 'parcela_selecionada')
        self.assertTrue(self.backend.previaModeloWhatsApp(modelo['texto'], 'parcela_selecionada')['ok'])
        self.assertTrue(self.backend.salvarModeloWhatsApp('parcela_selecionada', modelo['nome'],
                        'Olá, {nome}! Parcela {numero_parcela}: {valor_parcela}, vence {vencimento}.', False))
        recarregado = InterfaceBackend(self.banco, config=self.config)
        recarregado.abrirCentralAcoes(self.vinculo)
        previa = recarregado.prepararCobrancaParcelaCentral(self.parcela)
        self.assertIn('Parcela 2: R$ 100,00, vence 05/09/2026.', previa['mensagem'])
        self.assertEqual(self.config.value('whatsapp/ultimo_modelo_envio', ''), '')

    def test_modelo_de_parcela_nao_inventa_parcela_no_envio_generico(self):
        self.assertEqual(self.backend.prepararWhatsAppListagem(self.vinculo, 'parcela_selecionada'), {})
        self.assertEqual(self.urls, [])
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])


if __name__ == '__main__':
    unittest.main()
