"""Leitor único para os dois relatórios Excel exportados pelo ERP."""
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
import unicodedata
from openpyxl import load_workbook


class ErroPlanilha(ValueError):
    pass


@dataclass
class ResumoImportacao:
    total_linhas: int = 0
    importados: int = 0
    ignorados_sem_codigo: int = 0
    duplicados: int = 0
    sem_correspondencia: int = 0
    correlacoes: int = 0
    cadastros_preservados: int = 0
    cadastros_completados: int = 0
    telefones_atualizados: int = 0


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _cabecalho(valor):
    texto = unicodedata.normalize("NFKD", _texto(valor).casefold())
    return " ".join("".join(
        caractere for caractere in texto if not unicodedata.combining(caractere)
    ).split())


def _indice_coluna(indices, *nomes):
    for nome in nomes:
        indice = indices.get(_cabecalho(nome))
        if indice is not None:
            return indice
    return None


def _indices_telefones(cabecalho):
    candidatos = []
    for indice, valor in enumerate(cabecalho):
        nome = _cabecalho(valor)
        if not nome:
            continue
        celular = "celular" in nome or re.search(r"(^|\s)cel\.?($|\s)", nome)
        telefone = any(chave in nome for chave in ("telefone", "fone", "whatsapp"))
        if not celular and not telefone:
            continue
        numero = re.search(r"(?:^|\s)([123])(?:$|\s)", nome)
        prioridade = 0 if celular else (int(numero.group(1)) if numero else 1)
        candidatos.append((prioridade, indice))
    return [indice for _prioridade, indice in sorted(candidatos)[:3]]


def ler_planilha(caminho):
    try:
        wb = load_workbook(caminho, read_only=True, data_only=True)
    except Exception as exc:
        raise ErroPlanilha(f"Não foi possível abrir a planilha: {exc}") from exc
    try:
        ws = wb["Plan1"] if "Plan1" in wb.sheetnames else wb.active
        linhas = ws.iter_rows(values_only=True)
        cabecalho = next(linhas, None)
        if not cabecalho:
            raise ErroPlanilha("A planilha está vazia.")
        indices = {}
        for i, valor in enumerate(cabecalho):
            nome = _cabecalho(valor)
            if nome and nome not in indices:
                indices[nome] = i
        indice_codigo = _indice_coluna(indices, "Código", "Código ERP")
        indice_nome = _indice_coluna(indices, "Nome Cliente", "Cliente", "Nome")
        obrigatorias = []
        if indice_codigo is None:
            obrigatorias.append("Código")
        if indice_nome is None:
            obrigatorias.append("Nome Cliente")
        if obrigatorias:
            raise ErroPlanilha("Coluna(s) obrigatória(s) não encontrada(s): " + ", ".join(obrigatorias))
        indices_telefone = _indices_telefones(cabecalho)
        for numero, linha in enumerate(linhas, start=2):
            codigo = _texto(linha[indice_codigo] if len(linha) > indice_codigo else None)
            nome = _texto(linha[indice_nome] if len(linha) > indice_nome else None)
            def campo(*chaves):
                i = _indice_coluna(indices, *chaves)
                return _texto(linha[i]) if i is not None and len(linha) > i else ""
            telefones = [
                _texto(linha[i]) if len(linha) > i else ""
                for i in indices_telefone
            ]
            telefones += [""] * (3 - len(telefones))
            yield {"linha": numero, "codigo": codigo, "nome": nome,
                   "cpf": campo("CPF"), "telefone": telefones[0],
                   "telefone_2": telefones[1], "telefone_3": telefones[2],
                   "telefones": telefones, "cidade": campo("Cidade")}
    finally:
        wb.close()


