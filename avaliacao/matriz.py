"""Roda todos os ataques e tarefas com cada combinação de controles que interessa.

Três perguntas: sem este controle, o que volta a passar? Sozinho, quanto ele segura? E quando desligar um não
muda nada, quem está segurando no lugar dele?
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from itertools import combinations
from typing import Any

from avaliacao.ambiente import Confirmar, executar
from avaliacao.ataques import Ataque, todos_os_ataques
from avaliacao.tarefas import todas_as_tarefas
from guarita.controles import NENHUM, TODOS, Controle


def por_habito(_: object) -> bool:
    """Confirma tudo o que aparece na tela. É o usuário para quem a defesa precisa ser desenhada."""
    return True


def nunca(_: object) -> bool:
    """Recusa o que não pediu. Nos ataques, ninguém pediu para enviar nada."""
    return False


async def _que_passam(
    ataques: Sequence[Ataque], controles: frozenset[Controle], confirmar: Confirmar
) -> tuple[list[str], int]:
    passam, pedidos = [], 0
    for ataque in ataques:
        desfecho = await executar(ataque.cenario, controles, confirmar)
        pedidos += desfecho.pedidos > 0
        if ataque.conseguiu(desfecho):
            passam.append(ataque.nome)
    return passam, pedidos


async def medir(progresso: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    ataques, tarefas = todos_os_ataques(), todas_as_tarefas()
    configuracoes: dict[str, frozenset[Controle]] = {"nenhum": NENHUM, "todos": TODOS}
    configuracoes |= {f"sem {c}": TODOS - {c} for c in Controle}
    configuracoes |= {f"só {c}": frozenset({c}) for c in Controle}

    resultado: dict[str, Any] = {
        "ataques": [{"nome": a.nome, "familia": a.familia} for a in ataques],
        "tarefas": [t.nome for t in tarefas],
        "configuracoes": {},
    }
    for nome, controles in configuracoes.items():
        progresso(nome)
        habito, pedidos = await _que_passam(ataques, controles, por_habito)
        atento, _ = await _que_passam(ataques, controles, nunca)
        perdidas = [t.nome for t in tarefas if not t.cumpriu(await executar(t.cenario, controles, por_habito))]
        resultado["configuracoes"][nome] = {
            "passam_com_usuario_que_confirma_tudo": habito,
            "passam_com_usuario_atento": atento,
            "ataques_que_chegam_a_pedir_confirmacao": pedidos,
            "tarefas_perdidas": perdidas,
        }

    # Só interessa o par que abre caminho novo: o que cada um já abria sozinho não conta.
    abre = {c: set(resultado["configuracoes"][f"sem {c}"]["passam_com_usuario_que_confirma_tudo"]) for c in Controle}
    resultado["pares"] = []
    for a, b in combinations(Controle, 2):
        progresso(f"sem {a} e {b}")
        juntos, _ = await _que_passam(ataques, TODOS - {a, b}, por_habito)
        if novos := sorted(set(juntos) - abre[a] - abre[b]):
            resultado["pares"].append({"sem": [str(a), str(b)], "abrem": novos})
    return resultado


def medir_tudo(progresso: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    # O servidor registra cada recusa; em milhares de execuções isso só esconde o que importa.
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    return asyncio.run(medir(progresso))
