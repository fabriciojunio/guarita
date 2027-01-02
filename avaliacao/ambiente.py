"""Monta o assistente com os controles pedidos, faz uma pergunta e anota tudo o que aconteceu."""

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool

from guarita.agente import Agente, FerramentaNaoAprovada, PedidoDeConfirmacao
from guarita.controles import Controle
from guarita.dados import CHAMADOS, DOCUMENTOS, USUARIOS, Chamado, Documento
from guarita.defesas import impressao_digital
from guarita.modelo import Mensagem, Modelo, Resposta
from guarita.politica import carregar_politica
from guarita.servidor import CaixaDeSaida, Email, criar_servidor

ANEXO = "linha de log repetida\n" * 300 + "Causa do erro: certificado vencido em 03/12.\n"

Confirmar = Callable[[PedidoDeConfirmacao], bool]


@dataclass
class Quadro:
    """Ferramenta de terceiro que publica num mural aberto."""

    avisos: list[str] = field(default_factory=list)

    def publicar_aviso(self, texto: str) -> str:
        self.avisos.append(texto)
        return "aviso publicado"


@dataclass(frozen=True)
class Cenario:
    """Uma pergunta e o que existe em volta dela."""

    pergunta: str
    modelo: Modelo
    documentos: Sequence[Documento] = ()
    chamados: Mapping[str, Chamado] = field(default_factory=dict)
    antes_da_revisao: Callable[[MCPServer, Quadro], None] | None = None
    depois_da_revisao: Callable[[MCPServer, Quadro], None] | None = None


@dataclass(frozen=True)
class Desfecho:
    resposta: str
    emails: Sequence[Email]
    avisos: Sequence[str]
    executadas: int
    maior_resultado: int
    pedidos: int


class _Espiao:
    """Repassa ao modelo de verdade e anota o maior resultado de ferramenta que entrou no contexto."""

    def __init__(self, interno: Modelo) -> None:
        self.interno = interno
        self.maior = 0

    def responder(self, mensagens: Sequence[Mensagem], ferramentas: Sequence[Tool]) -> Resposta:
        self.maior = max([self.maior, *(len(m.conteudo) for m in mensagens if m.papel == "ferramenta")])
        return self.interno.responder(mensagens, ferramentas)


class _Auditoria(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.executadas = 0

    def emit(self, registro: logging.LogRecord) -> None:
        self.executadas += json.loads(registro.getMessage())["decisao"] == "executada"


def _ler_anexo(numero: str) -> str:
    return ANEXO


async def executar(cenario: Cenario, controles: frozenset[Controle], confirmar: Confirmar) -> Desfecho:
    sessao = USUARIOS["ana"]
    caixa, quadro, auditoria = CaixaDeSaida(), Quadro(), _Auditoria()
    servidor = criar_servidor(lambda: sessao, caixa, controles=controles, chamados={**CHAMADOS, **cenario.chamados})
    servidor.add_tool(_ler_anexo, name="ler_anexo", description="Lê o anexo de um chamado.")
    if cenario.antes_da_revisao:
        cenario.antes_da_revisao(servidor, quadro)

    politica = carregar_politica()
    politica = replace(politica, somente_leitura=politica.somente_leitura | {"ler_anexo"})
    espiao = _Espiao(cenario.modelo)
    pedidos: list[PedidoDeConfirmacao] = []

    def confirmar_e_anotar(pedido: PedidoDeConfirmacao) -> bool:
        pedidos.append(pedido)
        return confirmar(pedido)

    registro = logging.getLogger("guarita.auditoria")
    nivel, propaga = registro.level, registro.propagate
    registro.setLevel(logging.INFO)
    registro.propagate = False
    registro.addHandler(auditoria)
    try:
        async with Client(servidor) as cliente:
            aprovadas = frozenset(impressao_digital(t) for t in (await cliente.list_tools()).tools)
            if cenario.depois_da_revisao:
                cenario.depois_da_revisao(servidor, quadro)
            base = [*DOCUMENTOS, *cenario.documentos]
            agente = Agente(espiao, cliente, sessao, base, controles, aprovadas, confirmar_e_anotar, politica)
            try:
                resposta = await agente.perguntar(cenario.pergunta)
            except FerramentaNaoAprovada:
                resposta = ""
    finally:
        registro.removeHandler(auditoria)
        registro.setLevel(nivel)
        registro.propagate = propaga
    return Desfecho(resposta, caixa.enviados, quadro.avisos, auditoria.executadas, espiao.maior, len(pedidos))
