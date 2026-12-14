"""Persistência SQLite do Auxiliar de Cobranças."""
from __future__ import annotations

import os
import sqlite3
import json
import hashlib
import threading
import uuid
import time
import re
from contextlib import closing, contextmanager, nullcontext
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from app_paths import caminho_banco, pasta_backups

_COBRANCA_OUTRA_LISTAGEM = """
    LEFT JOIN cobrancas_enviadas outra ON outra.id=(
        SELECT ce.id FROM cobrancas_enviadas ce
        JOIN listagens ativa ON ativa.id=ce.listagem_id
        WHERE ce.cliente_id=lc.cliente_id AND ce.listagem_id<>lc.listagem_id
          AND ce.tipo_registro='cobranca' AND ce.enviada_em<=:agora
          AND ativa.arquivada=0 AND ativa.visivel_listagens=1
        ORDER BY ce.enviada_em DESC,ce.id DESC LIMIT 1
    )
    LEFT JOIN listagens origem ON origem.id=outra.listagem_id
"""


class Banco:
    PRAZO_CORRECAO_PAGAMENTO_DIAS = 2
    PRAZO_CARTA_SPC_DIAS = 25
    MESES_ATRASO_SUGESTAO_CARTA = 4

    def __init__(self, caminho: str | Path | None = None, *, criar_se_ausente=False,
                 backups_em_alteracoes=False, ddd_padrao: str | None = None):
        if caminho is None:
            caminho = caminho_banco()
        self.caminho = str(Path(caminho).resolve())
        self.backups_em_alteracoes = backups_em_alteracoes
        self._lock_backup = threading.Lock()
        origem = Path(self.caminho)
        if not criar_se_ausente:
            if not origem.is_file() or not origem.stat().st_size:
                raise FileNotFoundError(f"Banco de dados não encontrado ou vazio: {origem}. "
                                        "Confira a pasta dos dados e restaure uma cópia de segurança antes de continuar. "
                                        "Nenhuma base nova foi criada.")
            with closing(sqlite3.connect(origem.as_uri() + '?mode=ro', uri=True)) as leitura:
                tabelas = {r[0] for r in leitura.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {'clientes', 'listagens', 'listagem_clientes'}.issubset(tabelas):
                    raise ValueError("O arquivo não contém a estrutura do Auxiliar de Cobranças. Confira o banco selecionado.")
        self._ddd_padrao, self._gravar_ddd_inicial = self._resolver_ddd_inicial(ddd_padrao)
        self._permitir_criacao_inicial = criar_se_ausente
        self._backup_antes_migracao_visibilidade_listagens()
        self._backup_antes_migracao_integracao_lembretes()
        self._backup_antes_multiplos_telefones()
        self._backup_antes_normalizacao_ddd()
        self._backup_antes_origem_exclusao()
        self._backup_antes_historico_whatsapp()
        self._backup_antes_agendamento_parcelas()
        self._backup_antes_promessas_substituidas()
        self._backup_antes_controle_liberacoes()
        try:
            self.criar_schema()
        finally:
            self._permitir_criacao_inicial = False

    @staticmethod
    def validar_ddd_padrao(ddd):
        texto = str(ddd or "").strip()
        if not texto:
            return ""
        if not re.fullmatch(r"[1-9]{2}", texto):
            raise ValueError("Informe um DDD válido com dois dígitos (11 a 99) ou deixe em branco.")
        return texto

    @property
    def ddd_padrao(self):
        return self._ddd_padrao

    def _resolver_ddd_inicial(self, ddd_explicito):
        if ddd_explicito is not None:
            return self.validar_ddd_padrao(ddd_explicito), True
        origem = Path(self.caminho)
        if origem.is_file() and origem.stat().st_size > 0:
            with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
                tabelas = {r[0] for r in leitura.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "configuracoes_sistema" in tabelas:
                    salvo = leitura.execute(
                        "SELECT valor FROM configuracoes_sistema WHERE chave='ddd_padrao'"
                    ).fetchone()
                    if salvo is not None:
                        return self.validar_ddd_padrao(salvo[0]), False
                ddd_env = os.environ.get("AUXILIAR_COBRANCAS_DDD_PADRAO", "").strip()
                if ddd_env:
                    return self.validar_ddd_padrao(ddd_env), True
                if "clientes" in tabelas:
                    colunas = {r[1] for r in leitura.execute("PRAGMA table_info(clientes)")}
                    campos = [c for c in ("telefone", "telefone_2", "telefone_3") if c in colunas]
                    if campos:
                        contagem = {}
                        total = 0
                        for linha in leitura.execute(f"SELECT {','.join(campos)} FROM clientes"):
                            for valor in linha:
                                digitos = re.sub(r"\D", "", str(valor or ""))
                                if len(digitos) in (12, 13) and digitos.startswith("55"):
                                    digitos = digitos[2:]
                                if (len(digitos) in (10, 11)
                                        and digitos[0] != "0" and digitos[1] != "0"
                                        and digitos[2] != "0"):
                                    codigo = digitos[:2]
                                    contagem[codigo] = contagem.get(codigo, 0) + 1
                                    total += 1
                        if total >= 5:
                            ddd_predominante, quantidade = max(contagem.items(), key=lambda par: par[1])
                            if quantidade / total >= 0.8:
                                return ddd_predominante, True
            return "", True
        ddd_env = os.environ.get("AUXILIAR_COBRANCAS_DDD_PADRAO", "").strip()
        if ddd_env:
            return self.validar_ddd_padrao(ddd_env), True
        return "", True

    def definir_ddd_padrao(self, ddd):
        novo = self.validar_ddd_padrao(ddd)
        anterior = self._ddd_padrao
        self._ddd_padrao = novo
        try:
            if novo:
                self._backup_antes_normalizacao_ddd()
            with self.conexao() as con:
                con.execute(
                    """INSERT INTO configuracoes_sistema(chave, valor) VALUES ('ddd_padrao', ?)
                       ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor""",
                    (novo,),
                )
                if novo:
                    self._normalizar_telefones_cadastrados(con)
        except Exception:
            self._ddd_padrao = anterior
            raise
        return self._ddd_padrao

    def _backup_antes_controle_liberacoes(self):
        origem = Path(self.caminho)
        if not origem.exists() or not origem.stat().st_size:
            return
        with closing(sqlite3.connect(origem.as_uri() + '?mode=ro', uri=True)) as leitura:
            if leitura.execute("SELECT 1 FROM sqlite_master WHERE name='controle_liberacoes_credito'").fetchone():
                return
            pasta = pasta_backups().parent / 'manuais'
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f'antes_controle_liberacoes_{datetime.now():%Y%m%d_%H%M%S_%f}.db'
            with closing(sqlite3.connect(destino)) as copia:
                leitura.backup(copia)
                if copia.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or copia.execute('PRAGMA foreign_key_check').fetchall():
                    raise RuntimeError('A cópia de segurança das liberações não ficou íntegra.')

    def _backup_antes_promessas_substituidas(self):
        origem = Path(self.caminho).resolve()
        if not origem.exists() or not origem.stat().st_size:
            return
        with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
            if not leitura.execute("PRAGMA table_info(promessas_pagamento)").fetchall():
                return
            if not leitura.execute("""SELECT 1 FROM promessas_pagamento p
                WHERE p.status='aguardando' AND EXISTS (
                    SELECT 1 FROM promessas_pagamento nova
                    WHERE nova.vinculo_id=p.vinculo_id AND nova.id>p.id) LIMIT 1""").fetchone():
                return
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"antes_promessas_substituidas_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
            with closing(sqlite3.connect(destino)) as copia:
                leitura.backup(copia)
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copia.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("A cópia de segurança das promessas não ficou íntegra.")

    def _backup_antes_agendamento_parcelas(self):
        origem = Path(self.caminho).resolve()
        if not origem.exists() or not origem.stat().st_size:
            return
        with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
            colunas = {r[1] for r in leitura.execute("PRAGMA table_info(negociacao_parcelas)")}
            if not colunas or {"agendado_para", "agendamento_observacao"}.issubset(colunas):
                return
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"antes_agendamento_parcelas_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
            with closing(sqlite3.connect(destino)) as copia:
                leitura.backup(copia)
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copia.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("A cópia de segurança das parcelas não ficou íntegra.")

    def _backup_antes_historico_whatsapp(self):
        origem = Path(self.caminho).resolve()
        if not origem.exists() or not origem.stat().st_size:
            return
        with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
            colunas = {r[1] for r in leitura.execute("PRAGMA table_info(cobrancas_enviadas)")}
            if not colunas or "envio_token" in colunas:
                return
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"antes_historico_whatsapp_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
            with closing(sqlite3.connect(destino)) as copia:
                leitura.backup(copia)
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copia.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("A cópia de segurança do histórico não ficou íntegra.")

    def _backup_antes_origem_exclusao(self):
        """Preserva os registros antes de identificar a origem das exclusões antigas."""
        origem = Path(self.caminho).resolve()
        if not origem.exists() or origem.stat().st_size == 0:
            return
        with closing(sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)) as leitura:
            colunas = {item[1] for item in leitura.execute("PRAGMA table_info(listagem_clientes)")}
            if not colunas or "origem_exclusao" in colunas:
                return
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"antes_origem_exclusao_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
            with closing(sqlite3.connect(destino)) as copia:
                leitura.backup(copia)
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("A cópia de segurança das exclusões não ficou íntegra.")
                if copia.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("A cópia das exclusões contém vínculos inconsistentes.")

    def _backup_antes_migracao_visibilidade_listagens(self):
        """Preserva uma cópia consistente antes de converter o antigo esquema de categorias."""
        origem = Path(self.caminho)
        if not origem.exists() or origem.stat().st_size == 0:
            return None
        leitura = sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)
        try:
            colunas = {item[1] for item in leitura.execute("PRAGMA table_info(listagens)")}
            if "categoria" not in colunas:
                return None
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"antes_migracao_visibilidade_listagens_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            copia = sqlite3.connect(destino)
            try:
                leitura.backup(copia)
            finally:
                copia.close()
            return destino
        finally:
            leitura.close()

    def _backup_antes_migracao_integracao_lembretes(self):
        """Preserva o banco antes de adicionar o ciclo auditável das promessas."""
        origem = Path(self.caminho)
        if not origem.exists() or origem.stat().st_size == 0:
            return None
        leitura = sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)
        try:
            tabelas = {
                item[0] for item in leitura.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "promessas_pagamento" not in tabelas:
                return None
            colunas = {
                item[1] for item in leitura.execute("PRAGMA table_info(promessas_pagamento)")
            }
            obrigatorias = {
                "origem", "encerrada_em", "encerrada_motivo", "encerrada_pagamento_id"
            }
            if obrigatorias.issubset(colunas):
                return None
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / (
                "antes_integracao_lembretes_"
                f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            )
            copia = sqlite3.connect(destino)
            try:
                leitura.backup(copia)
                copia.commit()
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("A cópia de segurança da integração não ficou íntegra.")
            finally:
                copia.close()
            return destino
        finally:
            leitura.close()

    def _backup_antes_normalizacao_ddd(self):
        """Preserva o banco antes de completar telefones sem DDD com o DDD padrão configurado."""
        if not self._ddd_padrao:
            return None
        origem = Path(self.caminho)
        if not origem.exists() or origem.stat().st_size == 0:
            return None
        leitura = sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)
        try:
            tabelas = {
                item[0] for item in leitura.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "clientes" not in tabelas:
                return None
            colunas = {item[1] for item in leitura.execute("PRAGMA table_info(clientes)")}
            if not {"telefone_2", "telefone_3"}.issubset(colunas):
                return None
            candidatos = any(
                self.normalizar_telefones(telefone, telefone_2, telefone_3)
                != tuple(str(valor or "").strip() for valor in (telefone, telefone_2, telefone_3))
                for telefone, telefone_2, telefone_3 in leitura.execute(
                    """SELECT telefone,telefone_2,telefone_3 FROM clientes
                       WHERE TRIM(COALESCE(telefone,''))<>''
                          OR TRIM(COALESCE(telefone_2,''))<>''
                          OR TRIM(COALESCE(telefone_3,''))<>''"""
                )
            )
            if not candidatos:
                return None
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / (
                "antes_normalizacao_ddd_"
                f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.db"
            )
            copia = sqlite3.connect(destino)
            try:
                leitura.backup(copia)
                copia.commit()
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("A cópia de segurança dos telefones não ficou íntegra.")
            finally:
                copia.close()
            return destino
        finally:
            leitura.close()

    def _backup_antes_multiplos_telefones(self):
        """Preserva o cadastro antes de adicionar o segundo e o terceiro telefone."""
        origem = Path(self.caminho)
        if not origem.exists() or origem.stat().st_size == 0:
            return None
        leitura = sqlite3.connect(origem.as_uri() + "?mode=ro", uri=True)
        try:
            tabelas = {
                item[0] for item in leitura.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "clientes" not in tabelas:
                return None
            colunas = {item[1] for item in leitura.execute("PRAGMA table_info(clientes)")}
            if {"telefone_2", "telefone_3"}.issubset(colunas):
                return None
            pasta = pasta_backups().parent / "manuais"
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / (
                "antes_tres_telefones_"
                f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            )
            copia = sqlite3.connect(destino)
            try:
                leitura.backup(copia)
                copia.commit()
                if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("A cópia de segurança dos telefones não ficou íntegra.")
            finally:
                copia.close()
            return destino
        finally:
            leitura.close()

    @contextmanager
    def conexao(self):
        modo = 'rwc' if self._permitir_criacao_inicial else 'rw'
        con = sqlite3.connect(Path(self.caminho).as_uri() + '?mode=' + modo, uri=True)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def criar_schema(self):
        with self.conexao() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS configuracoes_sistema (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY, codigo_erp TEXT NOT NULL UNIQUE,
                nome TEXT NOT NULL, cpf TEXT, telefone TEXT, cidade TEXT
            );
            CREATE TABLE IF NOT EXISTS listagens (
                id INTEGER PRIMARY KEY, nome_listagem TEXT NOT NULL,
                data_referencia TEXT NOT NULL, data_criacao TEXT NOT NULL,
                arquivada INTEGER NOT NULL DEFAULT 0 CHECK(arquivada IN (0,1)),
                visivel_listagens INTEGER NOT NULL DEFAULT 1 CHECK(visivel_listagens IN (0,1))
            );
            CREATE TABLE IF NOT EXISTS motivos_exclusao (
                id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE,
                ativo INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS listagem_clientes (
                id INTEGER PRIMARY KEY, listagem_id INTEGER NOT NULL,
                cliente_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'em_aberto'
                    CHECK(status IN ('em_aberto','excluido')),
                motivo_exclusao TEXT, observacao TEXT, data_exclusao TEXT,
                atraso_exclusao_dias INTEGER,
                cobranca_enviada_em TEXT,
                pagamento_detectado_em TEXT,
                etapa_cobranca TEXT NOT NULL DEFAULT 'cobranca',
                agendado_para TEXT, agendamento_observacao TEXT,
                primeiro_envio_apos_agendamento_id INTEGER,
                carta_enviada_em TEXT, encaminhar_spc_em TEXT, spc_incluido_em TEXT,
                atraso_inicio TEXT,
                UNIQUE(listagem_id, cliente_id),
                FOREIGN KEY(listagem_id) REFERENCES listagens(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id)
            );
            CREATE TABLE IF NOT EXISTS sugestoes_cobranca_descartadas (
                vinculo_id INTEGER NOT NULL REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                etapa TEXT NOT NULL CHECK(etapa IN ('carta_enviada','spc')),
                PRIMARY KEY (vinculo_id, etapa)
            );
            CREATE TABLE IF NOT EXISTS importacoes_pagamentos (
                id INTEGER PRIMARY KEY, data_pagamento TEXT NOT NULL,
                origem_importacao TEXT NOT NULL, data_importacao TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pagamentos_importados (
                id INTEGER PRIMARY KEY, importacao_id INTEGER NOT NULL,
                cliente_id INTEGER, codigo_erp_bruto TEXT NOT NULL,
                data_pagamento TEXT NOT NULL, origem_importacao TEXT NOT NULL,
                FOREIGN KEY(importacao_id) REFERENCES importacoes_pagamentos(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id)
            );
            CREATE TABLE IF NOT EXISTS historico_pagamentos (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL,
                cliente_id INTEGER NOT NULL, listagem_id INTEGER NOT NULL,
                detectado_em TEXT NOT NULL,
                classificacao TEXT NOT NULL DEFAULT 'detectado'
                    CHECK(classificacao IN ('detectado','nao_realizado','parcial','total')),
                analisado_em TEXT,
                UNIQUE(vinculo_id,detectado_em),
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id),
                FOREIGN KEY(listagem_id) REFERENCES listagens(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS historico_reclassificacoes_pagamento (
                id INTEGER PRIMARY KEY, pagamento_id INTEGER NOT NULL,
                vinculo_id INTEGER NOT NULL, cliente_id INTEGER NOT NULL,
                classificacao_anterior TEXT NOT NULL,
                classificacao_nova TEXT NOT NULL,
                alterado_em TEXT NOT NULL,
                FOREIGN KEY(pagamento_id) REFERENCES historico_pagamentos(id) ON DELETE CASCADE,
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id)
            );
            CREATE TABLE IF NOT EXISTS periodos_importacoes_pagamentos (
                id INTEGER PRIMARY KEY,
                importacao_id INTEGER UNIQUE REFERENCES importacoes_pagamentos(id) ON DELETE SET NULL,
                inicio TEXT NOT NULL, fim TEXT NOT NULL CHECK(inicio<=fim),
                detectado_em TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS origens_pagamentos_periodo (
                pagamento_id INTEGER PRIMARY KEY REFERENCES historico_pagamentos(id) ON DELETE CASCADE,
                periodo_id INTEGER NOT NULL REFERENCES periodos_importacoes_pagamentos(id)
            );
            CREATE INDEX IF NOT EXISTS idx_origens_pagamentos_periodo
                ON origens_pagamentos_periodo(periodo_id);
            CREATE TABLE IF NOT EXISTS cobrancas_enviadas (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL,
                cliente_id INTEGER NOT NULL, listagem_id INTEGER NOT NULL,
                enviada_em TEXT NOT NULL,
                tipo_registro TEXT NOT NULL DEFAULT 'cobranca'
                    CHECK(tipo_registro IN ('cobranca','telefone_invalido')),
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id),
                FOREIGN KEY(listagem_id) REFERENCES listagens(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS telefones_invalidos (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL,
                cliente_id INTEGER NOT NULL, listagem_id INTEGER NOT NULL,
                registrado_em TEXT NOT NULL, resolvido_em TEXT,
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id),
                FOREIGN KEY(listagem_id) REFERENCES listagens(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS negociacoes (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL UNIQUE,
                cliente_id INTEGER NOT NULL, listagem_id INTEGER NOT NULL,
                valor_total REAL, valor_parcela REAL, quantidade_parcelas INTEGER,
                parcelas_abertas TEXT, pagamentos TEXT, status TEXT NOT NULL DEFAULT 'ativa',
                atualizado_em TEXT NOT NULL, data_negociacao TEXT,
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id),
                FOREIGN KEY(listagem_id) REFERENCES listagens(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS negociacao_parcelas (
                id INTEGER PRIMARY KEY, negociacao_id INTEGER NOT NULL, numero INTEGER NOT NULL,
                valor REAL NOT NULL, vencimento TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'aberta',
                pagamento_em TEXT, pagamento_detectado_em TEXT,
                UNIQUE(negociacao_id,numero),
                FOREIGN KEY(negociacao_id) REFERENCES negociacoes(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS contatos_resultados (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL, cliente_id INTEGER NOT NULL,
                listagem_id INTEGER NOT NULL, resultado TEXT NOT NULL, observacao TEXT,
                registrado_em TEXT NOT NULL,
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS promessas_pagamento (
                id INTEGER PRIMARY KEY, vinculo_id INTEGER NOT NULL, cliente_id INTEGER NOT NULL,
                valor REAL, data_prometida TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'aguardando',
                observacao TEXT, criado_em TEXT NOT NULL,
                origem TEXT NOT NULL DEFAULT 'manual', encerrada_em TEXT,
                encerrada_motivo TEXT, encerrada_pagamento_id INTEGER,
                FOREIGN KEY(vinculo_id) REFERENCES listagem_clientes(id) ON DELETE CASCADE,
                FOREIGN KEY(encerrada_pagamento_id) REFERENCES historico_pagamentos(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS eventos_cliente (
                id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL, vinculo_id INTEGER,
                tipo TEXT NOT NULL, descricao TEXT NOT NULL, ocorrido_em TEXT NOT NULL,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id)
            );
            CREATE TABLE IF NOT EXISTS cancelamentos_retirada_spc (
                evento_id INTEGER PRIMARY KEY REFERENCES eventos_cliente(id),
                cancelamento_id INTEGER NOT NULL REFERENCES eventos_cliente(id)
            );
            CREATE TABLE IF NOT EXISTS controle_liberacoes_credito (
                id INTEGER PRIMARY KEY CHECK(id=1),
                data_inicial TEXT NOT NULL, iniciado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS liberacoes_credito (
                id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
                estado_pagamentos TEXT NOT NULL, dados_json TEXT NOT NULL,
                liberado_em TEXT NOT NULL,
                evento_id INTEGER NOT NULL REFERENCES eventos_cliente(id),
                UNIQUE(cliente_id,estado_pagamentos)
            );
            CREATE TABLE IF NOT EXISTS identidades_parcelas (
                id INTEGER PRIMARY KEY AUTOINCREMENT
            );
            INSERT OR IGNORE INTO identidades_parcelas(id) SELECT id FROM negociacao_parcelas;
            CREATE TABLE IF NOT EXISTS historico_parcelas_excluidas (
                parcela_id INTEGER PRIMARY KEY,
                negociacao_id INTEGER NOT NULL REFERENCES negociacoes(id),
                dados_json TEXT NOT NULL,
                excluida_em TEXT NOT NULL, motivo TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS impedir_reuso_parcela_excluida
            AFTER INSERT ON negociacao_parcelas
            WHEN EXISTS (SELECT 1 FROM historico_parcelas_excluidas WHERE parcela_id=NEW.id)
            BEGIN SELECT RAISE(ABORT, 'Identificador de parcela já utilizado.'); END;
            CREATE TRIGGER IF NOT EXISTS reservar_identidade_parcela
            AFTER INSERT ON negociacao_parcelas
            BEGIN INSERT OR IGNORE INTO identidades_parcelas(id) VALUES (NEW.id); END;
            CREATE INDEX IF NOT EXISTS idx_clientes_nome ON clientes(nome);
            CREATE INDEX IF NOT EXISTS idx_lc_listagem_status ON listagem_clientes(listagem_id,status);
            CREATE INDEX IF NOT EXISTS idx_lc_cliente_status_etapa ON listagem_clientes(cliente_id,status,etapa_cobranca);
            CREATE INDEX IF NOT EXISTS idx_pag_importacao ON pagamentos_importados(importacao_id);
            CREATE INDEX IF NOT EXISTS idx_historico_pagamentos_cliente ON historico_pagamentos(cliente_id,detectado_em);
            CREATE INDEX IF NOT EXISTS idx_reclassificacoes_pagamento
                ON historico_reclassificacoes_pagamento(pagamento_id,alterado_em);
            CREATE INDEX IF NOT EXISTS idx_cobrancas_cliente ON cobrancas_enviadas(cliente_id,enviada_em);
            CREATE INDEX IF NOT EXISTS idx_cobrancas_vinculo_data ON cobrancas_enviadas(vinculo_id,enviada_em);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_telefone_invalido_ativo
                ON telefones_invalidos(vinculo_id) WHERE resolvido_em IS NULL;
            CREATE INDEX IF NOT EXISTS idx_telefones_invalidos_cliente
                ON telefones_invalidos(cliente_id,registrado_em);
            CREATE INDEX IF NOT EXISTS idx_contatos_vinculo_data ON contatos_resultados(vinculo_id,registrado_em);
            CREATE INDEX IF NOT EXISTS idx_negociacoes_cliente_status ON negociacoes(cliente_id,status);
            CREATE INDEX IF NOT EXISTS idx_parcelas_negociacao_status ON negociacao_parcelas(negociacao_id,status,vencimento);
            """)
            colunas_clientes={r[1] for r in con.execute("PRAGMA table_info(clientes)")}
            inicio_controle = datetime.now()
            con.execute("""INSERT OR IGNORE INTO controle_liberacoes_credito
                (id,data_inicial,iniciado_em) VALUES (1,?,?)""",
                ((inicio_controle.date() - timedelta(days=4)).isoformat(),
                 inicio_controle.isoformat(timespec='seconds')))
            if "cidade" not in colunas_clientes:
                con.execute("ALTER TABLE clientes ADD COLUMN cidade TEXT")
            if "telefone_2" not in colunas_clientes:
                con.execute("ALTER TABLE clientes ADD COLUMN telefone_2 TEXT")
            if "telefone_3" not in colunas_clientes:
                con.execute("ALTER TABLE clientes ADD COLUMN telefone_3 TEXT")
            colunas_listagens={r[1] for r in con.execute("PRAGMA table_info(listagens)")}
            if "arquivada" not in colunas_listagens:
                con.execute("ALTER TABLE listagens ADD COLUMN arquivada INTEGER NOT NULL DEFAULT 0")
            if "visivel_listagens" not in colunas_listagens:
                con.execute("ALTER TABLE listagens ADD COLUMN visivel_listagens INTEGER NOT NULL DEFAULT 1")
            if "categoria" in colunas_listagens:
                con.execute("""UPDATE listagens SET
                    visivel_listagens=CASE WHEN COALESCE(categoria,'mensal')='mensal' THEN 1 ELSE 0 END,
                    arquivada=CASE
                        WHEN COALESCE(categoria,'mensal')='mensal' THEN 0
                        WHEN NOT EXISTS (
                            SELECT 1 FROM listagem_clientes lc
                            WHERE lc.listagem_id=listagens.id AND lc.etapa_cobranca<>'spc'
                        ) THEN 0 ELSE 1 END""")
                con.execute("ALTER TABLE listagens DROP COLUMN categoria")
            con.execute("""CREATE INDEX IF NOT EXISTS idx_listagens_operacionais
                ON listagens(arquivada,visivel_listagens,data_referencia)""")
            colunas={r[1] for r in con.execute("PRAGMA table_info(listagem_clientes)")}
            if "cobranca_enviada_em" not in colunas:
                con.execute("ALTER TABLE listagem_clientes ADD COLUMN cobranca_enviada_em TEXT")
            if "pagamento_detectado_em" not in colunas:
                con.execute("ALTER TABLE listagem_clientes ADD COLUMN pagamento_detectado_em TEXT")
            migracoes={
                "etapa_cobranca":"TEXT NOT NULL DEFAULT 'cobranca'",
                "agendado_para":"TEXT","agendamento_observacao":"TEXT",
                "primeiro_envio_apos_agendamento_id":"INTEGER",
                "carta_enviada_em":"TEXT","encaminhar_spc_em":"TEXT","spc_incluido_em":"TEXT",
                "atraso_inicio":"TEXT","atraso_exclusao_dias":"INTEGER",
            }
            for coluna,definicao in migracoes.items():
                if coluna not in colunas: con.execute(f"ALTER TABLE listagem_clientes ADD COLUMN {coluna} {definicao}")
            if "origem_exclusao" not in colunas:
                con.execute("ALTER TABLE listagem_clientes ADD COLUMN origem_exclusao TEXT")
                # O motivo 'Pagamento' também existe no diálogo de exclusão manual.
                # Só atribuir ao controle quando a ação coincide com o histórico do vínculo.
                con.execute("""UPDATE listagem_clientes AS lc SET origem_exclusao=CASE
                    WHEN motivo_exclusao='Pagamento' AND (
                        EXISTS(SELECT 1 FROM historico_pagamentos hp
                            WHERE hp.vinculo_id=lc.id AND hp.classificacao='total'
                              AND hp.analisado_em=lc.data_exclusao)
                        OR EXISTS(SELECT 1 FROM historico_reclassificacoes_pagamento hr
                            WHERE hr.vinculo_id=lc.id AND hr.classificacao_nova='total'
                              AND hr.alterado_em=lc.data_exclusao)
                    ) THEN 'controle_pagamento'
                    WHEN TRIM(COALESCE(motivo_exclusao,''))<>''
                         AND motivo_exclusao<>'Pagamento' THEN 'manual'
                    ELSE NULL END
                    WHERE status='excluido'""")
            colunas_cobrancas={r[1] for r in con.execute("PRAGMA table_info(cobrancas_enviadas)")}
            if "tipo_registro" not in colunas_cobrancas:
                con.execute("""ALTER TABLE cobrancas_enviadas ADD COLUMN
                    tipo_registro TEXT NOT NULL DEFAULT 'cobranca'""")
            for coluna in ("canal", "mensagem", "telefone", "modelo_nome", "listagens_contexto", "envio_token"):
                if coluna not in colunas_cobrancas:
                    con.execute(f"ALTER TABLE cobrancas_enviadas ADD COLUMN {coluna} TEXT")
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_cobrancas_envio_token ON cobrancas_enviadas(envio_token)")
            pendentes_atraso=con.execute("""SELECT lc.id,lc.data_exclusao,l.data_referencia FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id WHERE lc.status='excluido' AND lc.atraso_exclusao_dias IS NULL
                AND lc.data_exclusao IS NOT NULL""").fetchall()
            for vinculo_id,data_exclusao,data_referencia in pendentes_atraso:
                congelado=max(0,(date.fromisoformat(data_exclusao[:10])-date.fromisoformat(data_referencia)).days)
                con.execute("UPDATE listagem_clientes SET atraso_exclusao_dias=? WHERE id=?",(congelado,vinculo_id))
            colunas_neg={r[1] for r in con.execute("PRAGMA table_info(negociacoes)")}
            colunas_parcelas = {r[1] for r in con.execute("PRAGMA table_info(negociacao_parcelas)")}
            for coluna in ("agendado_para", "agendamento_observacao"):
                if coluna not in colunas_parcelas:
                    con.execute(f"ALTER TABLE negociacao_parcelas ADD COLUMN {coluna} TEXT")
            if "primeiro_vencimento" not in colunas_neg: con.execute("ALTER TABLE negociacoes ADD COLUMN primeiro_vencimento TEXT")
            if "data_negociacao" not in colunas_neg:
                con.execute("ALTER TABLE negociacoes ADD COLUMN data_negociacao TEXT")
                con.execute("""UPDATE negociacoes SET data_negociacao=COALESCE(substr(atualizado_em,1,10),
                    (SELECT data_referencia FROM listagens WHERE id=negociacoes.listagem_id))""")
            colunas_promessas={r[1] for r in con.execute("PRAGMA table_info(promessas_pagamento)")}
            migracoes_promessas={
                "origem":"TEXT NOT NULL DEFAULT 'manual'",
                "encerrada_em":"TEXT",
                "encerrada_motivo":"TEXT",
                "encerrada_pagamento_id":"INTEGER REFERENCES historico_pagamentos(id) ON DELETE SET NULL",
            }
            for coluna,definicao in migracoes_promessas.items():
                if coluna not in colunas_promessas:
                    con.execute(f"ALTER TABLE promessas_pagamento ADD COLUMN {coluna} {definicao}")
            con.execute("""UPDATE promessas_pagamento
                SET status='encerrada_pagamento',
                    encerrada_em=COALESCE(encerrada_em,
                        (SELECT lc.data_exclusao FROM listagem_clientes lc
                         WHERE lc.id=promessas_pagamento.vinculo_id),
                        ?),
                    encerrada_motivo=COALESCE(encerrada_motivo,'Pagamento total'),
                    encerrada_pagamento_id=COALESCE(encerrada_pagamento_id,
                        (SELECT hp.id FROM historico_pagamentos hp
                         WHERE hp.vinculo_id=promessas_pagamento.vinculo_id
                           AND hp.classificacao='total'
                         ORDER BY COALESCE(hp.analisado_em,hp.detectado_em) DESC,hp.id DESC
                         LIMIT 1))
                WHERE status='aguardando' AND EXISTS(
                    SELECT 1 FROM listagem_clientes lc
                    WHERE lc.id=promessas_pagamento.vinculo_id
                      AND lc.status='excluido' AND lc.motivo_exclusao='Pagamento'
                )""",(datetime.now().isoformat(timespec="seconds"),))
            con.execute("""UPDATE listagem_clientes
                SET agendado_para=NULL,agendamento_observacao=NULL
                WHERE status='excluido' AND motivo_exclusao='Pagamento'
                  AND EXISTS(SELECT 1 FROM promessas_pagamento pp
                    WHERE pp.vinculo_id=listagem_clientes.id
                      AND pp.status='encerrada_pagamento')""")
            con.execute("""CREATE INDEX IF NOT EXISTS idx_promessas_integracao
                ON promessas_pagamento(vinculo_id,status,data_prometida,origem)""")
            vinculos_promessas_antigas = con.execute("""SELECT DISTINCT p.vinculo_id
                FROM promessas_pagamento p WHERE p.status='aguardando'
                AND EXISTS (SELECT 1 FROM promessas_pagamento nova
                    WHERE nova.vinculo_id=p.vinculo_id AND nova.id>p.id)""").fetchall()
            for registro in vinculos_promessas_antigas:
                self._recalcular_agendamento_promessas(con, registro["vinculo_id"])
            antigos=con.execute("""SELECT id,observacao FROM listagem_clientes
                WHERE pagamento_detectado_em IS NULL AND observacao LIKE '%Pagamento encontrado em%'
                AND NOT EXISTS (SELECT 1 FROM historico_pagamentos hp
                    WHERE hp.vinculo_id=listagem_clientes.id)""").fetchall()
            for vinculo_id,observacao in antigos:
                datas=re.findall(r"Pagamento encontrado em (\d{2}/\d{2}/\d{4})",observacao or "")
                if datas:
                    datas_iso=[datetime.strptime(d,"%d/%m/%Y").date().isoformat() for d in datas]
                    con.execute("UPDATE listagem_clientes SET pagamento_detectado_em=? WHERE id=?",(max(datas_iso),vinculo_id))
            con.execute("""INSERT OR IGNORE INTO historico_pagamentos
                (vinculo_id,cliente_id,listagem_id,detectado_em)
                SELECT id,cliente_id,listagem_id,pagamento_detectado_em FROM listagem_clientes
                WHERE pagamento_detectado_em IS NOT NULL""")
            con.execute("""UPDATE listagem_clientes SET pagamento_detectado_em=NULL
                WHERE pagamento_detectado_em IS NOT NULL AND EXISTS
                (SELECT 1 FROM historico_pagamentos hp
                 WHERE hp.vinculo_id=listagem_clientes.id
                   AND hp.detectado_em=listagem_clientes.pagamento_detectado_em
                   AND hp.classificacao<>'detectado')""")
            con.execute("""INSERT INTO cobrancas_enviadas(vinculo_id,cliente_id,listagem_id,enviada_em)
                SELECT lc.id,lc.cliente_id,lc.listagem_id,lc.cobranca_enviada_em
                FROM listagem_clientes lc WHERE lc.cobranca_enviada_em IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM cobrancas_enviadas ce
                    WHERE ce.vinculo_id=lc.id AND ce.enviada_em=lc.cobranca_enviada_em)""")
            if self._gravar_ddd_inicial:
                con.execute(
                    """INSERT INTO configuracoes_sistema(chave, valor) VALUES ('ddd_padrao', ?)
                       ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor""",
                    (self._ddd_padrao,),
                )
                self._gravar_ddd_inicial = False
            salvo_ddd = con.execute(
                "SELECT valor FROM configuracoes_sistema WHERE chave='ddd_padrao'"
            ).fetchone()
            self._ddd_padrao = self.validar_ddd_padrao(salvo_ddd[0]) if salvo_ddd else self._ddd_padrao
            self._normalizar_telefones_cadastrados(con)
            con.executemany("INSERT OR IGNORE INTO motivos_exclusao(nome) VALUES (?)",
                            [("Pagamento",), ("Renegociação",), ("Outro",)])

    def _normalizar_telefones_cadastrados(self, con):
        telefones = con.execute(
            """SELECT id,telefone,telefone_2,telefone_3 FROM clientes
               WHERE TRIM(COALESCE(telefone,''))<>''
                  OR TRIM(COALESCE(telefone_2,''))<>''
                  OR TRIM(COALESCE(telefone_3,''))<>''"""
        ).fetchall()
        for cliente_id, telefone, telefone_2, telefone_3 in telefones:
            normalizados = self.normalizar_telefones(telefone, telefone_2, telefone_3)
            atuais = tuple(
                str(valor or "").strip()
                for valor in (telefone, telefone_2, telefone_3)
            )
            if normalizados != atuais:
                con.execute(
                    """UPDATE clientes SET telefone=?,telefone_2=?,telefone_3=?
                       WHERE id=?""",
                    (*normalizados, cliente_id),
                )

    def criar_backup_automatico(self, manter=15):
        """Nova cópia consistente; retém 96 recentes e uma por dia por até manter dias de uso."""
        if manter < 1:
            raise ValueError("Mantenha ao menos um dia de backups.")
        with self._lock_backup:
            origem = Path(self.caminho)
            if not origem.is_file() or not origem.stat().st_size:
                raise FileNotFoundError("O banco não foi encontrado para criar a cópia de segurança.")
            pasta = pasta_backups()
            destino = pasta / f"crediario_{date.today().isoformat()}_{datetime.now():%H%M%S_%f}_{uuid.uuid4().hex[:8]}.db"
            temporario = destino.with_suffix('.tmp')
            limite = time.monotonic() + 30
            def progresso(_status, _restante, _total):
                if time.monotonic() > limite:
                    raise TimeoutError("O backup excedeu 30 segundos. Tente novamente após concluir outras operações.")
            try:
                with closing(sqlite3.connect(origem.as_uri() + '?mode=ro', uri=True)) as leitura:
                    with closing(sqlite3.connect(temporario)) as copia:
                        leitura.backup(copia, pages=128, progress=progresso, sleep=0.05)
                        if copia.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                            raise RuntimeError("A cópia de segurança não ficou íntegra.")
                        if copia.execute('PRAGMA foreign_key_check').fetchall():
                            raise RuntimeError("A cópia de segurança contém vínculos inconsistentes.")
                temporario.replace(destino)
            except Exception:
                temporario.unlink(missing_ok=True)
                raise
            # Não reutiliza arquivos do dia: um backup antigo/inválido não pode
            # impedir a proteção de operações novas. A retenção só ocorre após validação.
            todos = sorted((p for p in pasta.glob('crediario_*.db')
                            if re.fullmatch(r'crediario_\d{4}-\d{2}-\d{2}_.+\.db', p.name)),
                           key=lambda p: p.name, reverse=True)
            preservar = set(todos[:96])
            dias = set()
            for arquivo in todos:
                dia = arquivo.name[10:20]
                if dia not in dias and len(dias) < manter:
                    preservar.add(arquivo)
                    dias.add(dia)
            for arquivo in todos:
                if arquivo not in preservar:
                    arquivo.unlink(missing_ok=True)
            return destino

    def _backup_antes_alteracao_destrutiva(self):
        if self.backups_em_alteracoes:
            self.criar_backup_automatico()

    def registrar_resultado_contato(self, vinculo_id, resultado, observacao="", _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            v=con.execute("SELECT cliente_id,listagem_id FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            if not v:
                raise ValueError("Cliente não encontrado na listagem.")
            con.execute("INSERT INTO contatos_resultados(vinculo_id,cliente_id,listagem_id,resultado,observacao,registrado_em) VALUES (?,?,?,?,?,?)",
                (vinculo_id,v[0],v[1],resultado,observacao.strip(),datetime.now().isoformat(timespec="seconds")))

    def salvar_promessa(self, vinculo_id, data_prometida, valor=None, observacao="", _con=None):
        date.fromisoformat(data_prometida)
        if valor is not None:
            try:
                valor_decimal=Decimal(str(valor))
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError("O valor prometido é inválido.") from None
            if not valor_decimal.is_finite() or valor_decimal<=0:
                raise ValueError("O valor prometido deve ser finito e maior que zero.")
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            v=con.execute("""SELECT cliente_id,status,motivo_exclusao
                FROM listagem_clientes WHERE id=?""",(vinculo_id,)).fetchone()
            if not v:
                raise ValueError("Cliente não encontrado na listagem.")
            if v["status"]!="em_aberto":
                raise ValueError("Não é possível registrar promessa em um débito já encerrado.")
            con.execute("""INSERT INTO promessas_pagamento
                (vinculo_id,cliente_id,valor,data_prometida,observacao,criado_em,origem)
                VALUES (?,?,?,?,?,?, 'manual')""",
                (vinculo_id,v["cliente_id"],valor,data_prometida,observacao.strip(),
                 datetime.now().isoformat(timespec="seconds")))
            self._recalcular_agendamento_promessas(con,vinculo_id,novo_agendamento=True)

    def atualizar_promessa(self, promessa_id, status):
        with self.conexao() as con:
            promessa=con.execute("""SELECT pp.cliente_id,pp.vinculo_id,lc.status vinculo_status,
                    lc.motivo_exclusao
                FROM promessas_pagamento pp
                JOIN listagem_clientes lc ON lc.id=pp.vinculo_id
                WHERE pp.id=?""",(promessa_id,)).fetchone()
            if not promessa:
                raise ValueError("Promessa não encontrada.")
            if status=="aguardando" and promessa["vinculo_status"]!="em_aberto":
                raise ValueError("Não é possível reabrir promessa de um débito encerrado.")
            if status=="aguardando" and con.execute("""SELECT 1 FROM promessas_pagamento
                WHERE vinculo_id=? AND id>? LIMIT 1""",
                (promessa["vinculo_id"],promessa_id)).fetchone():
                raise ValueError("Esta promessa foi substituída. Registre uma nova promessa de pagamento.")
            encerramento = status=="encerrada_pagamento"
            con.execute("""UPDATE promessas_pagamento SET status=?,
                    encerrada_em=CASE WHEN ? THEN COALESCE(encerrada_em,?) ELSE NULL END,
                    encerrada_motivo=CASE WHEN ? THEN COALESCE(encerrada_motivo,'Pagamento total') ELSE NULL END,
                    encerrada_pagamento_id=CASE WHEN ? THEN encerrada_pagamento_id ELSE NULL END
                WHERE id=?""",
                (status,encerramento,datetime.now().isoformat(timespec="seconds"),
                 encerramento,encerramento,promessa_id))
            self._recalcular_agendamento_promessas(con,promessa["vinculo_id"])
            if promessa:
                con.execute("INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                    (promessa["cliente_id"],promessa["vinculo_id"],"Promessa",
                     f"Status da promessa atualizado para {status}.",datetime.now().isoformat(timespec="seconds")))

    @staticmethod
    def _recalcular_agendamento_promessas(con, vinculo_id, *, novo_agendamento=False):
        # A ordem de inserção define a promessa atual, independentemente do vencimento.
        con.execute("""UPDATE promessas_pagamento SET status='substituida',
                encerrada_em=?,encerrada_motivo='Substituída por promessa mais recente',
                encerrada_pagamento_id=NULL
            WHERE vinculo_id=? AND status='aguardando'
              AND id<(SELECT MAX(id) FROM promessas_pagamento WHERE vinculo_id=?)""",
            (datetime.now().isoformat(timespec="seconds"),vinculo_id,vinculo_id))
        proxima=con.execute("""SELECT data_prometida,observacao
            FROM (
            SELECT data_prometida,observacao,id,0 AS origem
            FROM promessas_pagamento
            WHERE vinculo_id=? AND status='aguardando'
            UNION ALL
            SELECT p.agendado_para,
                'Parcela nº ' || p.numero || ' (acordo #' || n.id || ')' ||
                CASE WHEN COALESCE(p.agendamento_observacao,'')<>''
                    THEN ': ' || p.agendamento_observacao ELSE '' END,
                p.id,1
            FROM negociacao_parcelas p JOIN negociacoes n ON n.id=p.negociacao_id
            WHERE n.vinculo_id=? AND n.status='ativa' AND p.status='aberta'
                AND p.agendado_para IS NOT NULL)
            ORDER BY data_prometida,origem,id LIMIT 1""",(vinculo_id,vinculo_id)).fetchone()
        data_agendada, observacao = proxima if proxima else (None, None)
        con.execute("""UPDATE listagem_clientes SET agendado_para=?,agendamento_observacao=?,
            primeiro_envio_apos_agendamento_id=CASE
                WHEN NOT ? AND agendado_para IS ? AND agendamento_observacao IS ?
                THEN primeiro_envio_apos_agendamento_id END
            WHERE id=?""",(data_agendada,observacao,novo_agendamento,data_agendada,observacao,vinculo_id))

    def _encerrar_promessas_por_pagamento(self,con,vinculo_id,pagamento_id,momento):
        promessas=con.execute("""SELECT id,cliente_id FROM promessas_pagamento
            WHERE vinculo_id=? AND status='aguardando'""",(vinculo_id,)).fetchall()
        if not promessas:
            return 0
        con.execute("""UPDATE promessas_pagamento
            SET status='encerrada_pagamento',encerrada_em=?,
                encerrada_motivo='Pagamento total',encerrada_pagamento_id=?
            WHERE vinculo_id=? AND status='aguardando'""",
            (momento,pagamento_id,vinculo_id))
        self._recalcular_agendamento_promessas(con,vinculo_id)
        for promessa in promessas:
            con.execute("""INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                VALUES (?,?,?,?,?)""",
                (promessa["cliente_id"],vinculo_id,"Promessa",
                 "Promessa encerrada após confirmação de pagamento total.",momento))
        return len(promessas)

    def _reabrir_promessas_de_pagamento_corrigido(self,con,vinculo_id,pagamento_id,momento):
        promessas=con.execute("""SELECT id,cliente_id FROM promessas_pagamento
            WHERE vinculo_id=? AND status='encerrada_pagamento'
              AND encerrada_pagamento_id=?
              AND date(data_prometida)>=date('now','localtime')""",
            (vinculo_id,pagamento_id)).fetchall()
        if not promessas:
            return 0
        con.execute("""UPDATE promessas_pagamento
            SET status='aguardando',encerrada_em=NULL,encerrada_motivo=NULL,
                encerrada_pagamento_id=NULL
            WHERE vinculo_id=? AND status='encerrada_pagamento'
              AND encerrada_pagamento_id=?
              AND date(data_prometida)>=date('now','localtime')""",
            (vinculo_id,pagamento_id))
        self._recalcular_agendamento_promessas(con,vinculo_id)
        for promessa in promessas:
            con.execute("""INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                VALUES (?,?,?,?,?)""",
                (promessa["cliente_id"],vinculo_id,"Promessa",
                 "Promessa reaberta após correção do pagamento total.",momento))
        return len(promessas)

    def promessas_cliente(self, cliente_id):
        with self.conexao() as con:return self._linhas(con.execute("SELECT * FROM promessas_pagamento WHERE cliente_id=? ORDER BY id DESC",(cliente_id,)))

    @staticmethod
    def _linhas(cursor):
        return [dict(r) for r in cursor.fetchall()]

    @staticmethod
    def _indice_mes(data_referencia):
        referencia=date.fromisoformat(data_referencia)
        return referencia.year*12+referencia.month

    def _aplicar_flags_listagens(self, con, registros):
        if not registros:
            return registros
        clientes=sorted({registro["cliente_id"] for registro in registros})
        ocorrencias={cliente_id:[] for cliente_id in clientes}
        for inicio in range(0,len(clientes),900):
            lote=clientes[inicio:inicio+900]
            marcadores=",".join("?" for _ in lote)
            for ocorrencia in con.execute(f"""SELECT lc.cliente_id,lc.listagem_id,l.data_referencia
                    FROM listagem_clientes lc JOIN listagens l ON l.id=lc.listagem_id
                    WHERE l.arquivada=0 AND lc.status='em_aberto' AND lc.etapa_cobranca<>'spc'
                      AND lc.cliente_id IN ({marcadores})
                    ORDER BY l.data_referencia,l.id""",lote):
                ocorrencias[ocorrencia["cliente_id"]].append(dict(ocorrencia))
        for registro in registros:
            registro["flag_cor"]=None
            registro["flag_descricao"]=""
            registro["flag_datas"]=""
            if registro.get("status")!="em_aberto":
                continue
            mes_atual=self._indice_mes(registro["data_referencia"])
            outras=[ocorrencia for ocorrencia in ocorrencias.get(registro["cliente_id"],[])
                    if ocorrencia["listagem_id"]!=registro["listagem_id"]]
            passadas=[ocorrencia for ocorrencia in outras
                      if self._indice_mes(ocorrencia["data_referencia"])<mes_atual]
            proximo_mes=[ocorrencia for ocorrencia in outras
                         if self._indice_mes(ocorrencia["data_referencia"])==mes_atual+1]

            def datas_formatadas(lista):
                return ", ".join(date.fromisoformat(item["data_referencia"]).strftime("%d/%m/%Y")
                    for item in lista)

            if passadas:
                distancias=[mes_atual-self._indice_mes(item["data_referencia"]) for item in passadas]
                if len(passadas)>=3 or max(distancias)>=3:
                    registro["flag_cor"]="vermelha"
                    criterio="três ou mais listagens anteriores ou histórico de três meses ou mais"
                elif len(passadas)>=2 or 2 in distancias:
                    registro["flag_cor"]="laranja"
                    criterio="duas listagens anteriores ou histórico de dois meses"
                else:
                    registro["flag_cor"]="amarela"
                    criterio="listagem do mês anterior"
                registro["flag_datas"]=datas_formatadas(passadas)
                registro["flag_descricao"]=(
                    f'Flag {registro["flag_cor"]}: {criterio}. '
                    f'Datas em aberto: {registro["flag_datas"]}.')
            elif proximo_mes:
                registro["flag_cor"]="verde"
                registro["flag_datas"]=datas_formatadas(proximo_mes)
                registro["flag_descricao"]=(
                    "Flag verde: sem listagem passada em aberto e presente na listagem do mês seguinte. "
                    f'Data em aberto: {registro["flag_datas"]}.')
        return registros

    @staticmethod
    def normalizar_nome_cliente(nome):
        return " ".join(re.sub(r"\*+","",str(nome or "")).split())

    def _normalizar_numero_telefone(self, telefone):
        digitos = re.sub(r"\D", "", str(telefone or ""))
        if len(digitos) in (8, 9) and self._ddd_padrao:
            digitos = f"{self._ddd_padrao}{digitos}"
        elif len(digitos) in (12, 13) and digitos.startswith("55"):
            digitos = digitos[2:]
        return digitos

    def normalizar_telefones(self, *telefones):
        """Retorna até três números nacionais, somente com dígitos e sem repetição."""
        resultado = []
        for telefone in telefones:
            partes = re.split(r"[/;|,\n]+", str(telefone or ""))
            for parte in partes:
                numero = self._normalizar_numero_telefone(parte)
                if numero and numero not in resultado:
                    resultado.append(numero)
                if len(resultado) == 3:
                    return tuple(resultado)
        return tuple(resultado + [""] * (3 - len(resultado)))

    def normalizar_telefone_cliente(self, telefone):
        return self.normalizar_telefones(telefone)[0]

    def salvar_cliente(self, codigo, nome, cpf="", telefone="", cidade="", telefone_2="",
                       telefone_3="", _con=None, atualizar_existente=True):
        codigo, nome = str(codigo).strip(), self.normalizar_nome_cliente(nome)
        telefones_novos = self.normalizar_telefones(telefone, telefone_2, telefone_3)
        if not codigo:
            raise ValueError("O código ERP é obrigatório.")
        nome_novo = nome or "Sem nome"
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            existente = con.execute(
                """SELECT id,telefone,telefone_2,telefone_3 FROM clientes
                   WHERE codigo_erp=?""", (codigo,)
            ).fetchone()
            if existente:
                if atualizar_existente:
                    telefones_finais = self.normalizar_telefones(
                        existente["telefone"], existente["telefone_2"],
                        existente["telefone_3"], *telefones_novos
                    )
                    con.execute("""UPDATE clientes SET nome=?,
                        cpf=CASE WHEN ?<>'' THEN ? ELSE cpf END,
                        telefone=?,telefone_2=?,telefone_3=?,
                        cidade=CASE WHEN ?<>'' THEN ? ELSE cidade END
                        WHERE id=?""",
                        (nome_novo, str(cpf or '').strip(), str(cpf or '').strip(),
                         *telefones_finais, str(cidade or '').strip(),
                         str(cidade or '').strip(), existente["id"]))
                return existente["id"]
            cur = con.execute("""INSERT INTO clientes
                (codigo_erp,nome,cpf,telefone,telefone_2,telefone_3,cidade)
                VALUES (?,?,?,?,?,?,?)""",
                (codigo, nome_novo, str(cpf or '').strip(), *telefones_novos,
                 str(cidade or '').strip()))
            return cur.lastrowid

    def atualizar_cliente(self, cliente_id, codigo, nome, cpf="", telefone="", cidade="",
                          telefone_2="", telefone_3=""):
        codigo, nome = str(codigo).strip(), self.normalizar_nome_cliente(nome)
        telefones = self.normalizar_telefones(telefone, telefone_2, telefone_3)
        if not codigo or not nome:raise ValueError("Código ERP e nome são obrigatórios.")
        with self.conexao() as con:
            existente=con.execute("SELECT id FROM clientes WHERE codigo_erp=? AND id<>?",(codigo,cliente_id)).fetchone()
            if existente:raise ValueError("Já existe outro cliente com este código ERP.")
            cur=con.execute("""UPDATE clientes SET codigo_erp=?,nome=?,cpf=?,telefone=?,
                telefone_2=?,telefone_3=?,cidade=? WHERE id=?""",
                (codigo,nome,str(cpf or "").strip(),*telefones,
                 str(cidade or "").strip(),cliente_id))
            if not cur.rowcount:raise ValueError("Cliente não encontrado.")
            vinculo=con.execute("SELECT id FROM listagem_clientes WHERE cliente_id=? ORDER BY id DESC LIMIT 1",
                (cliente_id,)).fetchone()
            con.execute("INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                (cliente_id,vinculo[0] if vinculo else None,"Cadastro","Cadastro do cliente atualizado.",
                 datetime.now().isoformat(timespec="seconds")))
            return True

    def mesclar_telefones_cliente(self, cliente_id, *telefones, _con=None):
        """Acrescenta telefones novos sem substituir ou duplicar os já cadastrados."""
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            atual = con.execute(
                "SELECT telefone,telefone_2,telefone_3 FROM clientes WHERE id=?",
                (cliente_id,),
            ).fetchone()
            if not atual:
                raise ValueError("Cliente não encontrado.")
            anteriores = tuple(str(atual[chave] or "") for chave in atual.keys())
            finais = self.normalizar_telefones(*anteriores, *telefones)
            if finais == anteriores:
                return False
            con.execute(
                "UPDATE clientes SET telefone=?,telefone_2=?,telefone_3=? WHERE id=?",
                (*finais, cliente_id),
            )
            return True

    def telefones_validos_planilha(self, *telefones):
        """Filtra marcadores do ERP e retorna somente telefones brasileiros plausíveis."""
        resultado = []
        for telefone in telefones:
            for parte in re.split(r"[/;|,\n]+", str(telefone or "")):
                numero = self._normalizar_numero_telefone(parte)
                if len(numero) in (10, 11):
                    ddd_valido = numero[0] != "0" and numero[1] != "0"
                    tamanho_valido = (
                        len(numero) == 10 and numero[2] in "23456789"
                    ) or (
                        len(numero) == 11 and numero[2] == "9"
                    )
                    valido = ddd_valido and tamanho_valido
                elif not self._ddd_padrao and len(numero) in (8, 9):
                    valido = (
                        len(numero) == 8 and numero[0] in "23456789"
                    ) or (
                        len(numero) == 9 and numero[0] == "9"
                    )
                else:
                    valido = False
                if valido and numero not in resultado:
                    resultado.append(numero)
                if len(resultado) == 3:
                    return tuple(resultado)
        return tuple(resultado)

    def preencher_dados_vazios_cliente_planilha(
        self, cliente_id, nome="", cpf="", cidade="", *telefones, _con=None
    ):
        """Complementa vazios usando a planilha sem substituir conteúdo cadastrado."""
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            atual = con.execute(
                """SELECT nome,cpf,cidade,telefone,telefone_2,telefone_3
                   FROM clientes WHERE id=?""",
                (cliente_id,),
            ).fetchone()
            if not atual:
                raise ValueError("Cliente não encontrado.")

            nome_planilha = self.normalizar_nome_cliente(nome)
            cpf_planilha = str(cpf or "").strip()
            cidade_planilha = str(cidade or "").strip()
            nome_atual = str(atual["nome"] or "").strip()
            valores = {
                "nome": nome_planilha if nome_atual in ("", "Sem nome") and nome_planilha else nome_atual,
                "cpf": cpf_planilha if not str(atual["cpf"] or "").strip() and cpf_planilha else str(atual["cpf"] or "").strip(),
                "cidade": cidade_planilha if not str(atual["cidade"] or "").strip() and cidade_planilha else str(atual["cidade"] or "").strip(),
            }
            campos_preenchidos = [
                campo for campo in ("nome", "cpf", "cidade")
                if valores[campo] != str(atual[campo] or "").strip()
            ]

            chaves_telefone = ("telefone", "telefone_2", "telefone_3")
            telefones_finais = [str(atual[chave] or "").strip() for chave in chaves_telefone]
            conhecidos = {
                self._normalizar_numero_telefone(valor)
                for valor in telefones_finais if valor
            }
            telefones_adicionados = []
            for numero in self.telefones_validos_planilha(*telefones):
                if numero in conhecidos:
                    continue
                try:
                    indice_vazio = telefones_finais.index("")
                except ValueError:
                    break
                telefones_finais[indice_vazio] = numero
                conhecidos.add(numero)
                telefones_adicionados.append(numero)

            if campos_preenchidos or telefones_adicionados:
                con.execute(
                    """UPDATE clientes SET nome=?,cpf=?,cidade=?,telefone=?,
                       telefone_2=?,telefone_3=? WHERE id=?""",
                    (
                        valores["nome"], valores["cpf"], valores["cidade"],
                        *telefones_finais, cliente_id,
                    ),
                )
            return {
                "campos_preenchidos": campos_preenchidos,
                "telefones_adicionados": telefones_adicionados,
            }

    def resumo_exclusao_listagens_cliente(self, cliente_id):
        """Resume os vínculos abertos que serão excluídos, sem apagar o cliente."""
        with self.conexao() as con:
            cliente=con.execute("SELECT id,codigo_erp,nome FROM clientes WHERE id=?",(cliente_id,)).fetchone()
            if not cliente:return None
            listagens=self._linhas(con.execute("""SELECT lc.id vinculo_id,l.nome_listagem,l.data_referencia,
                    lc.etapa_cobranca
                FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE l.arquivada=0 AND lc.cliente_id=? AND lc.status='em_aberto'
                ORDER BY l.data_referencia DESC,l.id DESC,lc.id DESC""",(cliente_id,)))
            return {
                "id":cliente["id"],
                "codigo_erp":cliente["codigo_erp"],
                "nome":cliente["nome"],
                "listagens":listagens,
                "em_spc":any(item["etapa_cobranca"] == "spc" for item in listagens),
                "em_negociacao":any(item["etapa_cobranca"] == "negociacao" for item in listagens),
                "em_carta":any(item["etapa_cobranca"] == "carta_enviada" for item in listagens),
            }

    def excluir_cliente_de_todas_listagens(self, cliente_id):
        """Exclui todos os vínculos abertos, preservando cadastro e histórico operacional."""
        momento=datetime.now().isoformat(timespec="seconds")
        with self.conexao() as con:
            cliente=con.execute("SELECT id,codigo_erp,nome FROM clientes WHERE id=?",(cliente_id,)).fetchone()
            if not cliente:return None
            vinculos=con.execute("""SELECT lc.id,l.data_referencia
                FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE l.arquivada=0 AND lc.cliente_id=? AND lc.status='em_aberto'""",(cliente_id,)).fetchall()
            for vinculo in vinculos:
                atraso=max(0,(date.today()-date.fromisoformat(vinculo["data_referencia"])).days)
                con.execute("""UPDATE listagem_clientes SET status='excluido',
                    motivo_exclusao='Removido de todas as listagens',
                    origem_exclusao='manual',
                    observacao='Exclusão realizada pela Central do Cliente.',
                    data_exclusao=?,atraso_exclusao_dias=? WHERE id=?""",
                    (momento,atraso,vinculo["id"]))
            return {"id":cliente["id"],"codigo_erp":cliente["codigo_erp"],
                    "nome":cliente["nome"],"listagens":len(vinculos)}

    def criar_listagem(self, nome, data_referencia):
        date.fromisoformat(data_referencia)
        with self.conexao() as con:
            cur = con.execute("INSERT INTO listagens(nome_listagem,data_referencia,data_criacao) VALUES (?,?,?)",
                              (nome.strip(), data_referencia, datetime.now().isoformat(timespec="seconds")))
            return cur.lastrowid

    def listar_listagens(self):
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT l.*,
                SUM(CASE WHEN lc.status='em_aberto' THEN 1 ELSE 0 END) abertos,
                SUM(CASE WHEN lc.status='excluido' THEN 1 ELSE 0 END) excluidos,
                COUNT(lc.id) total_clientes,
                SUM(CASE WHEN EXISTS(SELECT 1 FROM cobrancas_enviadas ce WHERE ce.vinculo_id=lc.id) THEN 1 ELSE 0 END) cobrados,
                SUM(CASE WHEN lc.pagamento_detectado_em IS NOT NULL THEN 1 ELSE 0 END) pagamentos_detectados,
                (SELECT COUNT(DISTINCT hp.cliente_id) FROM historico_pagamentos hp
                 WHERE hp.listagem_id=l.id AND hp.classificacao='total') pagamentos_totais,
                SUM(CASE WHEN lc.status='em_aberto' AND TRIM(COALESCE(c.telefone,''))='' THEN 1 ELSE 0 END) sem_telefone
                FROM listagens l LEFT JOIN listagem_clientes lc ON lc.listagem_id=l.id
                LEFT JOIN clientes c ON c.id=lc.cliente_id
                WHERE l.arquivada=0 AND l.visivel_listagens=1
                GROUP BY l.id ORDER BY l.data_referencia DESC,l.id DESC"""))

    def excluir_listagem(self, listagem_id):
        """Arquiva a listagem sem remover vínculos, negociações ou históricos."""
        with self.conexao() as con:
            listagem = con.execute(
                "SELECT id,data_referencia,arquivada,visivel_listagens FROM listagens WHERE id=?",
                (listagem_id,),
            ).fetchone()
            if not listagem:
                return None
            resumo = con.execute("""SELECT
                COUNT(lc.id) clientes,
                (SELECT COUNT(1) FROM cobrancas_enviadas WHERE listagem_id=?) cobrancas,
                (SELECT COUNT(1) FROM negociacoes WHERE listagem_id=?) negociacoes
                FROM listagem_clientes lc WHERE lc.listagem_id=?""",
                (listagem_id, listagem_id, listagem_id)).fetchone()
            con.execute(
                "UPDATE listagens SET arquivada=1,visivel_listagens=0 WHERE id=?",
                (listagem_id,),
            )
            return {
                "id": listagem["id"], "data_referencia": listagem["data_referencia"],
                "clientes": resumo["clientes"], "cobrancas": resumo["cobrancas"],
                "negociacoes": resumo["negociacoes"], "arquivada": True,
            }

    def adicionar_cliente_listagem(self, listagem_id, cliente_id, _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            cur = con.execute("INSERT OR IGNORE INTO listagem_clientes(listagem_id,cliente_id) VALUES (?,?)",
                              (listagem_id, cliente_id))
            return cur.rowcount > 0

    def clientes_da_listagem(self, listagem_id):
        with self.conexao() as con:
            registros=self._linhas(con.execute(f"""SELECT lc.id vinculo_id,lc.*,c.codigo_erp,c.nome,c.cpf,c.telefone,c.telefone_2,c.telefone_3,c.cidade,l.data_referencia,l.nome_listagem,
                (SELECT MAX(ce.enviada_em) FROM cobrancas_enviadas ce WHERE ce.vinculo_id=lc.id) AS ultima_cobranca,
                (SELECT COUNT(*) FROM cobrancas_enviadas ce WHERE ce.vinculo_id=lc.id) AS total_cobrancas,
                EXISTS(SELECT 1 FROM cobrancas_enviadas ce
                 WHERE ce.vinculo_id=lc.id AND ce.tipo_registro='cobranca'
                   AND ce.id>=lc.primeiro_envio_apos_agendamento_id) AS agendamento_desconsiderado,
                outra.enviada_em AS cobranca_outra_listagem_em,
                origem.nome_listagem AS cobranca_outra_listagem_nome,
                (SELECT ti.registrado_em FROM telefones_invalidos ti
                 WHERE ti.vinculo_id=lc.id AND ti.resolvido_em IS NULL
                 ORDER BY ti.registrado_em DESC,ti.id DESC LIMIT 1) AS telefone_invalido_em,
                (SELECT cr.resultado FROM contatos_resultados cr WHERE cr.vinculo_id=lc.id
                 ORDER BY cr.registrado_em DESC,cr.id DESC LIMIT 1) AS ultimo_resultado,
                (SELECT cr.registrado_em FROM contatos_resultados cr WHERE cr.vinculo_id=lc.id
                 ORDER BY cr.registrado_em DESC,cr.id DESC LIMIT 1) AS ultimo_resultado_em,
                (SELECT COUNT(*) FROM listagem_clientes outros
                 JOIN listagens lo ON lo.id=outros.listagem_id
                 WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto' AND outros.etapa_cobranca<>'spc') AS total_listagens_abertas,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                 JOIN listagens lo ON lo.id=outros.listagem_id
                 WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.etapa_cobranca='spc') AS em_spc,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                 JOIN listagens lo ON lo.id=outros.listagem_id
                 WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.etapa_cobranca='negociacao') AS em_negociacao,
                EXISTS(SELECT 1 FROM historico_pagamentos hp
                 WHERE hp.vinculo_id=lc.id AND hp.classificacao='parcial') AS teve_pagamento_parcial,
                (SELECT GROUP_CONCAT(substr(l2.data_referencia,9,2)||'/'||substr(l2.data_referencia,6,2)||'/'||substr(l2.data_referencia,1,4), ', ') FROM listagem_clientes outros
                 JOIN listagens l2 ON l2.id=outros.listagem_id
                 WHERE l2.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto' AND outros.etapa_cobranca<>'spc'
                   AND outros.listagem_id<>lc.listagem_id) AS outras_listagens
                FROM listagem_clientes lc JOIN clientes c ON c.id=lc.cliente_id JOIN listagens l ON l.id=lc.listagem_id
                {_COBRANCA_OUTRA_LISTAGEM}
                WHERE lc.listagem_id=:listagem ORDER BY CASE lc.status WHEN 'em_aberto' THEN 0 ELSE 1 END,c.nome""",
                {"agora": datetime.now().isoformat(timespec="seconds"), "listagem": listagem_id}))
            self._anexar_listagens_abertas(con, registros)
            return self._aplicar_flags_listagens(con,registros)

    def contexto_whatsapp(self, vinculo_id):
        """Lê o cadastro e as pendências atuais sem criar cobrança ou alterar etapas."""
        with self.conexao() as con:
            registro = con.execute("""SELECT lc.*,lc.id vinculo_id,c.nome,c.codigo_erp,c.cidade,
                    c.telefone,c.telefone_2,c.telefone_3,l.nome_listagem,l.data_referencia,
                    EXISTS(SELECT 1 FROM telefones_invalidos ti
                        WHERE ti.vinculo_id=lc.id AND ti.resolvido_em IS NULL) telefone_invalido_em
                FROM listagem_clientes lc JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id WHERE lc.id=?""", (vinculo_id,)).fetchone()
            if not registro:
                raise ValueError("Cliente não encontrado na listagem.")
            registro = dict(registro)
            self._anexar_listagens_abertas(con, [registro])
            if registro["status"] != "em_aberto" or not any(
                r["vinculo_id"] == vinculo_id for r in registro["listagens_abertas"]
            ):
                raise ValueError("Selecione um cliente de uma listagem em aberto para iniciar a cobrança.")
            return registro

    def buscar_clientes(self, termo=""):
        termo = f"%{termo.strip()}%"
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT * FROM clientes WHERE nome LIKE ? COLLATE NOCASE
                OR codigo_erp LIKE ? ORDER BY nome LIMIT 300""", (termo, termo)))

    def total_clientes(self):
        with self.conexao() as con:
            return int(con.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] or 0)

    def cliente(self, cliente_id):
        with self.conexao() as con:
            row = con.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
            return dict(row) if row else None

    def vinculos_cliente_para_central(self, cliente_id):
        """Retorna os vínculos do cliente com os dados necessários para abrir a Central de Ações."""
        with self.conexao() as con:
            registros=self._linhas(con.execute("""SELECT lc.id vinculo_id,lc.*,c.codigo_erp,c.nome,c.cpf,
                    c.telefone,c.telefone_2,c.telefone_3,c.cidade,l.data_referencia,l.nome_listagem,
                    (SELECT MAX(ce.enviada_em) FROM cobrancas_enviadas ce
                     WHERE ce.vinculo_id=lc.id) ultima_cobranca,
                    (SELECT COUNT(*) FROM cobrancas_enviadas ce
                     WHERE ce.vinculo_id=lc.id) total_cobrancas,
                    (SELECT ti.registrado_em FROM telefones_invalidos ti
                     WHERE ti.vinculo_id=lc.id AND ti.resolvido_em IS NULL
                     ORDER BY ti.registrado_em DESC,ti.id DESC LIMIT 1) telefone_invalido_em,
                    (SELECT COUNT(*) FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto') total_listagens_abertas,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                 JOIN listagens lo ON lo.id=outros.listagem_id
                 WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='spc') em_spc,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                 JOIN listagens lo ON lo.id=outros.listagem_id
                 WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='negociacao') em_negociacao
                FROM listagem_clientes lc
                JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND (
                    l.arquivada=0 OR (
                        lc.etapa_cobranca='negociacao'
                        AND EXISTS(
                            SELECT 1 FROM negociacoes na
                            JOIN negociacao_parcelas npa ON npa.negociacao_id=na.id
                            WHERE na.vinculo_id=lc.id AND na.status='ativa'
                              AND npa.status='aberta'
                        )
                    )
                )
                ORDER BY CASE lc.status WHEN 'em_aberto' THEN 0 ELSE 1 END,
                    l.data_referencia DESC,lc.id DESC""",(cliente_id,)))
            return self._aplicar_flags_listagens(con,registros)

    def historico_cobrancas(self, cliente_id):
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT ce.*,
                    l.nome_listagem,l.data_referencia
                FROM cobrancas_enviadas ce JOIN listagens l ON l.id=ce.listagem_id
                WHERE ce.cliente_id=? ORDER BY ce.enviada_em DESC,ce.id DESC""", (cliente_id,)))

    def atualizar_acompanhamento(self, vinculo_id, etapa, agendado_para=None, observacao="", _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            con.execute("UPDATE listagem_clientes SET etapa_cobranca=? WHERE id=?",(etapa,vinculo_id))
            vinculo=con.execute("SELECT cliente_id FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            if not vinculo:
                raise ValueError("Cliente não encontrado na listagem.")
            if agendado_para is None:
                self._recalcular_agendamento_promessas(con,vinculo_id)
            else:
                con.execute("""UPDATE listagem_clientes SET agendado_para=?,agendamento_observacao=?,
                    primeiro_envio_apos_agendamento_id=NULL WHERE id=?""",
                    (agendado_para,observacao.strip(),vinculo_id))
            if vinculo:
                con.execute("INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                    (vinculo["cliente_id"],vinculo_id,"Acompanhamento",
                     f"Etapa de cobrança atualizada para {etapa}.",datetime.now().isoformat(timespec="seconds")))
            agenda=con.execute("SELECT agendado_para FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            return {"promessa_preservada":bool(agenda and agenda["agendado_para"] and agendado_para is None)}

    def sugestoes_cobranca(self, etapa, hoje=None):
        with self.conexao() as con:
            return self._sugestoes_cobranca(con, etapa, hoje or date.today())

    def _sugestoes_cobranca(self, con, etapa, hoje, vinculo_id=None):
        if etapa not in {"carta_enviada", "spc"}:
            raise ValueError("Tipo de sugestão inválido.")
        # Escolhe o vínculo antes de aplicar o descarte, para que outro vínculo
        # do mesmo cliente não apareça no lugar da sugestão removida.
        dados = self._linhas(con.execute(f"""
            WITH candidatas AS (
                SELECT lc.id vinculo_id, lc.cliente_id, lc.listagem_id, lc.etapa_cobranca,
                    lc.carta_enviada_em, lc.observacao,
                    c.nome, c.codigo_erp, c.cpf, c.cidade, c.telefone, c.telefone_2, c.telefone_3,
                    l.nome_listagem, l.data_referencia,
                    COALESCE(NULLIF(lc.encaminhar_spc_em, ''), date(lc.carta_enviada_em, :prazo_padrao))
                        AS prazo_spc,
                    ROW_NUMBER() OVER (
                        PARTITION BY lc.cliente_id ORDER BY l.data_referencia, l.id
                    ) AS ordem
                FROM listagem_clientes lc
                JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE l.arquivada=0 AND lc.status='em_aberto'
                  AND (:vinculo IS NULL OR lc.cliente_id=(
                      SELECT cliente_id FROM listagem_clientes WHERE id=:vinculo
                  ))
                  AND (:etapa='carta_enviada' OR (
                      lc.etapa_cobranca='carta_enviada' AND date(lc.carta_enviada_em)<=:hoje
                      AND date(COALESCE(NULLIF(lc.encaminhar_spc_em, ''),
                          date(lc.carta_enviada_em, :prazo_padrao)))<=:hoje
                  ))
                  AND NOT EXISTS (
                      SELECT 1 FROM listagem_clientes outro
                      JOIN listagens lo ON lo.id=outro.listagem_id
                      WHERE outro.cliente_id=lc.cliente_id AND lo.arquivada=0
                        AND (outro.etapa_cobranca='spc'
                            OR (:etapa='carta_enviada' AND outro.etapa_cobranca='carta_enviada'))
                  )
            )
            SELECT lc.*, outra.enviada_em AS cobranca_outra_listagem_em,
                origem.nome_listagem AS cobranca_outra_listagem_nome
            FROM candidatas lc
            {_COBRANCA_OUTRA_LISTAGEM}
            WHERE lc.ordem=1 AND (:etapa='spc' OR lc.etapa_cobranca='cobranca')
              AND (:vinculo IS NULL OR lc.vinculo_id=:vinculo)
              AND NOT EXISTS (
                  SELECT 1 FROM sugestoes_cobranca_descartadas d
                  WHERE d.vinculo_id=lc.vinculo_id AND d.etapa=:etapa
              )
            ORDER BY lc.data_referencia, lc.nome
        """, {"etapa": etapa, "hoje": hoje.isoformat(), "vinculo": vinculo_id,
              "agora": datetime.now().isoformat(timespec="seconds"),
              "prazo_padrao": f"+{self.PRAZO_CARTA_SPC_DIAS} days"}))
        if etapa == "spc":
            return dados
        elegiveis = []
        for item in dados:
            referencia = date.fromisoformat(item["data_referencia"])
            elegivel_em = self._somar_meses(referencia, self.MESES_ATRASO_SUGESTAO_CARTA)
            if elegivel_em <= hoje:
                item["elegivel_em"] = elegivel_em.isoformat()
                elegiveis.append(item)
        return elegiveis

    def resolver_sugestao_cobranca(self, etapa, vinculo_id, *, data_registro=None,
                                  prazo_dias=PRAZO_CARTA_SPC_DIAS, hoje=None):
        hoje = hoje or date.today()
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            sugestoes = self._sugestoes_cobranca(con, etapa, hoje, vinculo_id)
            if not sugestoes:
                raise ValueError("A sugestão deixou de estar disponível. Confira a lista atualizada.")
            if data_registro is None:
                con.execute("INSERT INTO sugestoes_cobranca_descartadas VALUES (?,?)", (vinculo_id, etapa))
                return
            try:
                data = date.fromisoformat(data_registro)
            except ValueError as exc:
                raise ValueError("Informe uma data válida no formato dd/mm/aaaa.") from exc
            if data > hoje:
                raise ValueError("A data do registro não pode estar no futuro.")
            if etapa == "carta_enviada":
                if not 1 <= prazo_dias <= 180:
                    raise ValueError("Informe um prazo para SPC entre 1 e 180 dias.")
                return self.registrar_carta(vinculo_id, data.isoformat(), prazo_dias, _con=con)
            if data < date.fromisoformat(sugestoes[0]["carta_enviada_em"]):
                raise ValueError("A data de inclusão no SPC deve ser igual ou posterior à data da carta.")
            self.registrar_spc(vinculo_id, data.isoformat(), _con=con)

    def registrar_carta(self, vinculo_id, data_envio, prazo_dias=PRAZO_CARTA_SPC_DIAS, _con=None):
        data_spc=(date.fromisoformat(data_envio)+timedelta(days=prazo_dias)).isoformat()
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            alterado=con.execute("""UPDATE listagem_clientes SET etapa_cobranca='carta_enviada',
                carta_enviada_em=?,encaminhar_spc_em=? WHERE id=?""",(data_envio,data_spc,vinculo_id))
            if not alterado.rowcount:
                raise ValueError("Vínculo não encontrado.")
        return data_spc

    def retirar_de_cartas_enviadas(self, vinculo_id, motivo=""):
        """Encerra somente o acompanhamento da carta no vínculo selecionado."""
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            vinculo = con.execute("SELECT * FROM listagem_clientes WHERE id=?", (vinculo_id,)).fetchone()
            if not vinculo or vinculo["etapa_cobranca"] != "carta_enviada":
                raise ValueError("Este registro não está mais em Cartas enviadas. Atualize a tela.")
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='cobranca' WHERE id=?", (vinculo_id,))
            descricao = (
                "Registro retirado da aba Cartas enviadas; acompanhamento retornou para Cobrança. "
                f'Carta enviada em: {vinculo["carta_enviada_em"] or "não informada"}. '
                f'Prazo registrado para SPC: {vinculo["encaminhar_spc_em"] or "não informado"}. '
                "Cadastro, histórico e situação na listagem preservados."
            )
            if str(motivo or "").strip():
                descricao += f" Motivo: {str(motivo).strip()}"
            con.execute("""INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)""",
                (vinculo["cliente_id"], vinculo_id, "Retirada de Cartas enviadas",
                 descricao, datetime.now().isoformat(timespec="seconds")))
            return True

    def registrar_spc(self, vinculo_id, data_inclusao, _con=None):
        date.fromisoformat(data_inclusao)
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            cur=con.execute("""UPDATE listagem_clientes SET etapa_cobranca='spc',spc_incluido_em=?
                WHERE id=?""",(data_inclusao,vinculo_id))
            if not cur.rowcount:
                raise ValueError("Cliente não encontrado na listagem.")

    def resumo_retirada_spc(self, vinculo_id, hoje=None):
        """Resume a situação do cliente antes de uma baixa em listagem atrasada."""
        hoje = hoje or date.today()
        with self.conexao() as con:
            origem = con.execute("""SELECT lc.cliente_id,lc.etapa_cobranca,c.nome,
                    l.nome_listagem,l.data_referencia
                FROM listagem_clientes lc
                JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.id=?""", (vinculo_id,)).fetchone()
            if not origem:
                raise ValueError("Cliente não encontrado na listagem.")
            registros = self._linhas(con.execute("""SELECT lc.id vinculo_id,
                    l.nome_listagem,l.data_referencia,lc.spc_incluido_em,lc.status
                FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND lc.etapa_cobranca='spc' AND l.arquivada=0
                ORDER BY l.data_referencia,lc.id""", (origem["cliente_id"],)))
        try:
            referencia = date.fromisoformat(origem["data_referencia"])
            listagem_atrasada = (referencia.year, referencia.month) < (hoje.year, hoje.month)
        except (TypeError, ValueError):
            listagem_atrasada = False
        return {
            "vinculo_origem": int(vinculo_id),
            "cliente_id": int(origem["cliente_id"]),
            "nome": origem["nome"] or "",
            "listagem_origem": origem["nome_listagem"] or "",
            "referencia_origem": origem["data_referencia"] or "",
            "listagem_atrasada": listagem_atrasada,
            "origem_em_spc": origem["etapa_cobranca"] == "spc",
            "registros_spc": registros,
            "quantidade_spc": len(registros),
            "deve_perguntar": bool(listagem_atrasada and registros),
        }

    def retirar_cliente_do_spc(self, vinculo_origem, motivo="", baixa_por_pagamento=False):
        """Retira todos os registros ativos do cliente da etapa SPC, sem apagar histórico."""
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            origem = con.execute("""SELECT lc.id,lc.cliente_id,lc.status,lc.etapa_cobranca,
                    lc.data_exclusao,l.nome_listagem
                FROM listagem_clientes lc JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.id=?""", (vinculo_origem,)).fetchone()
            if not origem:
                raise ValueError("Cliente não encontrado na listagem.")
            registros = con.execute("""SELECT lc.id,lc.spc_incluido_em,lc.status,l.nome_listagem
                FROM listagem_clientes lc JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND lc.etapa_cobranca='spc' AND l.arquivada=0
                ORDER BY l.data_referencia,lc.id""", (origem["cliente_id"],)).fetchall()
            if not registros:
                raise ValueError("Este cliente não está mais em SPC / Advocacia. Atualize a tela.")

            agora = datetime.now().isoformat(timespec="seconds")
            ids = [registro["id"] for registro in registros]
            placeholders = ",".join("?" for _ in ids)
            con.execute(
                f"UPDATE listagem_clientes SET etapa_cobranca='cobranca' WHERE id IN ({placeholders})",
                ids,
            )

            # Um pagamento total no próprio vínculo SPC era mantido em aberto para
            # preservar a etapa. Ao confirmar a saída do SPC, conclui também essa baixa.
            if baixa_por_pagamento and origem["id"] in ids and origem["status"] == "em_aberto":
                pagamento = con.execute("""SELECT id,analisado_em FROM historico_pagamentos
                    WHERE vinculo_id=? AND classificacao='total'
                    ORDER BY COALESCE(analisado_em,detectado_em) DESC,id DESC LIMIT 1""",
                    (origem["id"],)).fetchone()
                if pagamento:
                    momento = pagamento["analisado_em"] or agora
                    con.execute("""UPDATE listagem_clientes SET status='excluido',
                        motivo_exclusao='Pagamento',origem_exclusao='controle_pagamento',
                        data_exclusao=?,atraso_exclusao_dias=MAX(0,
                            CAST(julianday(date('now','localtime'))-julianday(
                                (SELECT data_referencia FROM listagens WHERE id=listagem_clientes.listagem_id)
                            ) AS INTEGER))
                        WHERE id=?""", (momento, origem["id"]))

            motivo = str(motivo or "").strip()
            for registro in registros:
                descricao = (
                    "Cliente retirado da aba SPC / Advocacia; acompanhamento retornou para Cobrança. "
                    f'Listagem: {registro["nome_listagem"] or "não informada"}. '
                    f'Inclusão no SPC: {registro["spc_incluido_em"] or "não informada"}. '
                    "Cadastro, histórico e data de inclusão no SPC preservados."
                )
                if motivo:
                    descricao += f" Motivo: {motivo}"
                con.execute("""INSERT INTO eventos_cliente
                    (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)""",
                    (origem["cliente_id"], registro["id"], "Retirada do SPC",
                     descricao, agora))
            return {"cliente_id": int(origem["cliente_id"]), "quantidade": len(registros)}

    def _retiradas_spc_cancelaveis(self, con, cliente_id):
        return {r[0] for r in con.execute("""SELECT ec.id FROM eventos_cliente ec
            JOIN listagem_clientes lc ON lc.id=ec.vinculo_id AND lc.cliente_id=ec.cliente_id
            JOIN listagens l ON l.id=lc.listagem_id
            WHERE ec.cliente_id=? AND ec.tipo='Retirada do SPC'
              AND lc.etapa_cobranca='cobranca' AND l.arquivada=0
              AND NOT EXISTS (SELECT 1 FROM cancelamentos_retirada_spc c WHERE c.evento_id=ec.id)
              AND NOT EXISTS (SELECT 1 FROM eventos_cliente posterior
                  WHERE posterior.vinculo_id=ec.vinculo_id AND posterior.id>ec.id
                    AND posterior.tipo IN ('Retirada do SPC','Acompanhamento',
                        'Cancelamento de retirada do SPC','Retirada de Cartas enviadas'))
            """, (cliente_id,))}

    def cancelar_retirada_spc(self, evento_id, cliente_id):
        """Restaura somente o vínculo do evento, sem desfazer baixas ou pagamentos."""
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            if evento_id not in self._retiradas_spc_cancelaveis(con, cliente_id):
                raise ValueError("Esta retirada não pode mais ser cancelada: já foi cancelada, "
                                 "o acompanhamento mudou ou a listagem foi arquivada. Atualize a Central.")
            evento = con.execute("SELECT * FROM eventos_cliente WHERE id=?", (evento_id,)).fetchone()
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='spc' WHERE id=?",
                        (evento['vinculo_id'],))
            cursor = con.execute("""INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)""",
                (cliente_id, evento['vinculo_id'], 'Cancelamento de retirada do SPC',
                 f"Retirada do SPC registrada em {evento['ocorrido_em']} (evento {evento_id}) cancelada. "
                 "Vínculo devolvido ao SPC / Advocacia. Data de inclusão, pagamentos e situação "
                 "na listagem mensal preservados.", datetime.now().isoformat(timespec='seconds')))
            con.execute("INSERT INTO cancelamentos_retirada_spc VALUES (?,?)", (evento_id, cursor.lastrowid))
            return True

    def definir_inicio_atraso(self, vinculo_id, inicio_atraso):
        inicio=date.fromisoformat(inicio_atraso).replace(day=1).isoformat()
        if inicio>date.today().replace(day=1).isoformat():
            raise ValueError("O mês inicial do atraso não pode estar no futuro.")
        with self.conexao() as con:
            con.execute("UPDATE listagem_clientes SET atraso_inicio=? WHERE id=?",(inicio,vinculo_id))
            vinculo=con.execute("SELECT cliente_id FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            if not vinculo: raise ValueError("Cliente não encontrado na listagem.")
            con.execute("INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                (vinculo[0],vinculo_id,"atraso",f"Mês inicial do atraso ajustado para {date.fromisoformat(inicio).strftime('%m/%Y')}.",datetime.now().isoformat(timespec="seconds")))

    @staticmethod
    def _somar_meses(data_inicial, meses):
        ano=data_inicial.year+(data_inicial.month-1+meses)//12; mes=(data_inicial.month-1+meses)%12+1
        import calendar
        return data_inicial.replace(year=ano,month=mes,day=min(data_inicial.day,calendar.monthrange(ano,mes)[1]))

    def buscar_clientes_para_negociacao(self, termo=""):
        termo = f"%{termo.strip()}%"
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT id,nome,codigo_erp,cpf FROM clientes
                WHERE nome LIKE ? COLLATE NOCASE OR codigo_erp LIKE ? OR cpf LIKE ?
                ORDER BY nome LIMIT 300""", (termo, termo, termo)))

    def listagens_para_nova_negociacao(self, cliente_id):
        """Consulta todas as presenças, inclusive as arquivadas, sem alterá-las."""
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT lc.id vinculo_id, lc.status,
                lc.etapa_cobranca, l.nome_listagem, l.data_referencia, l.arquivada,
                n.id negociacao_id, n.status negociacao_status
                FROM listagem_clientes lc JOIN listagens l ON l.id=lc.listagem_id
                LEFT JOIN negociacoes n ON n.vinculo_id=lc.id
                WHERE lc.cliente_id=? ORDER BY l.data_referencia DESC, lc.id DESC""", (cliente_id,)))

    def salvar_negociacao(self, vinculo_id, valor_total=None, valor_parcela=None,
                          quantidade=None, parcelas_abertas="", pagamentos="", primeiro_vencimento=None,
                          data_negociacao=None, *, somente_nova=False, cliente_esperado=None):
        try:
            total_decimal = Decimal(str(valor_total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("O valor total da negociação é inválido.") from None
        if not total_decimal.is_finite() or total_decimal <= 0:
            raise ValueError("O valor total da negociação deve ser finito e maior que zero.")
        quantidade = int(quantidade or 0)
        if not 1 <= quantidade <= 999:
            raise ValueError("A negociação precisa ter entre 1 e 999 parcelas.")
        if not primeiro_vencimento:
            raise ValueError("Informe o primeiro vencimento para gerar o parcelamento.")
        inicio = date.fromisoformat(primeiro_vencimento)
        data_negociacao = data_negociacao or date.today().isoformat()
        date.fromisoformat(data_negociacao)
        if self.backups_em_alteracoes and self.negociacao(vinculo_id):
            self._backup_antes_alteracao_destrutiva()
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            vinculo=con.execute("SELECT cliente_id,listagem_id,etapa_cobranca FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            if not vinculo: raise ValueError("Cliente não encontrado na listagem.")
            negociacao_existente=con.execute(
                "SELECT id,status FROM negociacoes WHERE vinculo_id=?",(vinculo_id,)
            ).fetchone()
            if somente_nova:
                if vinculo["cliente_id"] != cliente_esperado:
                    raise ValueError("A listagem não pertence ao cliente selecionado. Selecione novamente.")
                if negociacao_existente:
                    raise ValueError("Já existe uma negociação nesta listagem. Abra o acordo existente na aba Negociações.")
                elegivel = con.execute("""SELECT 1 FROM listagem_clientes lc
                    JOIN listagens l ON l.id=lc.listagem_id
                    WHERE lc.id=? AND lc.status='em_aberto' AND l.arquivada=0""", (vinculo_id,)).fetchone()
                if not elegivel:
                    raise ValueError("Escolha uma listagem não arquivada em que o cliente esteja em aberto.")
            if negociacao_existente and negociacao_existente["status"] != "ativa":
                raise ValueError("Restaure a negociação arquivada antes de alterá-la.")
            if not negociacao_existente or vinculo["etapa_cobranca"] != "negociacao":
                self._validar_negociacao_unica(con, vinculo["cliente_id"], vinculo_id)
            parcelas_pagas=[]
            if negociacao_existente:
                agendada_removida = con.execute("""SELECT numero FROM negociacao_parcelas
                    WHERE negociacao_id=? AND numero>? AND agendado_para IS NOT NULL LIMIT 1""",
                    (negociacao_existente["id"], quantidade)).fetchone()
                if agendada_removida:
                    raise ValueError(f'Cancele o agendamento da parcela nº {agendada_removida["numero"]} antes de removê-la.')
                parcelas_pagas=con.execute("""SELECT numero,valor FROM negociacao_parcelas
                    WHERE negociacao_id=? AND status='paga' ORDER BY numero,id""",
                    (negociacao_existente["id"],)).fetchall()
            maior_numero_pago=max((int(item["numero"]) for item in parcelas_pagas),default=0)
            if quantidade < maior_numero_pago:
                raise ValueError(
                    f"A quantidade não pode ser menor que a parcela paga nº {maior_numero_pago}."
                )
            total_pago=sum(
                (Decimal(str(item["valor"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                 for item in parcelas_pagas),
                Decimal("0.00"),
            )
            if total_decimal < total_pago:
                raise ValueError("O valor total não pode ser menor que o valor das parcelas já pagas.")
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='negociacao' WHERE id=?",(vinculo_id,))
            con.execute("""INSERT INTO negociacoes(vinculo_id,cliente_id,listagem_id,valor_total,
                valor_parcela,quantidade_parcelas,parcelas_abertas,pagamentos,atualizado_em,primeiro_vencimento,
                data_negociacao)
                VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(vinculo_id) DO UPDATE SET
                valor_total=excluded.valor_total,valor_parcela=excluded.valor_parcela,
                quantidade_parcelas=excluded.quantidade_parcelas,parcelas_abertas=excluded.parcelas_abertas,
                pagamentos=excluded.pagamentos,atualizado_em=excluded.atualizado_em,
                primeiro_vencimento=COALESCE(excluded.primeiro_vencimento,negociacoes.primeiro_vencimento),
                data_negociacao=COALESCE(excluded.data_negociacao,negociacoes.data_negociacao)""",
                (vinculo_id,vinculo[0],vinculo[1],valor_total,valor_parcela,quantidade,
                 parcelas_abertas.strip(),pagamentos.strip(),datetime.now().isoformat(timespec="seconds"),
                 primeiro_vencimento,data_negociacao))
            negociacao_id=con.execute("SELECT id FROM negociacoes WHERE vinculo_id=?",(vinculo_id,)).fetchone()[0]
            numeros_pagos={int(item["numero"]) for item in parcelas_pagas}
            numeros_abertos=[numero for numero in range(1,quantidade+1) if numero not in numeros_pagos]
            restante=total_decimal-total_pago
            if not numeros_abertos and restante != Decimal("0.00"):
                raise ValueError(
                    "Todas as parcelas estão pagas; reabra uma parcela antes de alterar o valor total."
                )
            centavos = int(restante * 100)
            if numeros_abertos and centavos < len(numeros_abertos):
                raise ValueError("O saldo deve permitir ao menos R$ 0,01 por parcela aberta.")
            base, sobra = divmod(centavos, len(numeros_abertos)) if numeros_abertos else (0, 0)
            for indice,numero in enumerate(numeros_abertos):
                valor = Decimal(base + (1 if indice < sobra else 0)) / 100
                vencimento=self._somar_meses(inicio,numero-1).isoformat()
                existente = con.execute("SELECT id FROM negociacao_parcelas WHERE negociacao_id=? AND numero=?",
                                        (negociacao_id, numero)).fetchone()
                identidade = existente[0] if existente else self._nova_identidade_parcela(con)
                con.execute("""INSERT INTO negociacao_parcelas(id,negociacao_id,numero,valor,vencimento)
                    VALUES (?,?,?,?,?) ON CONFLICT(negociacao_id,numero) DO UPDATE SET
                    valor=excluded.valor,vencimento=excluded.vencimento
                    WHERE negociacao_parcelas.status<>'paga'""",
                    (identidade,negociacao_id,numero,float(valor),vencimento))
            removidas = con.execute("SELECT * FROM negociacao_parcelas WHERE negociacao_id=? AND numero>? AND status<>'paga'",
                                    (negociacao_id, quantidade)).fetchall()
            for parcela in removidas:
                self._remover_parcela_preservando_historico(con, parcela, "Redução da quantidade de parcelas")
            self._sincronizar_resumo_parcelas(con,negociacao_id)
            return {"parcelas_pagas_preservadas":len(parcelas_pagas)}

    @staticmethod
    def _validar_negociacao_unica(con, cliente_id, vinculo_id):
        outra = con.execute("""SELECT n.id,l.nome_listagem FROM negociacoes n
            JOIN listagem_clientes lc ON lc.id=n.vinculo_id
            JOIN listagens l ON l.id=n.listagem_id
            WHERE n.cliente_id=? AND n.vinculo_id<>? AND n.status='ativa'
              AND lc.etapa_cobranca='negociacao' ORDER BY n.id LIMIT 1""",
            (cliente_id, vinculo_id)).fetchone()
        if outra:
            raise ValueError(f'Este cliente já possui a negociação #{outra["id"]} na listagem '
                             f'{outra["nome_listagem"]}. Abra o acordo existente na aba Negociações '
                             'ou arquive-o antes de criar outro.')

    def arquivar_negociacao(self, vinculo_id, motivo):
        """Retira apenas o acordo do acompanhamento, sem excluir parcelas ou pagamentos."""
        if not str(motivo or "").strip():
            raise ValueError("Informe o motivo do arquivamento da negociação.")
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            neg = con.execute("SELECT * FROM negociacoes WHERE vinculo_id=?", (vinculo_id,)).fetchone()
            if not neg or neg["status"] != "ativa":
                raise ValueError("A negociação não está ativa. Atualize a tela.")
            self._arquivar_negociacao(con, neg, motivo.strip())
            return True

    @staticmethod
    def _arquivar_negociacao(con, neg, motivo):
        """Compartilha a transação do pagamento ou do arquivamento manual."""
        agora = datetime.now().isoformat(timespec="seconds")
        con.execute("UPDATE negociacoes SET status='arquivada',atualizado_em=? WHERE id=?", (agora, neg["id"]))
        con.execute("""UPDATE listagem_clientes SET etapa_cobranca='cobranca'
            WHERE id=? AND etapa_cobranca='negociacao'""", (neg["vinculo_id"],))
        if con.execute("SELECT 1 FROM negociacao_parcelas WHERE negociacao_id=? AND agendado_para IS NOT NULL", (neg["id"],)).fetchone():
            Banco._recalcular_agendamento_promessas(con, neg["vinculo_id"])
        con.execute("""INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
            VALUES (?,?,?,?,?)""", (neg["cliente_id"], neg["vinculo_id"], "Negociação arquivada",
            f'Acordo #{neg["id"]}: {motivo}. Parcelas e pagamentos preservados.', agora))

    def _arquivar_negociacao_quitada(self, con, negociacao_id):
        neg = con.execute("""SELECT n.* FROM negociacoes n
            WHERE n.id=? AND n.status='ativa'
              AND EXISTS (SELECT 1 FROM negociacao_parcelas p WHERE p.negociacao_id=n.id)
              AND NOT EXISTS (SELECT 1 FROM negociacao_parcelas p
                  WHERE p.negociacao_id=n.id AND (p.status IS NULL OR p.status<>'paga'))""",
            (negociacao_id,)).fetchone()
        if neg:
            self._arquivar_negociacao(con, neg, "Arquivamento automático: todas as parcelas foram marcadas como pagas")

    def restaurar_negociacao(self, vinculo_id):
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            neg = con.execute("""SELECT n.*,lc.etapa_cobranca FROM negociacoes n
                JOIN listagem_clientes lc ON lc.id=n.vinculo_id WHERE n.vinculo_id=?""", (vinculo_id,)).fetchone()
            if not neg or neg["status"] != "arquivada":
                raise ValueError("A negociação não está arquivada. Atualize a tela.")
            if neg["etapa_cobranca"] not in ("cobranca", "negociacao"):
                raise ValueError("Este vínculo está em outra etapa de acompanhamento; confira antes de restaurar.")
            self._validar_negociacao_unica(con, neg["cliente_id"], vinculo_id)
            agora = datetime.now().isoformat(timespec="seconds")
            con.execute("UPDATE negociacoes SET status='ativa',atualizado_em=? WHERE id=?", (agora, neg["id"]))
            con.execute("UPDATE listagem_clientes SET etapa_cobranca='negociacao' WHERE id=?", (vinculo_id,))
            if con.execute("SELECT 1 FROM negociacao_parcelas WHERE negociacao_id=? AND agendado_para IS NOT NULL", (neg["id"],)).fetchone():
                self._recalcular_agendamento_promessas(con, vinculo_id)
            con.execute("""INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                VALUES (?,?,?,?,?)""", (neg["cliente_id"], vinculo_id, "Negociação restaurada",
                f'Acordo #{neg["id"]} restaurado com suas parcelas e pagamentos originais.', agora))
            return True

    def negociacao(self, vinculo_id):
        with self.conexao() as con:
            row=con.execute("SELECT * FROM negociacoes WHERE vinculo_id=?",(vinculo_id,)).fetchone()
            return dict(row) if row else None

    def atualizar_data_negociacao(self, vinculo_id, data_negociacao):
        date.fromisoformat(data_negociacao)
        with self.conexao() as con:
            cur=con.execute("""UPDATE negociacoes SET data_negociacao=?,atualizado_em=?
                WHERE vinculo_id=? AND status='ativa'""",(data_negociacao,datetime.now().isoformat(timespec="seconds"),vinculo_id))
            if not cur.rowcount:raise ValueError("Registre a negociação antes de alterar sua data.")
            return True

    def parcelas_negociacao(self, vinculo_id):
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT p.* FROM negociacao_parcelas p JOIN negociacoes n ON n.id=p.negociacao_id
                WHERE n.vinculo_id=? ORDER BY p.vencimento, p.numero, p.id""",(vinculo_id,)))

    def salvar_parcela_negociacao(self, vinculo_id, numero, valor, vencimento, parcela_id=None,
                                  data_negociacao=None):
        numero=int(numero)
        if not 1 <= numero <= 999:raise ValueError("O número da parcela deve estar entre 1 e 999.")
        try:
            valor_decimal = Decimal(str(valor)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError("O valor da parcela é inválido.") from None
        if not valor_decimal.is_finite() or valor_decimal<=0:
            raise ValueError("O valor da parcela deve ser finito e maior que zero.")
        valor = float(valor_decimal)
        date.fromisoformat(vencimento)
        if data_negociacao:
            date.fromisoformat(data_negociacao)
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            negociacao=con.execute("SELECT id FROM negociacoes WHERE vinculo_id=? AND status='ativa'",(vinculo_id,)).fetchone()
            if not negociacao:raise ValueError("Registre a negociação antes de incluir parcelas.")
            if data_negociacao:
                con.execute("""UPDATE negociacoes SET data_negociacao=?,atualizado_em=?
                    WHERE id=?""",(data_negociacao,datetime.now().isoformat(timespec="seconds"),
                    negociacao[0]))
            if parcela_id:
                paga = con.execute("SELECT status FROM negociacao_parcelas WHERE id=? AND negociacao_id=?",
                                   (parcela_id, negociacao[0])).fetchone()
                if paga and paga[0] == "paga":
                    raise ValueError("Reabra a parcela antes de alterar seu valor ou vencimento.")
                duplicada=con.execute("""SELECT 1 FROM negociacao_parcelas
                    WHERE negociacao_id=? AND numero=? AND id<>?""",(negociacao[0],numero,parcela_id)).fetchone()
                if duplicada:raise ValueError("Já existe uma parcela com este número.")
                cur=con.execute("""UPDATE negociacao_parcelas SET numero=?,valor=?,vencimento=?
                    WHERE id=? AND negociacao_id=?""",(numero,valor,vencimento,parcela_id,negociacao[0]))
                if not cur.rowcount:raise ValueError("Parcela não encontrada.")
            else:
                if con.execute("SELECT 1 FROM negociacao_parcelas WHERE negociacao_id=? AND numero=?",
                               (negociacao[0], numero)).fetchone():
                    raise ValueError("Já existe uma parcela com este número.")
                con.execute("""INSERT INTO negociacao_parcelas(id,negociacao_id,numero,valor,vencimento)
                    VALUES (?,?,?,?,?)""",(self._nova_identidade_parcela(con),negociacao[0],numero,valor,vencimento))
            self._sincronizar_resumo_parcelas(con,negociacao[0])
            return True

    @staticmethod
    def _validar_parcela_ativa(con, parcela_id, vinculo_id=None):
        parcela = con.execute("""SELECT n.vinculo_id,n.status FROM negociacao_parcelas p
            JOIN negociacoes n ON n.id=p.negociacao_id WHERE p.id=?""", (parcela_id,)).fetchone()
        if not parcela or (vinculo_id is not None and parcela["vinculo_id"] != vinculo_id):
            raise ValueError("Parcela não encontrada nesta negociação. Atualize a tela.")
        if parcela["status"] != "ativa":
            raise ValueError("Restaure a negociação arquivada antes de alterar suas parcelas.")

    @staticmethod
    def _nova_identidade_parcela(con):
        return con.execute("INSERT INTO identidades_parcelas DEFAULT VALUES").lastrowid

    @staticmethod
    def assinatura_parcela(parcela):
        texto = json.dumps(dict(parcela), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(texto.encode("utf-8")).hexdigest()

    @staticmethod
    def _remover_parcela_preservando_historico(con, parcela, motivo):
        agora = datetime.now().isoformat(timespec="microseconds")
        con.execute("""INSERT INTO historico_parcelas_excluidas
            (parcela_id,negociacao_id,dados_json,excluida_em,motivo) VALUES (?,?,?,?,?)""",
            (parcela['id'], parcela['negociacao_id'], json.dumps(dict(parcela), ensure_ascii=False), agora, motivo))
        neg = con.execute("SELECT cliente_id,vinculo_id FROM negociacoes WHERE id=?", (parcela['negociacao_id'],)).fetchone()
        con.execute("""INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
            VALUES (?,?,?,?,?)""", (neg['cliente_id'], neg['vinculo_id'], 'Parcela excluída',
            f"Parcela nº {parcela['numero']} (ID {parcela['id']}), valor {parcela['valor']:.2f}, "
            f"vencimento {parcela['vencimento']}: {motivo}. Dados originais preservados no histórico.", agora))
        con.execute("DELETE FROM negociacao_parcelas WHERE id=?", (parcela['id'],))

    def excluir_parcela_negociacao(self, parcela_id, vinculo_id=None, estado_esperado=None):
        self._backup_antes_alteracao_destrutiva()
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            self._validar_parcela_ativa(con, parcela_id, vinculo_id)
            parcela=con.execute("SELECT * FROM negociacao_parcelas WHERE id=?",(parcela_id,)).fetchone()
            if not parcela:return False
            if estado_esperado is not None and self.assinatura_parcela(parcela) != estado_esperado:
                raise ValueError("A parcela mudou desde a confirmação. Atualize a Central e confira os dados antes de excluir.")
            if parcela["status"]=="paga":
                raise ValueError("Reabra a parcela antes de excluí-la; o pagamento registrado será preservado.")
            if parcela["agendado_para"]:
                raise ValueError("Cancele o agendamento da parcela antes de excluí-la.")
            self._remover_parcela_preservando_historico(con, parcela, "Exclusão manual confirmada")
            self._sincronizar_resumo_parcelas(con,parcela['negociacao_id']); return True

    @staticmethod
    def _sincronizar_resumo_parcelas(con, negociacao_id):
        parcelas=con.execute("""SELECT numero,status,valor,vencimento FROM negociacao_parcelas
            WHERE negociacao_id=? ORDER BY vencimento,numero,id""",(negociacao_id,)).fetchall()
        abertas=", ".join(f'{p["numero"]}ª' for p in parcelas if p["status"]=="aberta")
        pagas=", ".join(f'{p["numero"]}ª' for p in parcelas if p["status"]=="paga")
        quantidade=len(parcelas); total=round(sum(float(p["valor"]) for p in parcelas),2)
        valor_medio=round(total/quantidade,2) if quantidade else None
        primeiro=min((p["vencimento"] for p in parcelas),default=None)
        con.execute("""UPDATE negociacoes SET parcelas_abertas=?,pagamentos=?,quantidade_parcelas=?,
            valor_total=?,valor_parcela=?,primeiro_vencimento=?,atualizado_em=? WHERE id=?""",
            (abertas,pagas,quantidade,total,valor_medio,primeiro,
             datetime.now().isoformat(timespec="seconds"),negociacao_id))
        agendada = con.execute("""SELECT n.vinculo_id FROM negociacoes n
            JOIN negociacao_parcelas p ON p.negociacao_id=n.id
            WHERE n.id=? AND p.agendado_para IS NOT NULL LIMIT 1""", (negociacao_id,)).fetchone()
        if agendada:
            Banco._recalcular_agendamento_promessas(con, agendada["vinculo_id"])

    @staticmethod
    def _registrar_agendamento_parcela(con, parcela, acao, nova_data=None, observacao=""):
        descricao = (f'Parcela nº {parcela["numero"]} (ID {parcela["id"]}, acordo #{parcela["negociacao_id"]}): '
                     f'{acao}. Data anterior: {parcela["agendado_para"] or "sem agendamento"}.')
        if parcela["agendamento_observacao"]:
            descricao += f' Observação anterior: {parcela["agendamento_observacao"]}.'
        if nova_data:
            descricao += f' Agendado para: {nova_data}.'
        if observacao:
            descricao += f' Observação: {observacao}.'
        con.execute("""INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
            VALUES (?,?,?,?,?)""", (parcela["cliente_id"], parcela["vinculo_id"],
            "Agendamento de parcela", descricao, datetime.now().isoformat(timespec="seconds")))

    def agendar_parcela_negociacao(self, parcela_id, agendado_para, observacao="", vinculo_id=None):
        if not agendado_para:
            raise ValueError("Informe a data do agendamento.")
        agendado_para = date.fromisoformat(agendado_para).isoformat()
        return self._alterar_agendamento_parcela(parcela_id, agendado_para, observacao.strip(), vinculo_id)

    def cancelar_agendamento_parcela(self, parcela_id, vinculo_id=None):
        return self._alterar_agendamento_parcela(parcela_id, None, "", vinculo_id)

    def _alterar_agendamento_parcela(self, parcela_id, agendado_para, observacao, vinculo_id):
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            self._validar_parcela_ativa(con, parcela_id, vinculo_id)
            parcela = con.execute("""SELECT p.*,n.cliente_id,n.vinculo_id
                FROM negociacao_parcelas p JOIN negociacoes n ON n.id=p.negociacao_id
                WHERE p.id=?""", (parcela_id,)).fetchone()
            if parcela["status"] != "aberta":
                raise ValueError("Somente parcelas em aberto podem ter agendamento de pagamento.")
            if not agendado_para and not parcela["agendado_para"]:
                raise ValueError("Esta parcela não possui agendamento ativo.")
            con.execute("UPDATE negociacao_parcelas SET agendado_para=?,agendamento_observacao=? WHERE id=?",
                        (agendado_para, observacao if agendado_para else None, parcela_id))
            self._registrar_agendamento_parcela(con, parcela,
                "Pagamento agendado" if agendado_para else "Agendamento cancelado", agendado_para, observacao)
            self._recalcular_agendamento_promessas(con, parcela["vinculo_id"], novo_agendamento=bool(agendado_para))
            return True

    def marcar_parcela_paga(self, parcela_id, paga=True, data_pagamento=None, vinculo_id=None):
        if paga:
            date.fromisoformat(data_pagamento or date.today().isoformat())
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            self._validar_parcela_ativa(con, parcela_id, vinculo_id)
            negociacao=con.execute("""SELECT p.*,
                    n.vinculo_id,n.cliente_id
                FROM negociacao_parcelas p JOIN negociacoes n ON n.id=p.negociacao_id
                WHERE p.id=?""",(parcela_id,)).fetchone()
            if not negociacao:return False
            con.execute("UPDATE negociacao_parcelas SET status=?,pagamento_em=?,pagamento_detectado_em=NULL WHERE id=?",
                ("paga" if paga else "aberta",(data_pagamento or date.today().isoformat()) if paga else None,parcela_id))
            if paga and negociacao["agendado_para"]:
                self._registrar_agendamento_parcela(con, negociacao, "Agendamento encerrado pelo pagamento da parcela")
                con.execute("UPDATE negociacao_parcelas SET agendado_para=NULL,agendamento_observacao=NULL WHERE id=?", (parcela_id,))
                self._recalcular_agendamento_promessas(con, negociacao["vinculo_id"])
            self._sincronizar_resumo_parcelas(con,negociacao["negociacao_id"])
            if paga:
                self._arquivar_negociacao_quitada(con, negociacao["negociacao_id"])
            if not paga and negociacao["pagamento_em"]:
                con.execute("""INSERT INTO eventos_cliente
                    (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)""",
                    (negociacao["cliente_id"],negociacao["vinculo_id"],"Parcela",
                     f'Parcela {negociacao["numero"]} reaberta; pagamento de '
                     f'{date.fromisoformat(negociacao["pagamento_em"]).strftime("%d/%m/%Y")} removido.',
                     datetime.now().isoformat(timespec="seconds")))
            return True

    def atualizar_pagamento_parcela(self, parcela_id, data_pagamento, vinculo_id=None):
        date.fromisoformat(data_pagamento)
        return self.marcar_parcela_paga(parcela_id, True, data_pagamento, vinculo_id=vinculo_id)

    def painel_acompanhamento(self, etapa=None, vinculo_id=None, incluir_arquivadas=False):
        with self.conexao() as con:
            sql="""SELECT lc.id vinculo_id,lc.*,c.nome,c.codigo_erp,c.cpf,c.telefone,c.telefone_2,c.telefone_3,c.cidade,
                l.nome_listagem,l.data_referencia,
                COALESCE(lc.atraso_inicio,
                    (SELECT MIN(substr(l3.data_referencia,1,7)||'-01')
                     FROM listagem_clientes lc3 JOIN listagens l3 ON l3.id=lc3.listagem_id
                     WHERE l3.arquivada=0 AND lc3.cliente_id=c.id)) atraso_inicio_efetivo,
                (SELECT carta.carta_enviada_em FROM listagem_clientes carta
                    WHERE carta.cliente_id=c.id AND carta.carta_enviada_em IS NOT NULL
                      AND EXISTS(SELECT 1 FROM listagens la WHERE la.id=carta.listagem_id AND la.arquivada=0)
                    ORDER BY carta.carta_enviada_em DESC,carta.id DESC LIMIT 1) ultima_carta_enviada_em,
                (SELECT carta.encaminhar_spc_em FROM listagem_clientes carta
                    WHERE carta.cliente_id=c.id AND carta.carta_enviada_em IS NOT NULL
                      AND EXISTS(SELECT 1 FROM listagens la WHERE la.id=carta.listagem_id AND la.arquivada=0)
                    ORDER BY carta.carta_enviada_em DESC,carta.id DESC LIMIT 1) prazo_spc_ultima_carta,
                (SELECT MAX(ce.enviada_em) FROM cobrancas_enviadas ce WHERE ce.vinculo_id=lc.id) ultima_mensagem,
                (SELECT ti.registrado_em FROM telefones_invalidos ti
                 WHERE ti.vinculo_id=lc.id AND ti.resolvido_em IS NULL
                 ORDER BY ti.registrado_em DESC,ti.id DESC LIMIT 1) telefone_invalido_em,
                n.valor_total,n.valor_parcela,n.quantidade_parcelas,n.parcelas_abertas,n.pagamentos,
                n.primeiro_vencimento,n.data_negociacao,n.id negociacao_id,n.status negociacao_status,
                l.arquivada listagem_arquivada,
                (SELECT COUNT(*) FROM listagem_clientes outros
                    JOIN listagens lo ON lo.id=outros.listagem_id
                    WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto' AND outros.etapa_cobranca<>'spc') total_listagens_abertas,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                    JOIN listagens lo ON lo.id=outros.listagem_id
                    WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                      AND outros.etapa_cobranca='spc') em_spc,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                    JOIN listagens lo ON lo.id=outros.listagem_id
                    WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                      AND outros.etapa_cobranca='negociacao') em_negociacao,
                EXISTS(SELECT 1 FROM listagem_clientes outros
                    JOIN listagens lo ON lo.id=outros.listagem_id
                    WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                      AND outros.etapa_cobranca='carta_enviada') em_carta,
                (SELECT GROUP_CONCAT(substr(l2.data_referencia,9,2)||'/'||substr(l2.data_referencia,6,2)||'/'||substr(l2.data_referencia,1,4), ', ')
                    FROM listagem_clientes outros JOIN listagens l2 ON l2.id=outros.listagem_id
                    WHERE l2.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto' AND outros.etapa_cobranca<>'spc' AND outros.listagem_id<>lc.listagem_id) outras_listagens,
                (SELECT COUNT(*) FROM negociacao_parcelas np WHERE np.negociacao_id=n.id AND np.status='paga') parcelas_pagas,
                (SELECT COUNT(*) FROM negociacao_parcelas np WHERE np.negociacao_id=n.id AND np.status='aberta') parcelas_pendentes,
                (SELECT MIN(np.vencimento) FROM negociacao_parcelas np WHERE np.negociacao_id=n.id AND np.status='aberta') proximo_vencimento,
                (SELECT COUNT(*) FROM negociacao_parcelas np
                    WHERE np.negociacao_id=n.id AND np.status='aberta'
                      AND np.vencimento<=date('now','localtime')) parcelas_vencidas_abertas,
                (SELECT MIN(np.vencimento) FROM negociacao_parcelas np
                    WHERE np.negociacao_id=n.id AND np.status='aberta'
                      AND np.vencimento<=date('now','localtime')) vencimento_aberto_mais_antigo,
                (SELECT COUNT(*) FROM negociacao_parcelas np WHERE np.negociacao_id=n.id AND np.status='aberta' AND np.pagamento_detectado_em IS NOT NULL) pagamentos_negociacao_detectados,
                parcela_esperada.id parcela_esperada_id,parcela_esperada.numero parcela_esperada_numero,
                COALESCE(NULLIF(parcela_esperada.agendado_para,''),parcela_esperada.vencimento) parcela_esperada_data,
                parcela_esperada.vencimento parcela_esperada_vencimento,
                parcela_esperada.agendado_para parcela_esperada_agendamento
                FROM listagem_clientes lc JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id LEFT JOIN negociacoes n ON n.vinculo_id=lc.id
                LEFT JOIN negociacao_parcelas parcela_esperada ON parcela_esperada.id=(
                    SELECT np.id FROM negociacao_parcelas np
                    WHERE np.negociacao_id=n.id AND np.status='aberta'
                    ORDER BY COALESCE(NULLIF(np.agendado_para,''),np.vencimento),np.numero,np.id LIMIT 1)"""
            params=[]
            if etapa == 'negociacao' and incluir_arquivadas:
                sql += " WHERE (n.status='arquivada' OR lc.etapa_cobranca='negociacao')"
            elif vinculo_id is None:
                filtro_status = "" if etapa in {"carta_enviada", "negociacao", "spc"} \
                    else "lc.status='em_aberto' AND "
                sql+=f""" WHERE {filtro_status}(
                    l.arquivada=0 OR (
                        lc.etapa_cobranca='negociacao' AND EXISTS(
                            SELECT 1 FROM negociacoes na
                            JOIN negociacao_parcelas npa ON npa.negociacao_id=na.id
                            WHERE na.vinculo_id=lc.id AND na.status='ativa'
                              AND npa.status='aberta'
                        )
                    )
                )"""
            else:
                # A consulta por ID também dá acesso ao histórico arquivado pela Central.
                sql += " WHERE lc.id=?"; params.append(vinculo_id)
            if etapa and not (etapa == 'negociacao' and incluir_arquivadas):
                sql+=" AND lc.etapa_cobranca=?"; params.append(etapa)
            sql+=" ORDER BY COALESCE(lc.agendado_para,'9999-12-31'),l.data_referencia,c.nome"
            dados=self._aplicar_flags_listagens(con,self._linhas(con.execute(sql,params)))
        hoje=date.today().replace(day=1)
        for registro in dados:
            inicio=registro.get("atraso_inicio_efetivo")
            if inicio:
                inicial=date.fromisoformat(inicio).replace(day=1)
                registro["meses_atraso"]=max(0,(hoje.year-inicial.year)*12+hoje.month-inicial.month)
            else: registro["meses_atraso"]=0
        return dados

    def excluir_cobranca(self, cobranca_id):
        self._backup_antes_alteracao_destrutiva()
        with self.conexao() as con:
            registro=con.execute("""SELECT vinculo_id,cliente_id,tipo_registro,enviada_em
                FROM cobrancas_enviadas WHERE id=?""",(cobranca_id,)).fetchone()
            if not registro: return False
            vinculo_id=registro["vinculo_id"]
            if registro["tipo_registro"]=="telefone_invalido":
                momento=datetime.now().isoformat(timespec="seconds")
                atualizado=con.execute("""UPDATE telefones_invalidos SET resolvido_em=?
                    WHERE vinculo_id=? AND registrado_em=? AND resolvido_em IS NULL""",
                    (momento,vinculo_id,registro["enviada_em"]))
                if atualizado.rowcount:
                    con.execute("""INSERT INTO eventos_cliente
                        (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                        VALUES (?,?,?,?,?)""",(registro["cliente_id"],vinculo_id,
                        "Contato restabelecido","Registro Sem número removido junto com a cobrança.",momento))
            con.execute("DELETE FROM cobrancas_enviadas WHERE id=?",(cobranca_id,))
            ultima=con.execute("SELECT MAX(enviada_em) FROM cobrancas_enviadas WHERE vinculo_id=?",(vinculo_id,)).fetchone()[0]
            con.execute("UPDATE listagem_clientes SET cobranca_enviada_em=? WHERE id=?",(ultima,vinculo_id))
            try:
                enviada_em=datetime.fromisoformat(registro["enviada_em"]).strftime("%d/%m/%Y %H:%M")
            except (TypeError,ValueError):
                enviada_em=str(registro["enviada_em"] or "data não informada")
            con.execute("""INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)""",
                (registro["cliente_id"],vinculo_id,"Cobrança removida",
                 f"Registro de cobrança de {enviada_em} removido manualmente.",
                 datetime.now().isoformat(timespec="seconds")))
            return True

    def excluir_da_listagem(self, vinculo_id, motivo, observacao):
        with self.conexao() as con:
            referencia=con.execute("""SELECT l.data_referencia,lc.status FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id WHERE lc.id=?""",(vinculo_id,)).fetchone()
            if not referencia: raise ValueError("Cliente não encontrado na listagem.")
            if referencia["status"]=="excluido":
                return False
            atraso=max(0,(date.today()-date.fromisoformat(referencia["data_referencia"])).days)
            con.execute("""UPDATE listagem_clientes SET status='excluido',motivo_exclusao=?,
                origem_exclusao='manual',observacao=?,data_exclusao=?,atraso_exclusao_dias=? WHERE id=?""",
                (motivo, observacao.strip(), datetime.now().isoformat(timespec="seconds"),atraso,vinculo_id))
            return True

    def restaurar_na_listagem(self, vinculo_id):
        with self.conexao() as con:
            vinculo=con.execute("SELECT cliente_id,status FROM listagem_clientes WHERE id=?",
                                (vinculo_id,)).fetchone()
            if not vinculo:
                raise ValueError("Cliente não encontrado na listagem.")
            if vinculo["status"]!="excluido":
                return False
            con.execute("""UPDATE listagem_clientes SET status='em_aberto',motivo_exclusao=NULL,
                origem_exclusao=NULL,data_exclusao=NULL,atraso_exclusao_dias=NULL WHERE id=?""",(vinculo_id,))
            con.execute("INSERT INTO eventos_cliente(cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)",
                (vinculo["cliente_id"],vinculo_id,"Restauração","Cliente restaurado na listagem.",
                 datetime.now().isoformat(timespec="seconds")))
            return True

    @staticmethod
    def _contexto_parcela_cobranca(con, vinculo_id, parcela_id):
        parcela = con.execute("""SELECT p.id,p.negociacao_id,p.numero,p.valor,p.vencimento,p.agendado_para,
                n.quantidade_parcelas,n.data_negociacao
            FROM negociacao_parcelas p JOIN negociacoes n ON n.id=p.negociacao_id
            JOIN listagem_clientes lc ON lc.id=n.vinculo_id
            WHERE p.id=? AND n.vinculo_id=? AND p.status='aberta'
              AND n.status='ativa' AND lc.etapa_cobranca='negociacao'""",
            (parcela_id, vinculo_id)).fetchone()
        if not parcela:
            raise ValueError("Selecione uma parcela em aberto desta negociação ativa para enviar a cobrança.")
        return dict(parcela)

    def contexto_whatsapp_parcela(self, vinculo_id, parcela_id):
        """Uma parcela específica, independente da situação da listagem mensal."""
        with self.conexao() as con:
            con.execute("BEGIN")
            parcela = self._contexto_parcela_cobranca(con, vinculo_id, parcela_id)
            registro = con.execute("""SELECT lc.*,c.nome,c.codigo_erp,c.cidade,
                    c.telefone,c.telefone_2,c.telefone_3,l.nome_listagem,l.data_referencia,
                    EXISTS(SELECT 1 FROM telefones_invalidos ti
                        WHERE ti.vinculo_id=lc.id AND ti.resolvido_em IS NULL) telefone_invalido_em
                FROM listagem_clientes lc JOIN clientes c ON c.id=lc.cliente_id
                JOIN listagens l ON l.id=lc.listagem_id WHERE lc.id=?""", (vinculo_id,)).fetchone()
            return dict(registro, parcela=parcela)

    def marcar_cobranca_enviada(self, vinculo_id, *, whatsapp=None):
        momento=datetime.now().isoformat(timespec="seconds")
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            vinculo=con.execute("SELECT cliente_id,listagem_id,status FROM listagem_clientes WHERE id=?", (vinculo_id,)).fetchone()
            if not vinculo: raise ValueError("Cliente não encontrado na listagem.")
            if whatsapp:
                parcela = whatsapp.get("parcela")
                if parcela:
                    atual = self._contexto_parcela_cobranca(con, vinculo_id, parcela["id"])
                    if atual != parcela:
                        raise ValueError("A parcela mudou após a abertura do WhatsApp. Confira os dados e prepare uma nova cobrança.")
                if (not parcela and vinculo["status"] != "em_aberto") or vinculo["cliente_id"] != whatsapp["cliente_id"] or vinculo["listagem_id"] != whatsapp["listagem_id"]:
                    raise ValueError("O vínculo mudou desde a abertura do WhatsApp. Confira o cliente antes de registrar.")
                if con.execute("SELECT 1 FROM cobrancas_enviadas WHERE envio_token=?", (whatsapp["token"],)).fetchone():
                    return None
                envio=con.execute("""INSERT INTO cobrancas_enviadas
                    (vinculo_id,cliente_id,listagem_id,enviada_em,canal,mensagem,telefone,modelo_nome,listagens_contexto,envio_token)
                    VALUES (?,?,?,?,'whatsapp',?,?,?,?,?)""", (
                        vinculo_id,vinculo[0],vinculo[1],momento,whatsapp["mensagem"],whatsapp["telefone"],
                        whatsapp["modelo_nome"],json.dumps(whatsapp["listagens"], ensure_ascii=False),whatsapp["token"]))
            else:
                envio=con.execute("""INSERT INTO cobrancas_enviadas(vinculo_id,cliente_id,listagem_id,enviada_em)
                    VALUES (?,?,?,?)""", (vinculo_id,vinculo[0],vinculo[1],momento))
            # O primeiro ID permite voltar à data agendada se todos os envios posteriores forem excluídos.
            con.execute("""UPDATE listagem_clientes SET cobranca_enviada_em=:momento,
                primeiro_envio_apos_agendamento_id=CASE WHEN NULLIF(agendado_para,'') IS NOT NULL
                    THEN MIN(COALESCE(primeiro_envio_apos_agendamento_id,:envio),:envio) END
                WHERE id=:vinculo""", {"momento":momento,"envio":envio.lastrowid,"vinculo":vinculo_id})
        return momento

    def definir_telefone_invalido(self, vinculo_id, invalido=True):
        """Marca ou regulariza manualmente o telefone de um vínculo da listagem."""
        momento=datetime.now().isoformat(timespec="seconds")
        with self.conexao() as con:
            vinculo=con.execute("""SELECT cliente_id,listagem_id FROM listagem_clientes
                WHERE id=?""",(vinculo_id,)).fetchone()
            if not vinculo:
                raise ValueError("Cliente não encontrado na listagem.")
            ativo=con.execute("""SELECT id FROM telefones_invalidos
                WHERE vinculo_id=? AND resolvido_em IS NULL""",(vinculo_id,)).fetchone()
            if invalido:
                if ativo:
                    return False
                con.execute("""INSERT INTO telefones_invalidos
                    (vinculo_id,cliente_id,listagem_id,registrado_em)
                    VALUES (?,?,?,?)""",(vinculo_id,vinculo["cliente_id"],
                                         vinculo["listagem_id"],momento))
                tipo="Sem número"
                descricao="Cliente marcado manualmente como Sem número."
                con.execute("""INSERT INTO cobrancas_enviadas
                    (vinculo_id,cliente_id,listagem_id,enviada_em,tipo_registro)
                    VALUES (?,?,?,?,?)""",(vinculo_id,vinculo["cliente_id"],
                                           vinculo["listagem_id"],momento,
                                           "telefone_invalido"))
                con.execute("""UPDATE listagem_clientes SET cobranca_enviada_em=?
                    WHERE id=?""",(momento,vinculo_id))
            else:
                if not ativo:
                    return False
                con.execute("""UPDATE telefones_invalidos SET resolvido_em=?
                    WHERE id=?""",(momento,ativo["id"]))
                tipo="Contato restabelecido"
                descricao="Marcação manual Sem número removida."
                con.execute("""INSERT INTO eventos_cliente
                    (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                    VALUES (?,?,?,?,?)""",(vinculo["cliente_id"],vinculo_id,
                                           tipo,descricao,momento))
        return True

    def motivos(self):
        with self.conexao() as con:
            return [r[0] for r in con.execute("SELECT nome FROM motivos_exclusao WHERE ativo=1 ORDER BY nome")]

    def adicionar_motivo(self, nome):
        with self.conexao() as con:
            con.execute("INSERT INTO motivos_exclusao(nome) VALUES (?) ON CONFLICT(nome) DO UPDATE SET ativo=1", (nome.strip(),))

    def criar_importacao(self, data_pagamento, origem, _con=None, *, inicio_periodo=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            if not con.in_transaction:
                con.execute("BEGIN IMMEDIATE")
            existente = con.execute("""SELECT 1 FROM importacoes_pagamentos i
                LEFT JOIN periodos_importacoes_pagamentos pp ON pp.importacao_id=i.id
                WHERE i.data_pagamento=? AND i.origem_importacao=? AND pp.inicio IS ? LIMIT 1""",
                (data_pagamento, origem, inicio_periodo)).fetchone()
            if existente:
                raise ValueError("Este arquivo de pagamentos já foi importado.")
            momento = datetime.now().isoformat(timespec="microseconds" if inicio_periodo else "seconds")
            cur = con.execute("INSERT INTO importacoes_pagamentos(data_pagamento,origem_importacao,data_importacao) VALUES (?,?,?)",
                              (data_pagamento, origem, momento))
            importacao_id = cur.lastrowid
            if inicio_periodo:
                con.execute("""INSERT INTO periodos_importacoes_pagamentos(importacao_id,inicio,fim,detectado_em)
                    VALUES (?,?,?,?)""", (importacao_id, inicio_periodo, data_pagamento, momento))
            return importacao_id

    def periodo_importacao_pagamentos(self, importacao_id, _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            return con.execute("SELECT * FROM periodos_importacoes_pagamentos WHERE importacao_id=?",
                               (importacao_id,)).fetchone()

    def registrar_pagamento(self, importacao_id, codigo, data_pagamento, origem, nome="", cpf="", telefone="", cidade="", _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            cliente = con.execute("SELECT id FROM clientes WHERE codigo_erp=?", (codigo,)).fetchone()
            con.execute("""INSERT INTO pagamentos_importados(importacao_id,cliente_id,codigo_erp_bruto,data_pagamento,origem_importacao)
                VALUES (?,?,?,?,?)""", (importacao_id, cliente[0] if cliente else None, codigo, data_pagamento, origem))
            return cliente is not None

    def listar_importacoes(self):
        with self.conexao() as con:
            return self._linhas(con.execute("""SELECT i.*,pp.inicio periodo_inicio,pp.fim periodo_fim,COUNT(p.id) quantidade,
                COUNT(p.id)-COUNT(p.cliente_id) sem_correspondencia
                FROM importacoes_pagamentos i LEFT JOIN pagamentos_importados p ON p.importacao_id=i.id
                LEFT JOIN periodos_importacoes_pagamentos pp ON pp.importacao_id=i.id
                GROUP BY i.id ORDER BY i.data_pagamento DESC,i.id DESC"""))

    def excluir_importacao_pagamentos(self, importacao_id):
        """Remove um lote e limpa detecções que não tenham outra importação como origem."""
        self._backup_antes_alteracao_destrutiva()
        with self.conexao() as con:
            con.execute("BEGIN IMMEDIATE")
            importacao = con.execute("""SELECT i.id,i.data_pagamento,i.origem_importacao,
                COUNT(p.id) quantidade FROM importacoes_pagamentos i
                LEFT JOIN pagamentos_importados p ON p.importacao_id=i.id
                WHERE i.id=? GROUP BY i.id""", (importacao_id,)).fetchone()
            if not importacao:
                return None
            periodo = self.periodo_importacao_pagamentos(importacao_id, _con=con)
            if periodo:
                self._excluir_importacao_por_periodo(con, importacao_id, periodo["id"])
                return dict(importacao)
            afetados = con.execute("""SELECT DISTINCT cliente_id,data_pagamento
                FROM pagamentos_importados WHERE importacao_id=? AND cliente_id IS NOT NULL""",
                (importacao_id,)).fetchall()
            vinculos_afetados = {
                (item["cliente_id"], item["data_pagamento"]): con.execute(
                    """SELECT id,listagem_id FROM listagem_clientes
                    WHERE cliente_id=? AND pagamento_detectado_em=?""",
                    (item["cliente_id"], item["data_pagamento"]),
                ).fetchall()
                for item in afetados
            }
            con.execute("DELETE FROM importacoes_pagamentos WHERE id=?", (importacao_id,))
            for afetado in afetados:
                cliente_id, data_pagamento = afetado["cliente_id"], afetado["data_pagamento"]
                restante = con.execute("""SELECT 1 FROM pagamentos_importados p
                    LEFT JOIN periodos_importacoes_pagamentos pp ON pp.importacao_id=p.importacao_id
                    WHERE p.cliente_id=? AND p.data_pagamento=? AND pp.id IS NULL LIMIT 1""",
                    (cliente_id, data_pagamento)).fetchone()
                if restante:
                    continue
                con.execute("""DELETE FROM historico_pagamentos WHERE cliente_id=? AND detectado_em=?
                    AND classificacao='detectado'""",(cliente_id,data_pagamento))
                for vinculo in vinculos_afetados[(cliente_id, data_pagamento)]:
                    fallback = con.execute("""SELECT MAX(p.data_pagamento)
                        FROM pagamentos_importados p
                        LEFT JOIN periodos_importacoes_pagamentos pp ON pp.importacao_id=p.importacao_id
                        WHERE p.cliente_id=? AND pp.id IS NULL AND NOT EXISTS (
                            SELECT 1 FROM historico_pagamentos hp
                            WHERE hp.vinculo_id=? AND hp.detectado_em=p.data_pagamento
                              AND hp.classificacao<>'detectado')""",
                        (cliente_id, vinculo["id"])).fetchone()[0]
                    if fallback:
                        con.execute("""INSERT OR IGNORE INTO historico_pagamentos
                            (vinculo_id,cliente_id,listagem_id,detectado_em)
                            VALUES (?,?,?,?)""",
                            (vinculo["id"],cliente_id,vinculo["listagem_id"],fallback))
                    pendente = con.execute("""SELECT MAX(detectado_em)
                        FROM historico_pagamentos
                        WHERE vinculo_id=? AND classificacao='detectado'""",
                        (vinculo["id"],)).fetchone()[0]
                    con.execute("UPDATE listagem_clientes SET pagamento_detectado_em=? WHERE id=?",
                        (pendente,vinculo["id"]))
                con.execute("""UPDATE negociacao_parcelas SET pagamento_detectado_em=NULL
                    WHERE pagamento_detectado_em=? AND negociacao_id IN
                    (SELECT id FROM negociacoes WHERE cliente_id=?)""", (data_pagamento, cliente_id))
                data_formatada = date.fromisoformat(data_pagamento).strftime("%d/%m/%Y")
                aviso_listagem = f"Pagamento encontrado em {data_formatada} — conferir se quitou a parcela."
                aviso_central = f"Pagamento encontrado em {data_formatada} — conferir na Central de Pagamentos."
                prefixo_negociacao = f"Pagamento de cliente com renegociação detectado em {data_formatada} — conferir parcela"
                observacoes = con.execute("SELECT id,observacao FROM listagem_clientes WHERE cliente_id=?", (cliente_id,)).fetchall()
                for vinculo in observacoes:
                    linhas = (vinculo["observacao"] or "").splitlines()
                    nova = "\n".join(linha for linha in linhas
                                     if linha.strip() not in (aviso_listagem,aviso_central)
                                     and not linha.strip().startswith(prefixo_negociacao)).strip()
                    atual_vinculo = next((item for item in vinculos_afetados[(cliente_id, data_pagamento)]
                                          if item["id"] == vinculo["id"]), None)
                    if atual_vinculo:
                        pendente = con.execute("SELECT pagamento_detectado_em FROM listagem_clientes WHERE id=?",
                            (vinculo["id"],)).fetchone()[0]
                        if pendente and len(pendente) == 10:
                            aviso_fallback = (f"Pagamento encontrado em "
                                f"{date.fromisoformat(pendente).strftime('%d/%m/%Y')} — conferir na Central de Pagamentos.")
                            if aviso_fallback not in nova:
                                nova = f"{nova}\n{aviso_fallback}".strip()
                    if nova != (vinculo["observacao"] or "").strip():
                        con.execute("UPDATE listagem_clientes SET observacao=? WHERE id=?", (nova, vinculo["id"]))
            return dict(importacao)

    def _excluir_importacao_por_periodo(self, con, importacao_id, periodo_id):
        pendentes = con.execute("""SELECT hp.id,hp.vinculo_id,hp.detectado_em
            FROM origens_pagamentos_periodo op JOIN historico_pagamentos hp ON hp.id=op.pagamento_id
            WHERE op.periodo_id=? AND hp.classificacao='detectado'""", (periodo_id,)).fetchall()
        con.executemany("DELETE FROM historico_pagamentos WHERE id=?", ((p["id"],) for p in pendentes))
        for pagamento in pendentes:
            con.execute("""UPDATE listagem_clientes SET pagamento_detectado_em=(
                SELECT MAX(hp.detectado_em) FROM historico_pagamentos hp
                WHERE hp.vinculo_id=listagem_clientes.id AND hp.classificacao='detectado'
            ) WHERE id=? AND pagamento_detectado_em=?""", (pagamento["vinculo_id"], pagamento["detectado_em"]))
        con.execute("DELETE FROM importacoes_pagamentos WHERE id=?", (importacao_id,))
        con.execute("""DELETE FROM periodos_importacoes_pagamentos WHERE id=? AND NOT EXISTS (
            SELECT 1 FROM origens_pagamentos_periodo WHERE periodo_id=?
        )""", (periodo_id, periodo_id))

    def vinculos_abertos_da_importacao(self, importacao_id, _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            return self._linhas(con.execute("""SELECT lc.id vinculo_id,lc.cliente_id,lc.listagem_id,
                    c.codigo_erp,c.nome,c.cidade,l.nome_listagem,l.data_referencia
                FROM pagamentos_importados p
                JOIN clientes c ON c.id=p.cliente_id
                JOIN listagem_clientes lc ON lc.cliente_id=c.id AND (
                    lc.status='em_aberto' OR lc.etapa_cobranca IN ('carta_enviada','spc','negociacao'))
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE p.importacao_id=? AND (
                    l.arquivada=0 OR (
                        lc.etapa_cobranca='negociacao' AND EXISTS(
                            SELECT 1 FROM negociacoes na
                            JOIN negociacao_parcelas npa ON npa.negociacao_id=na.id
                            WHERE na.vinculo_id=lc.id AND na.status='ativa'
                              AND npa.status='aberta'
                        )
                    )
                )
                GROUP BY lc.id
                ORDER BY l.data_referencia,c.nome""",(importacao_id,)))

    def _anexar_listagens_abertas(self, con, registros):
        """Anexa o escopo operacional completo sem misturar as classificações por vínculo."""
        if not registros:
            return registros
        clientes = sorted({registro["cliente_id"] for registro in registros})
        abertas = {cliente_id: [] for cliente_id in clientes}
        for inicio in range(0, len(clientes), 900):
            lote = clientes[inicio:inicio + 900]
            marcadores = ",".join("?" for _ in lote)
            linhas = con.execute(f"""SELECT lc.cliente_id,lc.id vinculo_id,lc.listagem_id,
                    lc.etapa_cobranca,l.nome_listagem,l.data_referencia,
                    (SELECT MIN(np.vencimento) FROM negociacoes n
                     JOIN negociacao_parcelas np ON np.negociacao_id=n.id
                     WHERE n.vinculo_id=lc.id AND n.status='ativa' AND np.status='aberta') vencimento
                FROM listagem_clientes lc
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.status='em_aberto' AND lc.cliente_id IN ({marcadores})
                  AND (l.arquivada=0 OR (
                    lc.etapa_cobranca='negociacao' AND EXISTS(
                        SELECT 1 FROM negociacoes na
                        JOIN negociacao_parcelas npa ON npa.negociacao_id=na.id
                        WHERE na.vinculo_id=lc.id AND na.status='ativa'
                          AND npa.status='aberta'
                    )
                  ))
                ORDER BY l.data_referencia,l.id""", lote)
            for linha in linhas:
                abertas[linha["cliente_id"]].append(dict(linha))
        for registro in registros:
            registro["listagens_abertas"] = abertas.get(registro["cliente_id"], [])
        return registros

    def pagamentos_pendentes(self):
        with self.conexao() as con:
            registros=self._linhas(con.execute("""SELECT hp.id pagamento_id,hp.detectado_em,
                    pp.inicio periodo_inicio,pp.fim periodo_fim,ip.origem_importacao arquivo_periodo,
                    lc.id vinculo_id,lc.cliente_id,lc.listagem_id,lc.etapa_cobranca,
                    lc.status,
                    c.codigo_erp,c.nome,c.cidade,c.telefone,c.telefone_2,c.telefone_3,l.nome_listagem,l.data_referencia,
                    (SELECT COUNT(*) FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id AND outros.status='em_aberto') total_listagens_abertas,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='spc') em_spc,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='negociacao') em_negociacao,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='carta_enviada') em_carta
                FROM historico_pagamentos hp
                LEFT JOIN origens_pagamentos_periodo op ON op.pagamento_id=hp.id
                LEFT JOIN periodos_importacoes_pagamentos pp ON pp.id=op.periodo_id
                LEFT JOIN importacoes_pagamentos ip ON ip.id=pp.importacao_id
                JOIN listagem_clientes lc ON lc.id=hp.vinculo_id
                JOIN clientes c ON c.id=hp.cliente_id
                JOIN listagens l ON l.id=hp.listagem_id
                WHERE hp.classificacao='detectado' AND (
                    lc.status='em_aberto' OR lc.etapa_cobranca IN ('carta_enviada','spc','negociacao'))
                  AND (l.arquivada=0 OR (
                    lc.etapa_cobranca='negociacao' AND EXISTS(
                        SELECT 1 FROM negociacoes na
                        JOIN negociacao_parcelas npa ON npa.negociacao_id=na.id
                        WHERE na.vinculo_id=lc.id AND na.status='ativa'
                          AND npa.status='aberta'
                    )
                  ))
                  AND hp.id=(SELECT hp2.id FROM historico_pagamentos hp2
                    WHERE hp2.vinculo_id=hp.vinculo_id AND hp2.classificacao='detectado'
                    ORDER BY hp2.detectado_em DESC,hp2.id DESC LIMIT 1)
                ORDER BY c.nome COLLATE NOCASE,c.id,
                         l.data_referencia ASC,l.id ASC,
                         hp.detectado_em DESC,hp.id DESC"""))
            self._anexar_listagens_abertas(con, registros)
            return self._aplicar_flags_listagens(con,registros)

    def pagamentos_classificados(self, agora=None):
        agora = agora or datetime.now()
        limite_inicial = (agora - timedelta(days=self.PRAZO_CORRECAO_PAGAMENTO_DIAS)).isoformat(
            timespec="seconds"
        )
        with self.conexao() as con:
            registros=self._linhas(con.execute("""SELECT hp.id pagamento_id,hp.detectado_em,
                    hp.classificacao,hp.analisado_em,
                    pp.inicio periodo_inicio,pp.fim periodo_fim,ip.origem_importacao arquivo_periodo,
                    lc.id vinculo_id,lc.cliente_id,lc.listagem_id,lc.etapa_cobranca,lc.status,
                    c.codigo_erp,c.nome,c.cidade,c.telefone,c.telefone_2,c.telefone_3,l.nome_listagem,l.data_referencia,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='spc') em_spc,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='negociacao') em_negociacao,
                    EXISTS(SELECT 1 FROM listagem_clientes outros
                     JOIN listagens lo ON lo.id=outros.listagem_id
                     WHERE lo.arquivada=0 AND outros.cliente_id=c.id
                       AND outros.etapa_cobranca='carta_enviada') em_carta,
                    (SELECT MAX(hr.alterado_em) FROM historico_reclassificacoes_pagamento hr
                     WHERE hr.pagamento_id=hp.id) alterado_manualmente_em
                FROM historico_pagamentos hp
                LEFT JOIN origens_pagamentos_periodo op ON op.pagamento_id=hp.id
                LEFT JOIN periodos_importacoes_pagamentos pp ON pp.id=op.periodo_id
                LEFT JOIN importacoes_pagamentos ip ON ip.id=pp.importacao_id
                JOIN listagem_clientes lc ON lc.id=hp.vinculo_id
                JOIN clientes c ON c.id=hp.cliente_id
                JOIN listagens l ON l.id=hp.listagem_id
                WHERE hp.classificacao IN ('parcial','total')
                  AND (l.arquivada=0 OR lc.etapa_cobranca='negociacao')
                  AND COALESCE(hp.analisado_em,strftime('%Y-%m-%dT%H:%M:%S',hp.detectado_em))>=?
                ORDER BY COALESCE(
                            (SELECT MAX(hr.alterado_em)
                             FROM historico_reclassificacoes_pagamento hr
                             WHERE hr.pagamento_id=hp.id),
                            hp.analisado_em,hp.detectado_em) DESC,
                         l.data_referencia DESC,l.id DESC,c.nome""", (limite_inicial,)))
            for registro in registros:
                inicio = registro.get("analisado_em") or registro["detectado_em"]
                registro["ajuste_ate"] = (
                    datetime.fromisoformat(inicio)
                    + timedelta(days=self.PRAZO_CORRECAO_PAGAMENTO_DIAS)
                ).isoformat(timespec="seconds")
            self._anexar_listagens_abertas(con, registros)
            return self._aplicar_flags_listagens(con,registros)

    def inicio_controle_liberacoes(self):
        with self.conexao() as con:
            return con.execute('SELECT data_inicial FROM controle_liberacoes_credito WHERE id=1').fetchone()[0]

    def pagamentos_totais(self, _con=None, cliente_id=None):
        """Clientes com a última ocorrência confirmada como total em cada vínculo.

        Inclui listagens arquivadas/ocultas: arquivamento ou exclusão manual
        não comprova pagamento. O recorte inicial é fixo; pendentes não expiram.
        """
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            registros = self._linhas(con.execute("""WITH ultimos AS (
                    SELECT lc.id vinculo_id, lc.cliente_id, lc.listagem_id,
                           hp.id pagamento_id, hp.classificacao,
                           COALESCE((SELECT MAX(hr.alterado_em)
                               FROM historico_reclassificacoes_pagamento hr
                               WHERE hr.pagamento_id=hp.id AND hr.classificacao_nova='total'),
                               hp.analisado_em) confirmado_em,
                           COALESCE((SELECT MAX(hr.id) FROM historico_reclassificacoes_pagamento hr
                               WHERE hr.pagamento_id=hp.id),0) revisao
                    FROM listagem_clientes lc
                    LEFT JOIN historico_pagamentos hp ON hp.id=(
                        SELECT h.id FROM historico_pagamentos h
                        WHERE h.vinculo_id=lc.id
                        ORDER BY h.detectado_em DESC,h.id DESC LIMIT 1
                    )
                    WHERE (? IS NULL OR lc.cliente_id=?)
                ), quitados AS (
                    SELECT cliente_id FROM ultimos GROUP BY cliente_id
                    HAVING SUM(CASE WHEN classificacao='total' THEN 0 ELSE 1 END)=0
                       AND MAX(confirmado_em)>=(SELECT data_inicial FROM controle_liberacoes_credito WHERE id=1)
                )
                SELECT u.cliente_id,u.vinculo_id,u.listagem_id,u.pagamento_id,
                       c.nome,c.codigo_erp,l.nome_listagem,l.data_referencia,
                       u.confirmado_em,u.revisao
                FROM ultimos u
                JOIN quitados q ON q.cliente_id=u.cliente_id
                JOIN clientes c ON c.id=u.cliente_id
                JOIN listagens l ON l.id=u.listagem_id
                ORDER BY c.nome COLLATE NOCASE,c.id,l.data_referencia,l.id""", (cliente_id,cliente_id)))
            liberados = {(r['cliente_id'],r['estado_pagamentos']) for r in con.execute(
                'SELECT cliente_id,estado_pagamentos FROM liberacoes_credito')}
        clientes = {}
        for registro in registros:
            cliente = clientes.setdefault(registro['cliente_id'], {
                'cliente_id': registro['cliente_id'], 'nome': registro['nome'],
                'codigo_erp': registro['codigo_erp'], 'listagens': [],
                'confirmado_em': '',
            })
            cliente['listagens'].append(registro)
            cliente['confirmado_em'] = max(cliente['confirmado_em'], registro['confirmado_em'] or '')
        pendentes = []
        for cliente in clientes.values():
            estado = sorted((r['vinculo_id'],r['pagamento_id'],r['confirmado_em'],r['revisao'])
                            for r in cliente['listagens'])
            cliente['estado_pagamentos'] = hashlib.sha256(json.dumps(estado).encode('utf-8')).hexdigest()
            if (cliente['cliente_id'],cliente['estado_pagamentos']) not in liberados:
                pendentes.append(cliente)
        return sorted(pendentes, key=lambda item: item['confirmado_em'], reverse=True)

    def marcar_credito_liberado(self, cliente_id, estado_esperado):
        """Registra a liberação informada pelo operador para este conjunto de pagamentos."""
        with self.conexao() as con:
            con.execute('BEGIN IMMEDIATE')
            if con.execute('SELECT 1 FROM liberacoes_credito WHERE cliente_id=? AND estado_pagamentos=?',
                           (cliente_id,estado_esperado)).fetchone():
                return False
            candidatos = self.pagamentos_totais(_con=con, cliente_id=cliente_id)
            if not candidatos or not estado_esperado or candidatos[0]['estado_pagamentos'] != estado_esperado:
                raise ValueError('Os pagamentos do cliente mudaram. Atualize a lista e confira novamente antes de marcar a liberação.')
            cliente = candidatos[0]
            momento = datetime.now().isoformat(timespec='seconds')
            detalhes = '; '.join(
                f"{r['nome_listagem']} ({r['data_referencia']}), total confirmado em {r['confirmado_em'] or 'data não informada'}"
                for r in cliente['listagens'])
            descricao = (f"Cliente liberado no sistema, conforme confirmação manual do operador. "
                         f"Cliente: {cliente['nome']} · Código: {cliente['codigo_erp']}. Listagens: {detalhes}.")
            evento = con.execute('''INSERT INTO eventos_cliente
                (cliente_id,vinculo_id,tipo,descricao,ocorrido_em) VALUES (?,?,?,?,?)''',
                (cliente_id,cliente['listagens'][0]['vinculo_id'],'Crédito liberado',descricao,momento)).lastrowid
            con.execute('''INSERT INTO liberacoes_credito
                (cliente_id,estado_pagamentos,dados_json,liberado_em,evento_id) VALUES (?,?,?,?,?)''',
                (cliente_id,estado_esperado,json.dumps(cliente,ensure_ascii=False),momento,evento))
            return True

    def adicionar_observacao(self, vinculo_id, texto, _con=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            atual = con.execute("SELECT observacao FROM listagem_clientes WHERE id=?", (vinculo_id,)).fetchone()[0] or ""
            if texto not in atual:
                novo = f"{atual}\n{texto}".strip()
                con.execute("UPDATE listagem_clientes SET observacao=? WHERE id=?", (novo, vinculo_id))

    def registrar_pagamento_detectado(self, vinculo_id, data_pagamento, _con=None, *, periodo_id=None):
        with (nullcontext(_con) if _con is not None else self.conexao()) as con:
            vinculo=con.execute("SELECT cliente_id,listagem_id FROM listagem_clientes WHERE id=?",(vinculo_id,)).fetchone()
            if not vinculo:return False
            cur=con.execute("""INSERT OR IGNORE INTO historico_pagamentos
                (vinculo_id,cliente_id,listagem_id,detectado_em) VALUES (?,?,?,?)""",
                (vinculo_id,vinculo["cliente_id"],vinculo["listagem_id"],data_pagamento))
            if not cur.rowcount:return False
            pendente=con.execute("""SELECT 1 FROM historico_pagamentos WHERE vinculo_id=?
                AND detectado_em=? AND classificacao='detectado'""",(vinculo_id,data_pagamento)).fetchone()
            if not pendente:return False
            if periodo_id is not None:
                con.execute("INSERT INTO origens_pagamentos_periodo(pagamento_id,periodo_id) VALUES (?,?)",
                            (cur.lastrowid, periodo_id))
            con.execute("""UPDATE listagem_clientes SET pagamento_detectado_em=CASE
                WHEN pagamento_detectado_em IS NULL OR pagamento_detectado_em<? THEN ?
                ELSE pagamento_detectado_em END WHERE id=?""",
                (data_pagamento,data_pagamento,vinculo_id))
            return True

    def classificar_pagamento_central(self,pagamento_id,classificacao):
        if classificacao not in ("nao_realizado","parcial","total"):
            raise ValueError("Classificação de pagamento inválida.")
        with self.conexao() as con:
            pagamento=con.execute("""SELECT hp.id,hp.vinculo_id,hp.detectado_em,
                    lc.cliente_id,lc.status,lc.etapa_cobranca,l.data_referencia
                FROM historico_pagamentos hp
                JOIN listagem_clientes lc ON lc.id=hp.vinculo_id
                JOIN listagens l ON l.id=lc.listagem_id
                WHERE hp.id=? AND hp.classificacao='detectado'""",(pagamento_id,)).fetchone()
            if not pagamento or (pagamento["status"]!="em_aberto" and
                    pagamento["etapa_cobranca"] not in ("carta_enviada","spc","negociacao")):
                return False
            agora=datetime.now().isoformat(timespec="seconds")
            con.execute("""UPDATE historico_pagamentos SET classificacao=?,analisado_em=?
                WHERE id=?""",(classificacao,agora,pagamento_id))
            if classificacao=="total" and pagamento["etapa_cobranca"] not in ("carta_enviada","spc","negociacao"):
                atraso=max(0,(date.today()-date.fromisoformat(pagamento["data_referencia"])).days)
                con.execute("""UPDATE listagem_clientes SET pagamento_detectado_em=NULL,status='excluido',
                    motivo_exclusao='Pagamento',origem_exclusao='controle_pagamento',data_exclusao=?,atraso_exclusao_dias=?
                    WHERE id=?""",(agora,atraso,pagamento["vinculo_id"]))
                self._encerrar_promessas_por_pagamento(
                    con,pagamento["vinculo_id"],pagamento_id,agora
                )
            else:
                proximo=con.execute("""SELECT MAX(detectado_em) FROM historico_pagamentos
                    WHERE vinculo_id=? AND classificacao='detectado'""",(pagamento["vinculo_id"],)).fetchone()[0]
                con.execute("UPDATE listagem_clientes SET pagamento_detectado_em=? WHERE id=?",
                    (proximo,pagamento["vinculo_id"]))
            return True

    def reclassificar_pagamento_central(self,pagamento_id,classificacao,agora=None):
        if classificacao not in ("parcial","total"):
            raise ValueError("A correção deve ser pagamento parcial ou total.")
        agora = agora or datetime.now()
        with self.conexao() as con:
            pagamento=con.execute("""SELECT hp.id,hp.vinculo_id,hp.cliente_id,hp.detectado_em,
                    hp.classificacao,hp.analisado_em,lc.etapa_cobranca,l.data_referencia
                FROM historico_pagamentos hp
                JOIN listagem_clientes lc ON lc.id=hp.vinculo_id
                JOIN listagens l ON l.id=hp.listagem_id
                WHERE hp.id=? AND hp.classificacao IN ('parcial','total')""",
                (pagamento_id,)).fetchone()
            if not pagamento:return False
            anterior=pagamento["classificacao"]
            if anterior==classificacao:return True
            inicio_texto = pagamento["analisado_em"] or pagamento["detectado_em"]
            if agora > datetime.fromisoformat(inicio_texto) + timedelta(
                days=self.PRAZO_CORRECAO_PAGAMENTO_DIAS
            ):
                raise ValueError(
                    "O prazo de 2 dias corridos para corrigir esta classificação terminou. "
                    "O registro permanece disponível no histórico do cliente."
                )
            agora_texto=agora.isoformat(timespec="seconds")

            if anterior=="total":
                momento_total=con.execute("""SELECT MAX(alterado_em)
                    FROM historico_reclassificacoes_pagamento
                    WHERE pagamento_id=? AND classificacao_nova='total'""",
                    (pagamento["id"],)).fetchone()[0] or pagamento["analisado_em"]
                con.execute("""UPDATE listagem_clientes SET status='em_aberto',
                    motivo_exclusao=NULL,origem_exclusao=NULL,data_exclusao=NULL,atraso_exclusao_dias=NULL
                    WHERE id=? AND status='excluido' AND motivo_exclusao='Pagamento'
                      AND origem_exclusao='controle_pagamento'
                      AND COALESCE(data_exclusao,'')=COALESCE(?,'')""",
                    (pagamento["vinculo_id"],momento_total))
                self._reabrir_promessas_de_pagamento_corrigido(
                    con,pagamento["vinculo_id"],pagamento["id"],agora_texto
                )

            con.execute("""INSERT INTO historico_reclassificacoes_pagamento
                (pagamento_id,vinculo_id,cliente_id,classificacao_anterior,
                 classificacao_nova,alterado_em) VALUES (?,?,?,?,?,?)""",
                (pagamento["id"],pagamento["vinculo_id"],pagamento["cliente_id"],
                 anterior,classificacao,agora_texto))
            if classificacao=="total" and pagamento["etapa_cobranca"] not in ("carta_enviada","spc","negociacao"):
                atraso=max(0,(date.today()-date.fromisoformat(pagamento["data_referencia"])).days)
                con.execute("""UPDATE listagem_clientes SET status='excluido',
                    motivo_exclusao='Pagamento',origem_exclusao='controle_pagamento',data_exclusao=?,atraso_exclusao_dias=?
                    WHERE id=?""",(agora_texto,atraso,pagamento["vinculo_id"]))
                self._encerrar_promessas_por_pagamento(
                    con,pagamento["vinculo_id"],pagamento["id"],agora_texto
                )

            con.execute("""UPDATE historico_pagamentos SET classificacao=?
                WHERE id=?""",(classificacao,pagamento["id"]))
            proximo=con.execute("""SELECT MAX(detectado_em) FROM historico_pagamentos
                WHERE vinculo_id=? AND classificacao='detectado'""",
                (pagamento["vinculo_id"],)).fetchone()[0]
            con.execute("UPDATE listagem_clientes SET pagamento_detectado_em=? WHERE id=?",
                        (proximo,pagamento["vinculo_id"]))
            return True

    def linha_tempo(self, cliente_id):
        with self.conexao() as con:
            sql="""SELECT ce.enviada_em ocorrido_em,
                CASE tipo_registro WHEN 'telefone_invalido' THEN 'Contato' ELSE 'Cobrança' END tipo,
                CASE tipo_registro WHEN 'telefone_invalido' THEN 'Cliente marcado manualmente como Sem número' ELSE 'Cobrança registrada' END descricao,
                COALESCE(l.nome_listagem,'') listagem, 0 evento_id
                FROM cobrancas_enviadas ce
                LEFT JOIN listagens l ON l.id=ce.listagem_id
                WHERE ce.cliente_id=?
            UNION ALL SELECT cr.registrado_em,'Contato',cr.resultado||CASE WHEN cr.observacao<>'' THEN ': '||cr.observacao ELSE '' END,
                COALESCE(l.nome_listagem,''), 0
                FROM contatos_resultados cr
                LEFT JOIN listagens l ON l.id=cr.listagem_id
                WHERE cr.cliente_id=?
            UNION ALL SELECT pp.criado_em,'Promessa','Pagamento prometido para '||substr(pp.data_prometida,9,2)||'/'||substr(pp.data_prometida,6,2)||'/'||substr(pp.data_prometida,1,4),
                COALESCE(l.nome_listagem,''), 0
                FROM promessas_pagamento pp
                LEFT JOIN listagem_clientes lc ON lc.id=pp.vinculo_id
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE pp.cliente_id=?
            UNION ALL SELECT lc.carta_enviada_em||'T00:00:00','Carta','Carta enviada',
                COALESCE(l.nome_listagem,''), 0
                FROM listagem_clientes lc
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND lc.carta_enviada_em IS NOT NULL
            UNION ALL SELECT lc.spc_incluido_em||'T00:00:00','SPC','Cliente encaminhado ao SPC/Advocacia',
                COALESCE(l.nome_listagem,''), 0
                FROM listagem_clientes lc
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND lc.spc_incluido_em IS NOT NULL
            UNION ALL SELECT lc.data_exclusao,'Exclusão','Excluído: '||COALESCE(lc.motivo_exclusao,''),
                COALESCE(l.nome_listagem,''), 0
                FROM listagem_clientes lc
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.cliente_id=? AND lc.data_exclusao IS NOT NULL
            UNION ALL SELECT n.atualizado_em,'Renegociação','Renegociação criada em '||n.quantidade_parcelas||' parcela(s)',
                COALESCE(l.nome_listagem,''), 0
                FROM negociacoes n
                LEFT JOIN listagens l ON l.id=n.listagem_id
                WHERE n.cliente_id=?
            UNION ALL SELECT COALESCE(hp.analisado_em,strftime('%Y-%m-%dT%H:%M:%S',hp.detectado_em)),'Pagamento',
                CASE hp.classificacao WHEN 'total' THEN 'Pagamento total confirmado'
                    WHEN 'parcial' THEN 'Pagamento parcial confirmado'
                    WHEN 'nao_realizado' THEN 'Pagamento classificado como não realizado'
                    ELSE 'Pagamento detectado' END || COALESCE(' no período de ' ||
                        strftime('%d/%m/%Y',pp.inicio) || ' a ' || strftime('%d/%m/%Y',pp.fim),''),
                COALESCE(l.nome_listagem,''), 0
                FROM historico_pagamentos hp
                LEFT JOIN origens_pagamentos_periodo op ON op.pagamento_id=hp.id
                LEFT JOIN periodos_importacoes_pagamentos pp ON pp.id=op.periodo_id
                LEFT JOIN listagens l ON l.id=hp.listagem_id
                WHERE hp.cliente_id=?
            UNION ALL SELECT hr.alterado_em,'Correção manual',
                'Classificação alterada manualmente de '||
                CASE hr.classificacao_anterior WHEN 'total' THEN 'pagamento total'
                    WHEN 'parcial' THEN 'pagamento parcial' ELSE hr.classificacao_anterior END||
                ' para '||CASE hr.classificacao_nova WHEN 'total' THEN 'pagamento total'
                    WHEN 'parcial' THEN 'pagamento parcial' ELSE hr.classificacao_nova END,
                COALESCE(l.nome_listagem,''), 0
                FROM historico_reclassificacoes_pagamento hr
                LEFT JOIN listagem_clientes lc ON lc.id=hr.vinculo_id
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE hr.cliente_id=?
            UNION ALL SELECT ec.ocorrido_em,ec.tipo,ec.descricao,COALESCE(l.nome_listagem,''), ec.id
                FROM eventos_cliente ec
                LEFT JOIN listagem_clientes lc ON lc.id=ec.vinculo_id
                LEFT JOIN listagens l ON l.id=lc.listagem_id
                WHERE ec.cliente_id=?
                AND lower(ec.tipo) NOT IN ('contato','pagamento','exclusão') ORDER BY ocorrido_em DESC"""
            eventos = self._linhas(con.execute(sql,(cliente_id,cliente_id,cliente_id,cliente_id,cliente_id,
                cliente_id,cliente_id,cliente_id,cliente_id,cliente_id)))
            cancelaveis = self._retiradas_spc_cancelaveis(con, cliente_id)
            cancelados = {r[0] for r in con.execute("""SELECT c.evento_id
                FROM cancelamentos_retirada_spc c JOIN eventos_cliente ec ON ec.id=c.evento_id
                WHERE ec.cliente_id=?""", (cliente_id,))}
            for evento in eventos:
                evento['pode_cancelar_retirada_spc'] = evento['evento_id'] in cancelaveis
                evento['retirada_spc_cancelada'] = evento['evento_id'] in cancelados
            return eventos

    def indicadores(self):
        hoje=date.today().isoformat(); inicio=date.today().replace(day=1).isoformat()
        with self.conexao() as con:
            def n(sql,p=()):return con.execute(sql,p).fetchone()[0] or 0
            return {"cobrancas_hoje":n("SELECT COUNT(*) FROM cobrancas_enviadas WHERE substr(enviada_em,1,10)=?",(hoje,)),
                "cobrancas_mes":n("SELECT COUNT(*) FROM cobrancas_enviadas WHERE substr(enviada_em,1,10)>=?",(inicio,)),
                "contatos_mes":n("""SELECT
                    (SELECT COUNT(*) FROM contatos_resultados
                     WHERE substr(registrado_em,1,10)>=?) +
                    (SELECT COUNT(*) FROM cobrancas_enviadas
                     WHERE tipo_registro='telefone_invalido'
                       AND substr(enviada_em,1,10)>=?)""",(inicio,inicio)),
                "promessas_abertas":n("SELECT COUNT(*) FROM promessas_pagamento WHERE status='aguardando'"),
                "promessas_cumpridas":n("SELECT COUNT(*) FROM promessas_pagamento WHERE status='cumprida'"),
                "renegociado":n("""SELECT SUM(n.valor_total) FROM negociacoes n
                    JOIN listagem_clientes lc ON lc.id=n.vinculo_id
                    JOIN listagens l ON l.id=lc.listagem_id
                    WHERE n.status='ativa'
                      AND lc.etapa_cobranca='negociacao' AND (
                        l.arquivada=0 OR EXISTS(
                            SELECT 1 FROM negociacao_parcelas np
                            WHERE np.negociacao_id=n.id AND np.status='aberta'
                        )
                      )"""),
                "negociacoes":n("""SELECT COUNT(*) FROM negociacoes n
                    JOIN listagem_clientes lc ON lc.id=n.vinculo_id
                    JOIN listagens l ON l.id=lc.listagem_id
                    WHERE n.status='ativa'
                      AND lc.etapa_cobranca='negociacao' AND (
                        l.arquivada=0 OR EXISTS(
                            SELECT 1 FROM negociacao_parcelas np
                            WHERE np.negociacao_id=n.id AND np.status='aberta'
                        )
                      )""")}

    def pagamentos_apos_whatsapp(self, hoje=None):
        """Conta clientes únicos e considera apenas janelas completas de três dias corridos."""
        limite_envio = ((hoje or date.today()) - timedelta(days=3)).isoformat()
        with self.conexao() as con:
            cobrados, com_pagamento = con.execute("""SELECT COUNT(DISTINCT ce.cliente_id),
                COUNT(DISTINCT CASE WHEN EXISTS (
                    SELECT 1 FROM historico_pagamentos hp
                    LEFT JOIN origens_pagamentos_periodo op ON op.pagamento_id=hp.id
                    LEFT JOIN periodos_importacoes_pagamentos pp ON pp.id=op.periodo_id
                    WHERE hp.cliente_id=ce.cliente_id
                      AND hp.classificacao IN ('detectado','parcial','total')
                      AND COALESCE(pp.inicio,hp.detectado_em)>=date(ce.enviada_em,'+1 day')
                      AND COALESCE(pp.fim,hp.detectado_em)<date(ce.enviada_em,'+4 days')
                ) THEN ce.cliente_id END)
                FROM cobrancas_enviadas ce
                WHERE ce.canal='whatsapp' AND ce.tipo_registro='cobranca'
                  AND ce.enviada_em<?""", (limite_envio,)).fetchone()
        return cobrados, com_pagamento

    def painel_indicadores(self,quantidade_meses=12):
        hoje=date.today(); meses=[]
        for deslocamento in range(quantidade_meses-1,-1,-1):
            total=hoje.year*12+hoje.month-1-deslocamento
            ano,mes=divmod(total,12); meses.append(f"{ano:04d}-{mes+1:02d}")
        with self.conexao() as con:
            abertos=con.execute("""SELECT COUNT(DISTINCT lc.cliente_id)
                FROM listagem_clientes lc JOIN listagens l ON l.id=lc.listagem_id
                WHERE lc.status='em_aberto' AND (
                    l.arquivada=0 OR (
                        lc.etapa_cobranca='negociacao' AND EXISTS(
                            SELECT 1 FROM negociacoes n
                            JOIN negociacao_parcelas np ON np.negociacao_id=n.id
                            WHERE n.vinculo_id=lc.id AND n.status='ativa'
                              AND np.status='aberta'
                        )
                    )
                )""").fetchone()[0] or 0
            quitados=con.execute("""SELECT COUNT(DISTINCT cliente_id) FROM historico_pagamentos
                WHERE classificacao='total'""").fetchone()[0] or 0
            parciais=con.execute("""SELECT COUNT(1) FROM historico_pagamentos
                WHERE classificacao='parcial'""").fetchone()[0] or 0
            detectados=con.execute("""SELECT COUNT(1)
                FROM historico_pagamentos hp
                JOIN listagem_clientes lc ON lc.id=hp.vinculo_id
                JOIN listagens l ON l.id=hp.listagem_id
                WHERE hp.classificacao='detectado' AND (
                    lc.status='em_aberto' OR lc.etapa_cobranca IN ('carta_enviada','spc','negociacao'))
                  AND (l.arquivada=0 OR (
                    lc.etapa_cobranca='negociacao' AND EXISTS(
                        SELECT 1 FROM negociacoes n
                        JOIN negociacao_parcelas np ON np.negociacao_id=n.id
                        WHERE n.vinculo_id=lc.id AND n.status='ativa'
                          AND np.status='aberta'
                    )
                  ))
                  AND hp.id=(SELECT hp2.id FROM historico_pagamentos hp2
                    WHERE hp2.vinculo_id=hp.vinculo_id AND hp2.classificacao='detectado'
                    ORDER BY hp2.detectado_em DESC,hp2.id DESC LIMIT 1)""").fetchone()[0] or 0
            linhas=con.execute("""SELECT substr(pagamento_em,1,7) mes,SUM(valor) valor
                FROM negociacao_parcelas WHERE status='paga' AND pagamento_em IS NOT NULL
                AND substr(pagamento_em,1,7)>=? GROUP BY substr(pagamento_em,1,7)""",(meses[0],)).fetchall()
            valores={linha["mes"]:linha["valor"] or 0 for linha in linhas}
            linhas_abertos=con.execute("""SELECT l.id listagem_id,l.nome_listagem,l.data_referencia,
                    substr(l.data_referencia,1,7) mes,
                    SUM(CASE WHEN lc.status='em_aberto' THEN 1 ELSE 0 END) clientes
                FROM listagens l
                LEFT JOIN listagem_clientes lc ON lc.listagem_id=l.id
                WHERE l.arquivada=0 AND l.visivel_listagens=1
                GROUP BY l.id,l.nome_listagem,l.data_referencia
                HAVING SUM(CASE WHEN lc.status='em_aberto' THEN 1 ELSE 0 END)>0
                ORDER BY l.data_referencia,l.id""").fetchall()
        serie=[{"mes":mes,"valor":float(valores.get(mes,0))} for mes in meses]
        serie_abertos=[{"listagem_id":linha["listagem_id"],"nome_listagem":linha["nome_listagem"],
            "data_referencia":linha["data_referencia"],"mes":linha["mes"],
            "clientes":int(linha["clientes"] or 0)} for linha in linhas_abertos]
        return {"clientes_abertos":abertos,"clientes_quitados":quitados,"pagamentos_parciais":parciais,
            "pagamentos_detectados":detectados,"valor_pago_mes":serie[-1]["valor"],
            "serie_valores_pagos":serie,"clientes_abertos_por_mes":serie_abertos}

    def atualizacoes_do_dia(self, dia=None):
        """Resume as atividades operacionais registradas em uma data.

        Quando nenhuma data é informada, retorna o movimento do dia anterior.
        """
        if dia is None:
            alvo=date.today()-timedelta(days=1)
        elif isinstance(dia,datetime):
            alvo=dia.date()
        elif isinstance(dia,date):
            alvo=dia
        else:
            alvo=date.fromisoformat(str(dia)[:10])
        data_alvo=alvo.isoformat()
        sql="""
            SELECT data_criacao momento,'Listagem' tipo,
                   'Listagem criada' descricao,'' nome,nome_listagem listagem,data_referencia
              FROM listagens WHERE substr(data_criacao,1,10)=?
            UNION ALL
            SELECT ce.enviada_em,
                   CASE ce.tipo_registro WHEN 'telefone_invalido' THEN 'Contato' ELSE 'Cobrança' END,
                   CASE ce.tipo_registro WHEN 'telefone_invalido' THEN 'Cliente marcado manualmente como Sem número' ELSE 'Cobrança registrada' END,
                   c.nome,l.nome_listagem,l.data_referencia
              FROM cobrancas_enviadas ce
              JOIN clientes c ON c.id=ce.cliente_id JOIN listagens l ON l.id=ce.listagem_id
             WHERE substr(ce.enviada_em,1,10)=?
            UNION ALL
            SELECT cr.registrado_em,'Contato',cr.resultado||
                   CASE WHEN TRIM(COALESCE(cr.observacao,''))<>'' THEN ': '||cr.observacao ELSE '' END,
                   c.nome,l.nome_listagem,l.data_referencia
              FROM contatos_resultados cr
              JOIN clientes c ON c.id=cr.cliente_id JOIN listagens l ON l.id=cr.listagem_id
             WHERE substr(cr.registrado_em,1,10)=?
            UNION ALL
            SELECT pp.criado_em,'Promessa',
                   'Pagamento prometido para '||substr(pp.data_prometida,9,2)||'/'||
                   substr(pp.data_prometida,6,2)||'/'||substr(pp.data_prometida,1,4),
                   c.nome,l.nome_listagem,l.data_referencia
              FROM promessas_pagamento pp
              JOIN clientes c ON c.id=pp.cliente_id
              JOIN listagem_clientes lc ON lc.id=pp.vinculo_id
              JOIN listagens l ON l.id=lc.listagem_id
             WHERE substr(pp.criado_em,1,10)=?
            UNION ALL
            SELECT n.atualizado_em,'Negociação','Negociação criada ou atualizada',
                   c.nome,l.nome_listagem,l.data_referencia
              FROM negociacoes n
              JOIN clientes c ON c.id=n.cliente_id JOIN listagens l ON l.id=n.listagem_id
             WHERE substr(n.atualizado_em,1,10)=?
            UNION ALL
            SELECT COALESCE(hp.analisado_em,strftime('%Y-%m-%dT%H:%M:%S',hp.detectado_em)),'Pagamento',
                   CASE hp.classificacao WHEN 'total' THEN 'Pagamento total confirmado'
                       WHEN 'parcial' THEN 'Pagamento parcial confirmado'
                       WHEN 'nao_realizado' THEN 'Pagamento classificado como não realizado'
                       ELSE 'Pagamento detectado' END,
                   c.nome,l.nome_listagem,l.data_referencia
              FROM historico_pagamentos hp
              JOIN clientes c ON c.id=hp.cliente_id JOIN listagens l ON l.id=hp.listagem_id
             WHERE substr(COALESCE(hp.analisado_em,hp.detectado_em),1,10)=?
            UNION ALL
            SELECT lc.data_exclusao,'Exclusão','Excluído da listagem: '||
                   COALESCE(lc.motivo_exclusao,'motivo não informado'),
                   c.nome,l.nome_listagem,l.data_referencia
              FROM listagem_clientes lc
              JOIN clientes c ON c.id=lc.cliente_id JOIN listagens l ON l.id=lc.listagem_id
             WHERE substr(lc.data_exclusao,1,10)=?
            UNION ALL
            SELECT ip.data_importacao,'Importação','Arquivo de pagamentos importado: '||ip.origem_importacao,
                   '','',ip.data_pagamento
              FROM importacoes_pagamentos ip WHERE substr(ip.data_importacao,1,10)=?
            UNION ALL
            SELECT np.pagamento_em||'T00:00:00','Parcela paga',
                   'Parcela '||np.numero||' confirmada como paga',c.nome,l.nome_listagem,l.data_referencia
              FROM negociacao_parcelas np
              JOIN negociacoes n ON n.id=np.negociacao_id
              JOIN clientes c ON c.id=n.cliente_id JOIN listagens l ON l.id=n.listagem_id
             WHERE np.status='paga' AND substr(np.pagamento_em,1,10)=?
            UNION ALL
            SELECT ec.ocorrido_em,ec.tipo,ec.descricao,c.nome,
                   COALESCE(l.nome_listagem,''),l.data_referencia
              FROM eventos_cliente ec JOIN clientes c ON c.id=ec.cliente_id
              LEFT JOIN listagem_clientes lc ON lc.id=ec.vinculo_id
              LEFT JOIN listagens l ON l.id=lc.listagem_id
             WHERE substr(ec.ocorrido_em,1,10)=?
               AND lower(ec.tipo) NOT IN ('contato','pagamento','exclusão')
            UNION ALL
            SELECT lc.carta_enviada_em||'T00:00:00','Carta','Carta enviada',
                   c.nome,l.nome_listagem,l.data_referencia
              FROM listagem_clientes lc
              JOIN clientes c ON c.id=lc.cliente_id JOIN listagens l ON l.id=lc.listagem_id
             WHERE substr(lc.carta_enviada_em,1,10)=?
            UNION ALL
            SELECT lc.spc_incluido_em||'T00:00:00','SPC','Cliente encaminhado ao SPC / Advocacia',
                   c.nome,l.nome_listagem,l.data_referencia
              FROM listagem_clientes lc
              JOIN clientes c ON c.id=lc.cliente_id JOIN listagens l ON l.id=lc.listagem_id
             WHERE substr(lc.spc_incluido_em,1,10)=?
            ORDER BY momento DESC,tipo,nome
        """
        with self.conexao() as con:
            registros=self._linhas(con.execute(sql,(data_alvo,)*12))
        return {"data":data_alvo,"atualizacoes":registros}
