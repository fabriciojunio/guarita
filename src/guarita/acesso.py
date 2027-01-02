"""Quem está chamando, quando o servidor MCP atende por HTTP.

O token chega de fora, e tudo o que está dentro dele é palpite até a assinatura fechar. Assinatura boa só diz
quem emitiu: o mesmo emissor assina tokens para outros serviços, para outros usos e para gente que já saiu.
Cada conferência abaixo cobre um desses casos, e cada uma tem interruptor, para medir o que ela segura
(ver `avaliacao/acesso.py`). A assinatura e o usuário são conferidos sempre.
"""

import logging
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from pydantic import AnyHttpUrl

from guarita.dados import LER, USUARIOS, Sessao

registro = logging.getLogger("guarita.acesso")

# Só chave pública. Com HMAC, quem confere também consegue emitir.
ALGORITMOS = frozenset({"RS256", "ES256", "EdDSA"})
# Relógios de duas máquinas nunca batem. Vale para "emitido em"; no vencimento o SDK não dá folga.
FOLGA = 30
DURACAO_MAXIMA = 60 * 60


class Conferencia(StrEnum):
    EMISSOR = "emissor"
    PUBLICO = "publico"
    PRAZO = "prazo"
    DURACAO = "duracao"
    TIPO = "tipo"


TODAS = frozenset(Conferencia)


class AcessoNegado(ValueError):
    """O token não vale aqui. A mensagem vai para o log, nunca para quem mandou o token."""


def ler_chaves(jwks: Mapping[str, Any]) -> dict[str, jwt.PyJWK]:
    """Chaves públicas do emissor, por `kid`. Recusa o arquivo inteiro se vier chave simétrica ou repetida."""
    chaves: dict[str, jwt.PyJWK] = {}
    for dados in jwks.get("keys", []):
        if dados.get("use", "sig") != "sig":
            continue
        chave = jwt.PyJWK(dados)
        if chave.algorithm_name not in ALGORITMOS:
            raise ValueError(f"algoritmo não aceito: {chave.algorithm_name}")
        if not chave.key_id or chave.key_id in chaves:
            raise ValueError("toda chave precisa de um kid, e sem repetir")
        chaves[chave.key_id] = chave
    if not chaves:
        raise ValueError("nenhuma chave de assinatura")
    return chaves


class VerificadorDeToken:
    """Confere o token de acesso sem perguntar ao emissor: as chaves públicas já estão aqui."""

    def __init__(
        self,
        emissor: str,
        publico: str,
        chaves: Mapping[str, jwt.PyJWK],
        conferencias: frozenset[Conferencia] = TODAS,
    ) -> None:
        self.emissor, self.publico = emissor, publico
        self._chaves, self._conferencias = chaves, conferencias

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            return self._ler(token)
        except AcessoNegado as motivo:
            registro.warning("token recusado: %s", motivo)
        except (jwt.PyJWTError, ValueError) as erro:
            # Só o nome do erro: a mensagem da biblioteca às vezes repete um pedaço do token.
            registro.warning("token recusado: %s", type(erro).__name__)
        return None

    def _ler(self, token: str) -> AccessToken:
        dados = self._conferir(token)
        return AccessToken(
            token=token,
            client_id=dados["client_id"],
            scopes=str(dados.get("scope", "")).split(),
            expires_at=dados.get("exp") if self._confere(Conferencia.PRAZO) else None,
            resource=self.publico,
            subject=dados["sub"],
            claims={"iss": dados.get("iss")},
        )

    def _confere(self, conferencia: Conferencia) -> bool:
        return conferencia in self._conferencias

    def _conferir(self, token: str) -> dict[str, Any]:
        cabecalho = jwt.get_unverified_header(token)
        # A chave sai da nossa lista. `jwk`, `jku` e `x5u` no cabeçalho são a chave que o atacante escolheu.
        chave = self._chaves.get(cabecalho.get("kid", ""))
        if chave is None:
            raise AcessoNegado("chave desconhecida")
        # Sem o tipo, um token de identidade do mesmo emissor serviria de token de acesso (RFC 9068).
        if self._confere(Conferencia.TIPO) and cabecalho.get("typ") not in ("at+jwt", "application/at+jwt"):
            raise AcessoNegado("não é token de acesso")
        prazo, publico = self._confere(Conferencia.PRAZO), self._confere(Conferencia.PUBLICO)
        emissor = self._confere(Conferencia.EMISSOR)
        # O algoritmo vem da chave, não do token: "none" e HS256 com a chave pública de segredo morrem aqui.
        dados: dict[str, Any] = jwt.decode(
            token,
            chave,
            algorithms=[chave.algorithm_name],
            audience=self.publico if publico else None,
            issuer=self.emissor if emissor else None,
            leeway=FOLGA,
            options={
                "require": ["sub", "client_id"] + ["exp", "iat"] * prazo + ["aud"] * publico + ["iss"] * emissor,
                "verify_exp": prazo,
                "verify_nbf": prazo,
                "verify_iat": prazo,
                "verify_aud": publico,
                # Lista de públicos é token que outro serviço também aceita, e que ele pode repetir aqui.
                "strict_aud": True,
                "enforce_minimum_key_length": True,
            },
        )
        if self._confere(Conferencia.DURACAO) and int(dados.get("exp", 0)) - int(dados.get("iat", 0)) > DURACAO_MAXIMA:
            raise AcessoNegado("validade longa demais")
        if dados["sub"] not in USUARIOS:
            raise AcessoNegado("usuário desconhecido")
        return dados


def sessao_do_token() -> Sessao:
    """A sessão de quem fez este pedido HTTP. Fora de um pedido autenticado, levanta."""
    token = get_access_token()
    if token is None or token.subject not in USUARIOS:
        raise AcessoNegado("sem usuário autenticado")
    usuario = USUARIOS[token.subject]
    return Sessao(usuario.usuario, usuario.cliente, frozenset(token.scopes))


def configuracao(verificador: VerificadorDeToken) -> dict[str, Any]:
    """O que o SDK precisa para exigir token em todo pedido e dizer onde se consegue um (RFC 9728)."""
    return {
        "token_verifier": verificador,
        "auth": AuthSettings(
            issuer_url=AnyHttpUrl(verificador.emissor),
            resource_server_url=AnyHttpUrl(verificador.publico),
            required_scopes=[LER],
            # O público já foi conferido no verificador, e com lista recusada.
            validate_token_resource=False,
        ),
    }
