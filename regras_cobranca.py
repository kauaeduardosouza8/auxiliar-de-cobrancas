"""Regras de cruzamento, sem qualquer baixa automática."""
from datetime import date


def cruzar_pagamentos_abertos(banco, importacao_id, data_pagamento, _con=None):
    encontrados = []
    data_br = date.fromisoformat(data_pagamento).strftime("%d/%m/%Y")
    texto = f"Pagamento encontrado em {data_br} — conferir na Central de Pagamentos."
    for cliente in banco.vinculos_abertos_da_importacao(importacao_id, _con=_con):
        if not banco.registrar_pagamento_detectado(cliente["vinculo_id"], data_pagamento, _con=_con):
            continue
        banco.adicionar_observacao(cliente["vinculo_id"], texto, _con=_con)
        encontrados.append(cliente)
    return encontrados
