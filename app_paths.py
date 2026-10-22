"""Caminhos compartilhados entre a execução pelo código-fonte e pelo executável."""
from __future__ import annotations

import os
import sys
from pathlib import Path


RAIZ_PROJETO = Path(__file__).resolve().parent
NOME_PASTA_SISTEMA = "Sistema Auxiliar de Cobrancas"
NOME_PASTA_BACKUPS = "Backups do sistema"


def executando_compilado():
    return bool(getattr(sys, "frozen", False))


def pasta_dados():
    configurada=os.environ.get("AUXILIAR_COBRANCAS_DADOS","").strip()
    if configurada:return Path(configurada).expanduser().resolve()
    if executando_compilado():
        return Path(sys.executable).resolve().parent.parent/"dados"
    # O desaparecimento da pasta oficial não deve redirecionar para uma base antiga.
    return RAIZ_PROJETO/NOME_PASTA_SISTEMA/"dados"


def pasta_backups():
    configurada=os.environ.get("AUXILIAR_COBRANCAS_BACKUPS","").strip()
    if configurada:
        pasta=Path(configurada).expanduser().resolve()
    else:
        if executando_compilado():
            raiz_projeto=Path(sys.executable).resolve().parent.parent.parent
        else:
            raiz_projeto=RAIZ_PROJETO
        pasta=raiz_projeto/NOME_PASTA_BACKUPS/"banco_dados"/"automaticos"
    pasta.mkdir(parents=True,exist_ok=True)
    return pasta


def preparar_pastas_dados():
    raiz=pasta_dados(); raiz.mkdir(parents=True,exist_ok=True)
    for nome in ("Inadimplentes","Pagamentos"):
        (raiz/nome).mkdir(exist_ok=True)
    return raiz


def caminho_recurso(*partes):
    base=Path(getattr(sys,"_MEIPASS",RAIZ_PROJETO))
    return base.joinpath(*partes)


def caminho_banco():
    return preparar_pastas_dados()/"crediario.db"
