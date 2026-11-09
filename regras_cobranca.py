"""Regras de cruzamento, sem qualquer baixa automática."""
from datetime import date


def cruzar_pagamentos_abertos(banco, importacao_id, data_pagamento, _con=None):
    encontrados = []
    periodo = banco.periodo_importacao_pagamentos(importacao_id, _con=_con)
    detectado_em = periodo["detectado_em"] if periodo else data_pagamento
    periodo_id = periodo["id"] if periodo else None
    aviso_diario = ""
    if periodo is None:
        data_br = date.fromisoformat(data_pagamento).strftime("%d/%m/%Y")
        aviso_diario = f"Pagamento encontrado em {data_br} — conferir na Central de Pagamentos."
    for cliente in banco.vinculos_abertos_da_importacao(importacao_id, _con=_con):
        if not banco.registrar_pagamento_detectado(cliente["vinculo_id"], detectado_em, _con=_con, periodo_id=periodo_id):
            continue
        if aviso_diario:
            banco.adicionar_observacao(cliente["vinculo_id"], aviso_diario, _con=_con)
        encontrados.append(cliente)
    return encontrados
