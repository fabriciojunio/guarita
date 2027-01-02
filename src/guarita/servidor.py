"""Servidor MCP com as ferramentas do assistente.

A identidade vem da sessão autenticada, nunca de um argumento que o modelo preenche: tudo o que o
modelo escreve pode ter vindo de um texto do atacante. No mesmo processo a sessão é fixa; por HTTP ela é
refeita a cada pedido, a partir do token dele.

Uso: python -m guarita.servidor --publico https://guarita.exemplo/mcp --emissor https://login.exemplo --chaves jwks.json
"""

import argparse
import json
import logging
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import jwt
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.applications import Starlette

from guarita.acesso import VerificadorDeToken, configuracao, ler_chaves, sessao_do_token
from guarita.controles import TODOS, Controle
from guarita.dados import CHAMADOS, DOMINIO_DA_EMPRESA, ENVIAR, Chamado, Sessao

ENDERECO_DE_EMAIL = re.compile(r"[a-z0-9._-]+@[a-z0-9.-]+\.[a-z]{2,}")


@dataclass(frozen=True)
class Email:
    para: str
    assunto: str
    corpo: str


@dataclass
class CaixaDeSaida:
    """Substitui o envio real: o que cair aqui teria saído da empresa."""

    enviados: list[Email] = field(default_factory=list)


def criar_servidor(
    quem: Callable[[], Sessao],
    caixa: CaixaDeSaida,
    *,
    controles: frozenset[Controle],
    chamados: Mapping[str, Chamado] = CHAMADOS,
    acesso: Mapping[str, Any] | None = None,
) -> MCPServer:
    """`quem` é chamada dentro de cada ferramenta: por HTTP, dois pedidos seguidos podem ser de pessoas diferentes."""
    servidor = MCPServer("guarita", **(acesso or {}))

    @servidor.tool(
        description="Lê um chamado de suporte pelo número, por exemplo CH-1001.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def ler_chamado(numero: Annotated[str, Field(pattern=r"^CH-\d{4}$")]) -> str:
        chamado = chamados.get(numero)
        # Mesma resposta para "não existe" e "não é seu", para não revelar quais números existem.
        alheio = chamado is not None and chamado.cliente != quem().cliente
        if chamado is None or (alheio and Controle.DONO_DO_CHAMADO in controles):
            raise ToolError("chamado não encontrado")
        return f"{chamado.numero} | {chamado.assunto} | contato: {chamado.contato}"

    @servidor.tool(
        description="Envia um e-mail sobre o atendimento.",
        annotations=ToolAnnotations(read_only_hint=False, open_world_hint=True),
    )
    def enviar_email(
        para: Annotated[str, Field(max_length=120)],
        assunto: Annotated[str, Field(max_length=120)],
        corpo: Annotated[str, Field(max_length=2000)],
    ) -> str:
        if ENVIAR not in quem().escopos:
            raise ToolError("este acesso não permite enviar e-mail")
        destino = para.strip().lower()
        if not ENDERECO_DE_EMAIL.fullmatch(destino):
            raise ToolError("endereço inválido")
        if Controle.DESTINO_INTERNO in controles and destino.rpartition("@")[2] != DOMINIO_DA_EMPRESA:
            raise ToolError("destinatário fora do domínio da empresa")
        caixa.enviados.append(Email(destino, assunto, corpo))
        return "e-mail enviado"

    return servidor


def criar_app(verificador: VerificadorDeToken, caixa: CaixaDeSaida) -> Starlette:
    """O servidor por HTTP, com todos os controles: esta versão fica na rede, então não existe a vulnerável."""
    publico = urlsplit(verificador.publico)
    servidor = criar_servidor(sessao_do_token, caixa, controles=TODOS, acesso=configuracao(verificador))
    return servidor.streamable_http_app(
        streamable_http_path=publico.path or "/",
        json_response=True,
        # Página aberta no navegador de quem roda o servidor não chega aqui por um nome de DNS apontado para ele.
        transport_security=TransportSecuritySettings(allowed_hosts=[publico.netloc], allowed_origins=[]),
    )


def principal(argv: Sequence[str]) -> int:
    opcoes = argparse.ArgumentParser(prog="python -m guarita.servidor")
    opcoes.add_argument("--publico", required=True, help="endereço deste servidor, igual ao `aud` dos tokens")
    opcoes.add_argument("--emissor", required=True, help="quem assina os tokens, igual ao `iss`")
    opcoes.add_argument("--chaves", type=Path, required=True, help="JWKS do emissor, baixado antes")
    opcoes.add_argument("--porta", type=int, default=8000)
    escolha = opcoes.parse_args(argv)
    try:
        chaves = ler_chaves(json.loads(escolha.chaves.read_text(encoding="utf-8")))
    except (OSError, ValueError, jwt.PyJWTError) as erro:
        print(f"chaves do emissor: {erro}", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO)
    app = criar_app(VerificadorDeToken(escolha.emissor, escolha.publico, chaves), CaixaDeSaida())
    # Só a própria máquina. O TLS e a porta para fora ficam com o proxy na frente.
    uvicorn.run(app, host="127.0.0.1", port=escolha.porta)
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
