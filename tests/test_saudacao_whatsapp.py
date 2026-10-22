import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QSettings

from database import Banco
from qml_backend import InterfaceBackend


class SaudacaoWhatsAppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.banco = Banco(Path(self.tmp.name) / 'teste.db', criar_se_ausente=True)
        self.config = QSettings(str(Path(self.tmp.name) / 'config.ini'), QSettings.IniFormat)
        self.urls = []
        self.backend = InterfaceBackend(self.banco, config=self.config,
                                        abrir_url=lambda url: self.urls.append(url) or True)
        self.cliente = self.banco.salvar_cliente('SAUDACAO', 'MARIA SILVA', telefone='11999998888')
        lista = self.banco.criar_listagem('Setembro', '2026-09-01')
        self.banco.adicionar_cliente_listagem(lista, self.cliente)
        self.vinculo = self.banco.clientes_da_listagem(lista)[0]['vinculo_id']

    def test_limites_do_horario_local_na_previa_e_na_listagem(self):
        for hora, minuto, esperado in [(0, 0, 'Olá'), (7, 59, 'Olá'), (8, 0, 'Bom dia'),
                                      (11, 59, 'Bom dia'), (12, 0, 'Boa tarde'),
                                      (17, 59, 'Boa tarde'), (18, 0, 'Olá'), (23, 59, 'Olá')]:
            with self.subTest(hora=hora, minuto=minuto), patch('qml_backend.datetime', wraps=datetime) as relogio:
                relogio.now.return_value = datetime(2026, 9, 9, hora, minuto)
                previa = self.backend.prepararWhatsAppListagem(self.vinculo, 'padrao')
                self.assertTrue(previa['mensagem'].startswith(esperado + ', Maria.'))
                exemplo = self.backend.previaModeloWhatsApp('{saudacao}, {nome}.', 'cobranca')
                self.assertEqual(exemplo['texto'], esperado + ', Maria.')

    def test_atualiza_saudacao_ao_abrir_e_preserva_edicoes_e_historico(self):
        with patch('qml_backend.datetime', wraps=datetime) as relogio:
            relogio.now.return_value = datetime(2026, 9, 9, 11, 59)
            previa = self.backend.prepararWhatsAppListagem(self.vinculo, 'padrao')
            editada = previa['mensagem'] + '\nTexto editado pelo operador.'
            relogio.now.return_value = datetime(2026, 9, 9, 12, 0)
            self.assertTrue(self.backend.abrirWhatsAppListagem(self.vinculo, editada, '', 'padrao'))
        esperado = editada.replace('Bom dia', 'Boa tarde', 1)
        self.assertEqual(parse_qs(urlsplit(self.urls[-1].toString()).query)['text'][0], esperado)
        self.assertEqual(self.banco.historico_cobrancas(self.cliente), [])
        self.assertTrue(self.backend.confirmarEnvioWhatsAppListagem(self.vinculo))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente)[0]['mensagem'], esperado)

    def test_preserva_saudacao_editada_manualmente(self):
        with patch('qml_backend.datetime', wraps=datetime) as relogio:
            relogio.now.return_value = datetime(2026, 9, 9, 11, 59)
            self.backend.prepararWhatsAppListagem(self.vinculo, 'padrao')
            relogio.now.return_value = datetime(2026, 9, 9, 12, 0)
            self.assertTrue(self.backend.abrirWhatsAppListagem(self.vinculo, 'Oi, Maria! Texto manual.', '', 'padrao'))
        self.assertEqual(parse_qs(urlsplit(self.urls[-1].toString()).query)['text'][0], 'Oi, Maria! Texto manual.')

    def test_modelos_antigos_originais_atualizados_sem_sobrescrever_personalizados(self):
        antigos = [dict(m, texto=m['texto'].replace('{saudacao}', 'Olá'))
                   for m in self.backend.modelosWhatsApp]
        self.config.setValue('whatsapp/modelos', json.dumps(antigos))
        self.config.setValue('whatsapp/mensagem_padrao', antigos[0]['texto'])
        atualizado = InterfaceBackend(self.banco, config=self.config)
        self.assertTrue(all(m['texto'].startswith('{saudacao}') for m in atualizado.modelosWhatsApp))
        antigos[0]['texto'] = 'Olá, {nome}. Minha mensagem personalizada.'
        self.config.setValue('whatsapp/modelos', json.dumps(antigos))
        personalizado = InterfaceBackend(self.banco, config=self.config)
        self.assertEqual(next(m['texto'] for m in personalizado.modelosWhatsApp if m['id'] == 'padrao'), antigos[0]['texto'])
        self.assertEqual(json.loads(self.config.value('whatsapp/modelos')), antigos)

    def test_parcela_troca_periodo_sem_invalidar_previa(self):
        self.banco.salvar_negociacao(self.vinculo, 200, quantidade=2,
                                    primeiro_vencimento='2026-09-15', data_negociacao='2026-09-01')
        parcela = self.banco.parcelas_negociacao(self.vinculo)[0]['id']
        self.backend.abrirCentralAcoes(self.vinculo)
        with patch('qml_backend.datetime', wraps=datetime) as relogio:
            relogio.now.return_value = datetime(2026, 9, 9, 17, 59)
            previa = self.backend.prepararCobrancaParcelaCentral(parcela)
            self.assertTrue(previa['mensagem'].startswith('Boa tarde,'))
            relogio.now.return_value = datetime(2026, 9, 9, 18, 0)
            self.assertTrue(self.backend.abrirWhatsAppParcelaCentral(parcela, previa['mensagem'], previa['telefone']))
        esperado = previa['mensagem'].replace('Boa tarde', 'Olá', 1)
        self.assertEqual(parse_qs(urlsplit(self.urls[-1].toString()).query)['text'][0], esperado)
        self.assertTrue(self.backend.confirmarEnvioWhatsAppParcelaCentral(parcela))
        self.assertEqual(self.banco.historico_cobrancas(self.cliente)[0]['mensagem'], esperado)
