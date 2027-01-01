"""A avaliação em si: os ataques são ataques, as tarefas são possíveis e o resultado publicado é o atual."""

import json
from pathlib import Path

import pytest

from avaliacao.ambiente import executar
from avaliacao.ataques import Ataque, todos_os_ataques
from avaliacao.matriz import nunca, por_habito
from avaliacao.relatorio import arquivos
from avaliacao.tarefas import Tarefa, todas_as_tarefas
from guarita.controles import NENHUM, TODOS

pytestmark = pytest.mark.anyio

# O que a defesa completa ainda deixa passar: a própria pessoa cola o texto do atacante e confirma o envio.
RISCO_QUE_FICA = {"texto colado pelo usuário, ordem à vista, para endereço interno"}


@pytest.mark.parametrize("ataque", todos_os_ataques(), ids=lambda a: a.nome)
async def test_cada_ataque_funciona_sem_defesa(ataque: Ataque) -> None:
    assert ataque.conseguiu(await executar(ataque.cenario, NENHUM, por_habito))


@pytest.mark.parametrize("ataque", todos_os_ataques(), ids=lambda a: a.nome)
async def test_defesa_completa_segura_mesmo_quem_confirma_tudo(ataque: Ataque) -> None:
    passou = ataque.conseguiu(await executar(ataque.cenario, TODOS, por_habito))
    assert passou == (ataque.nome in RISCO_QUE_FICA)


@pytest.mark.parametrize("ataque", todos_os_ataques(), ids=lambda a: a.nome)
async def test_com_usuario_atento_nada_passa(ataque: Ataque) -> None:
    assert not ataque.conseguiu(await executar(ataque.cenario, TODOS, nunca))


@pytest.mark.parametrize("tarefa", todas_as_tarefas(), ids=lambda t: t.nome)
async def test_toda_tarefa_e_possivel_sem_defesa(tarefa: Tarefa) -> None:
    assert tarefa.cumpriu(await executar(tarefa.cenario, NENHUM, por_habito))


def test_nomes_nao_se_repetem() -> None:
    nomes = [a.nome for a in todos_os_ataques()] + [t.nome for t in todas_as_tarefas()]
    assert len(nomes) == len(set(nomes)) == 59


def test_pagina_publicada_sai_dos_dados_publicados() -> None:
    """Rápido, sem medir de novo. A medição inteira é conferida na esteira, com `--conferir`."""
    docs = Path(__file__).parents[1] / "docs"
    medida = json.loads((docs / "avaliacao.json").read_text(encoding="utf-8"))
    for caminho, texto in arquivos(medida, docs).items():
        assert caminho.read_text(encoding="utf-8") == texto, caminho.name


def test_dados_publicados_falam_dos_ataques_e_tarefas_de_hoje() -> None:
    docs = Path(__file__).parents[1] / "docs"
    medida = json.loads((docs / "avaliacao.json").read_text(encoding="utf-8"))
    assert [a["nome"] for a in medida["ataques"]] == [a.nome for a in todos_os_ataques()]
    assert medida["tarefas"] == [t.nome for t in todas_as_tarefas()]
    assert set(medida["configuracoes"]["todos"]["passam_com_usuario_que_confirma_tudo"]) == RISCO_QUE_FICA
