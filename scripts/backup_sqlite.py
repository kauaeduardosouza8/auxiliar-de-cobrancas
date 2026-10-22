"""Cria uma cópia consistente de um banco SQLite sem alterar a origem."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def criar_backup(origem: Path, destino: Path) -> None:
    uri = f"file:{origem.resolve().as_posix()}?mode=ro"
    fonte = sqlite3.connect(uri, uri=True)
    alvo = sqlite3.connect(destino)
    try:
        fonte.backup(alvo)
        integridade = alvo.execute("PRAGMA integrity_check").fetchone()[0]
        if integridade != "ok":
            raise RuntimeError(f"integrity_check: {integridade}")
        chaves_invalidas = alvo.execute("PRAGMA foreign_key_check").fetchall()
        if chaves_invalidas:
            raise RuntimeError(
                f"foreign_key_check encontrou {len(chaves_invalidas)} inconsistência(s)"
            )
    finally:
        alvo.close()
        fonte.close()


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("Uso: backup_sqlite.py ORIGEM DESTINO")
    criar_backup(Path(sys.argv[1]), Path(sys.argv[2]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
