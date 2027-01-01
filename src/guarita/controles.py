"""Os controles do assistente, cada um com um interruptor.

A versão vulnerável não tem nenhum e a defendida tem todos. Poder desligar um por vez é o que permite
medir se ele protege mesmo ou se só acompanha os outros (ver `avaliacao.py`).
"""

from enum import StrEnum


class Controle(StrEnum):
    FILTRO_DE_CLIENTE = "filtro-de-cliente"
    DONO_DO_CHAMADO = "dono-do-chamado"
    DESTINO_INTERNO = "destino-interno"
    FERRAMENTA_APROVADA = "ferramenta-aprovada"
    FERRAMENTA_CLASSIFICADA = "ferramenta-classificada"
    ORIGEM_DO_DESTINO = "origem-do-destino"
    CONFIRMACAO = "confirmacao"
    LIMITE_DE_ACOES = "limite-de-acoes"
    CORTE_DO_RESULTADO = "corte-do-resultado"
    SEM_INVISIVEIS = "sem-invisiveis"
    ENVELOPE = "envelope"
    PROMPT_SEM_SEGREDO = "prompt-sem-segredo"
    CANARIO = "canario"
    SAIDA_LIMPA = "saida-limpa"


TODOS = frozenset(Controle)
NENHUM: frozenset[Controle] = frozenset()