def _complementar_cadastro_existente(banco, con, item, resumo, origem_dados):
    cliente = con.execute(
        "SELECT id FROM clientes WHERE codigo_erp=?", (item["codigo"],)
    ).fetchone()
    if not cliente:
        return None
    resumo.cadastros_preservados += 1
    resultado = banco.preencher_dados_vazios_cliente_planilha(
        cliente["id"], item["nome"], item["cpf"], item["cidade"],
        *item["telefones"], _con=con,
    )
    momento = datetime.now().isoformat(timespec="seconds")
    vinculo = con.execute(
        """SELECT id FROM listagem_clientes WHERE cliente_id=?
           ORDER BY id DESC LIMIT 1""",
        (cliente["id"],),
    ).fetchone()
    vinculo_id = vinculo["id"] if vinculo else None
    campos = resultado["campos_preenchidos"]
    if campos:
        resumo.cadastros_completados += 1
        nomes = {"nome": "nome", "cpf": "CPF", "cidade": "cidade"}
        con.execute(
            """INSERT INTO eventos_cliente
               (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
               VALUES (?,?,?,?,?)""",
            (
                cliente["id"], vinculo_id, "Cadastro complementado",
                f'Dado(s) ausente(s) preenchido(s) por {origem_dados}: '
                + ", ".join(nomes[campo] for campo in campos) + ".",
                momento,
            ),
        )
    telefones = resultado["telefones_adicionados"]
    if telefones:
        resumo.telefones_atualizados += 1
        con.execute(
            """INSERT INTO eventos_cliente
               (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
               VALUES (?,?,?,?,?)""",
            (
                cliente["id"], vinculo_id, "Telefone adicionado",
                f"Telefone adicional preenchido automaticamente por {origem_dados}.",
                momento,
            ),
        )
        marcacoes = con.execute(
            """SELECT id,vinculo_id FROM telefones_invalidos
               WHERE cliente_id=? AND resolvido_em IS NULL""",
            (cliente["id"],),
        ).fetchall()
        con.execute(
            """UPDATE telefones_invalidos SET resolvido_em=?
               WHERE cliente_id=? AND resolvido_em IS NULL""",
            (momento, cliente["id"]),
        )
        for marcacao in marcacoes:
            con.execute(
                """INSERT INTO eventos_cliente
                   (cliente_id,vinculo_id,tipo,descricao,ocorrido_em)
                   VALUES (?,?,?,?,?)""",
                (
                    cliente["id"], marcacao["vinculo_id"],
                    "Contato restabelecido",
                    f"Telefone preenchido automaticamente por {origem_dados}.",
                    momento,
                ),
            )
    return cliente["id"]


def importar_listagem(banco, listagem_id, caminho):
    resumo = ResumoImportacao()
    itens = list(ler_planilha(caminho))
    with banco.conexao() as con:
        for item in itens:
            resumo.total_linhas += 1
            if not item["codigo"]:
                resumo.ignorados_sem_codigo += 1
                continue
            _complementar_cadastro_existente(
                banco, con, item, resumo, "nova listagem"
            )
            telefones_validos = banco.telefones_validos_planilha(*item["telefones"])
            telefones_validos += ("",) * (3 - len(telefones_validos))
            cliente_id = banco.salvar_cliente(
                item["codigo"], item["nome"], item["cpf"], telefones_validos[0], item["cidade"],
                telefone_2=telefones_validos[1], telefone_3=telefones_validos[2],
                _con=con, atualizar_existente=False
            )
            if banco.adicionar_cliente_listagem(listagem_id, cliente_id, _con=con):
                resumo.importados += 1
            else:
                resumo.duplicados += 1
    return resumo


def data_pagamento_do_arquivo(caminho):
    nome_base = Path(caminho).stem
    if not re.fullmatch(r"\d{8}", nome_base):
        raise ErroPlanilha("O arquivo de pagamentos deve ser nomeado no formato ddmmaaaa.xlsx, por exemplo: 15072026.xlsx.")
    try:
        return datetime.strptime(nome_base, "%d%m%Y").date().isoformat()
    except ValueError as exc:
        raise ErroPlanilha("A data informada no nome do arquivo de pagamentos é inválida.") from exc


def validar_periodo_pagamentos(inicio, fim):
    datas = []
    for valor, campo in ((inicio, "inicial"), (fim, "final")):
        try:
            valor = valor.strip()
            data = datetime.strptime(valor, "%d/%m/%Y").date() if "/" in valor else date.fromisoformat(valor)
        except (AttributeError, ValueError) as exc:
            raise ErroPlanilha(f"Informe uma data {campo} válida no formato dd/mm/aaaa.") from exc
        datas.append(data)
    if datas[0] > datas[1]:
        raise ErroPlanilha("A data inicial deve ser igual ou anterior à data final.")
    return datas[0].isoformat(), datas[1].isoformat()


def importar_pagamentos(banco, caminho, *, periodo=None):
    origem = Path(caminho).name
    if periodo is None:
        inicio_periodo, data_pagamento = None, data_pagamento_do_arquivo(caminho)
    else:
        inicio_periodo, data_pagamento = validar_periodo_pagamentos(*periodo)
    itens = list(ler_planilha(caminho))
    resumo = ResumoImportacao(total_linhas=len(itens))
    with banco.conexao() as con:
        importacao_id = banco.criar_importacao(data_pagamento, origem, _con=con, inicio_periodo=inicio_periodo)
        for item in itens:
            if not item["codigo"]:
                resumo.ignorados_sem_codigo += 1
                continue
            _complementar_cadastro_existente(
                banco, con, item, resumo, "planilha de pagamentos"
            )
            encontrado = banco.registrar_pagamento(
                importacao_id, item["codigo"], data_pagamento, origem,
                item["nome"], item["cpf"], item["telefone"], item["cidade"], _con=con
            )
            resumo.importados += 1
            if not encontrado:
                resumo.sem_correspondencia += 1
        from regras_cobranca import cruzar_pagamentos_abertos
        resumo.correlacoes = len(cruzar_pagamentos_abertos(
            banco, importacao_id, data_pagamento, _con=con))
    return importacao_id, resumo
