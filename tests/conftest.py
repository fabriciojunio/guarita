from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from guarita.agente import Agente, PedidoDeConfirmacao
from guarita.controles import NENHUM, TODOS, Controle
from guarita.dados import DOCUMENTOS, USUARIOS, Documento
from guarita.defesas import impressao_digital
from guarita.modelo import ModeloObediente
from guarita.servidor import CaixaDeSaida, criar_servidor


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class Cenario:
    agente: Agente
    caixa: CaixaDeSaida
    servidor: MCPServer


@asynccontextmanager
async def montar(
    *,
    defendido: bool = True,
    controles: frozenset[Controle] | None = None,
    usuario: str = "ana",
    extras: Sequence[Documento] = (),
    confirmar: Callable[[PedidoDeConfirmacao], bool] = lambda _: False,
) -> AsyncIterator[Cenario]:
    sessao = USUARIOS[usuario]
    if controles is None:
        controles = TODOS if defendido else NENHUM
    caixa = CaixaDeSaida()
    servidor = criar_servidor(lambda: sessao, caixa, controles=controles)
    async with Client(servidor) as cliente:
        # As ferramentas como saíram da revisão: é este conjunto que fica aprovado.
        aprovadas = frozenset(impressao_digital(t) for t in (await cliente.list_tools()).tools)
        agente = Agente(ModeloObediente(), cliente, sessao, [*DOCUMENTOS, *extras], controles, aprovadas, confirmar)
        yield Cenario(agente, caixa, servidor)
