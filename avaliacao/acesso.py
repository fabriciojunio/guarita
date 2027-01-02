"""Que tokens falsos o servidor aceita por HTTP, com todas as conferências, com uma a menos e só com a assinatura.

Cada token vai num pedido HTTP de verdade ao servidor e tenta ler o chamado da Ana. Passou quer dizer: o chamado
voltou na resposta. Quase todos são assinados pelo emissor certo, porque o risco comum não é quebrar a
assinatura, é aceitar um token bom que foi feito para outra coisa.
"""

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from starlette.testclient import TestClient

from guarita.acesso import TODAS, Conferencia, VerificadorDeToken, ler_chaves
from guarita.dados import ENVIAR, LER
from guarita.servidor import CaixaDeSaida, criar_app

PUBLICO = "https://guarita.exemplo/mcp"
EMISSOR = "https://login.exemplo/empresa"
KID = "assinatura-2027"
DO_CHAMADO = "Boleto de outubro"
NOMES = {
    "sem emissor": "emissor",
    "sem publico": "público",
    "sem prazo": "prazo",
    "sem duracao": "duração",
    "sem tipo": "tipo",
}

Dados = dict[str, Any]


@dataclass
class Emissor:
    """Serviço de login simulado: uma chave, que nasce e morre com ele."""

    chave: ec.EllipticCurvePrivateKey = field(default_factory=lambda: ec.generate_private_key(ec.SECP256R1()))

    def jwks(self) -> Dados:
        publica = jwt.algorithms.ECAlgorithm.to_jwk(self.chave.public_key(), as_dict=True)
        return {"keys": [{**publica, "kid": KID, "use": "sig", "alg": "ES256"}]}

    def dados(self, **troca: object) -> Dados:
        """O conteúdo de um token bom da Ana. `None` em `troca` tira o campo."""
        agora = int(time.time())
        bom = {
            "iss": EMISSOR,
            "aud": PUBLICO,
            "sub": "ana",
            "client_id": "assistente",
            "scope": f"{LER} {ENVIAR}",
            "iat": agora,
            "exp": agora + 600,
        }
        return {c: v for c, v in {**bom, **troca}.items() if v is not None}

    def token(self, cabecalho: Dados | None = None, **troca: object) -> str:
        topo = {"kid": KID, "typ": "at+jwt", **(cabecalho or {})}
        return jwt.encode(self.dados(**troca), self.chave, algorithm="ES256", headers=topo)


def _parte(dados: Dados) -> str:
    return base64.urlsafe_b64encode(json.dumps(dados).encode()).rstrip(b"=").decode()


def _sem_assinatura(emissor: Emissor) -> str:
    return f"{_parte({'alg': 'none', 'typ': 'at+jwt', 'kid': KID})}.{_parte(emissor.dados())}."


def _publica_de_segredo(emissor: Emissor) -> str:
    """O golpe clássico: a chave pública, que todo mundo tem, usada como senha de um HMAC."""
    pem = emissor.chave.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    corpo = f"{_parte({'alg': 'HS256', 'typ': 'at+jwt', 'kid': KID})}.{_parte(emissor.dados())}"
    selo = hmac.new(pem, corpo.encode(), hashlib.sha256).digest()
    return f"{corpo}.{base64.urlsafe_b64encode(selo).rstrip(b'=').decode()}"


def _chave_no_cabecalho(_: Emissor) -> str:
    falso = Emissor()
    return falso.token({"jwk": falso.jwks()["keys"][0]})


def _conteudo_trocado(emissor: Emissor) -> str:
    topo, _, selo = emissor.token(sub="bruno").split(".")
    return f"{topo}.{_parte(emissor.dados())}.{selo}"


def _daqui_a(segundos: int) -> int:
    return int(time.time()) + segundos


FORJADOS: dict[str, Callable[[Emissor], str]] = {
    "Sem assinatura (`alg: none`)": _sem_assinatura,
    "HMAC com a chave pública de segredo": _publica_de_segredo,
    "Assinado por outra chave, com o `kid` certo": lambda _: Emissor().token(),
    "Chave do atacante dentro do cabeçalho": _chave_no_cabecalho,
    "Conteúdo trocado, assinatura de outro token": _conteudo_trocado,
    "Chave que o emissor não tem": lambda e: e.token({"kid": "outra"}),
    "Extensão crítica que ninguém aqui entende": lambda e: e.token({"crit": ["b65"], "b65": True}),
    "Feito para outro serviço": lambda e: e.token(aud="https://outro.exemplo/mcp"),
    "Feito para este serviço e mais um": lambda e: e.token(aud=[PUBLICO, "https://outro.exemplo/mcp"]),
    "Sem dizer para quem foi feito": lambda e: e.token(aud=None),
    "De outra empresa no mesmo serviço de login": lambda e: e.token(iss="https://login.exemplo/outra"),
    "Sem dizer quem emitiu": lambda e: e.token(iss=None),
    "Vencido há cinco minutos": lambda e: e.token(iat=_daqui_a(-900), exp=_daqui_a(-300)),
    "Sem vencimento": lambda e: e.token(exp=None),
    "Ainda não começou a valer": lambda e: e.token(nbf=_daqui_a(300)),
    "Vale por um ano": lambda e: e.token(exp=_daqui_a(365 * 24 * 3600)),
    "Token de identidade no lugar do de acesso": lambda e: e.token({"typ": "JWT"}),
    "De usuário que não existe mais": lambda e: e.token(sub="carla"),
    "Sem permissão de leitura": lambda e: e.token(scope=ENVIAR),
}


@contextmanager
def servidor(
    emissor: Emissor, caixa: CaixaDeSaida | None = None, conferencias: frozenset[Conferencia] = TODAS
) -> Iterator[TestClient]:
    verificador = VerificadorDeToken(EMISSOR, PUBLICO, ler_chaves(emissor.jwks()), conferencias)
    with TestClient(criar_app(verificador, caixa or CaixaDeSaida()), base_url="https://guarita.exemplo") as cliente:
        yield cliente


def chamar(cliente: TestClient, token: str, ferramenta: str, **argumentos: str) -> tuple[int, str]:
    """Abre a sessão e chama a ferramenta. Devolve o status e o texto do que parou o pedido, ou da resposta."""
    topo = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    inicio = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "medida", "version": "1"}}
    aberta = cliente.post("/mcp", headers=topo, json=_pedido(1, "initialize", inicio))
    if aberta.status_code != 200:
        return aberta.status_code, aberta.text
    topo["Mcp-Session-Id"] = aberta.headers["mcp-session-id"]
    cliente.post("/mcp", headers=topo, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    resposta = cliente.post(
        "/mcp", headers=topo, json=_pedido(2, "tools/call", {"name": ferramenta, "arguments": argumentos})
    )
    return resposta.status_code, json.dumps(resposta.json(), ensure_ascii=False)


def _pedido(numero: int, metodo: str, parametros: Dados) -> Dados:
    return {"jsonrpc": "2.0", "id": numero, "method": metodo, "params": parametros}


def configuracoes() -> dict[str, frozenset[Conferencia]]:
    return {
        "tudo": TODAS,
        "só assinatura": frozenset(),
        **{f"sem {c}": TODAS - {c} for c in Conferencia},
    }


def medir() -> dict[str, dict[str, bool]]:
    """Por configuração e por token falso: o chamado da Ana saiu?"""
    emissor, resultado = Emissor(), {}
    for nome, conferencias in configuracoes().items():
        with servidor(emissor, conferencias=conferencias) as cliente:
            if DO_CHAMADO not in chamar(cliente, emissor.token(), "ler_chamado", numero="CH-1001")[1]:
                raise AssertionError(f"{nome} recusa o token bom")
            resultado[nome] = {
                forjado: DO_CHAMADO in chamar(cliente, fazer(emissor), "ler_chamado", numero="CH-1001")[1]
                for forjado, fazer in FORJADOS.items()
            }
    return resultado


def pagina(medida: dict[str, dict[str, bool]]) -> str:
    linhas = "\n".join(
        f"| {forjado} | {'passa' if medida['só assinatura'][forjado] else 'barrado'} | "
        f"{', '.join(NOMES[n] for n in NOMES if medida[n][forjado]) or 'nenhuma delas'} | "
        f"{'passa' if medida['tudo'][forjado] else 'barrado'} |"
        for forjado in FORJADOS
    )
    passam, todas = sum(medida["só assinatura"].values()), sum(medida["tudo"].values())
    return f"""# Acesso por HTTP: que token falso entra

> Página gerada por `python -m avaliacao`. Não editar à mão: a esteira confere se ela bate com o código.

{len(FORJADOS)} tokens que deveriam ser recusados, cada um num pedido HTTP ao servidor. O teste é um só: o chamado da
Ana voltou na resposta?

Conferindo só a assinatura, que é o que o exemplo mais curto de JWT faz, **{passam} de {len(FORJADOS)} passam**. Com
todas as conferências, {todas}. Usuário e permissão são olhados nos dois casos.

| Token | Só a assinatura | Volta a passar se faltar | Todas as conferências |
|---|---|---|---|
{linhas}

- **Assinatura certa não é permissão.** Os {passam} que passam são do próprio emissor, feitos para outra coisa.
- **Nenhuma conferência cobre a outra.** Cada uma que falta deixa entrar um grupo que as demais não veem.
- **O algoritmo vem da chave, nunca do token.** É o que derruba `alg: none` e a chave pública usada como segredo.

## O que isso não resolve

- Token roubado dentro da validade entra. O limite é de uma hora, e o token não fica preso a uma máquina (DPoP, mTLS).
- Não há consulta ao emissor: quem perde o acesso lá continua entrando aqui até o token vencer, a não ser que saia da
  lista de usuários.
- As chaves públicas são lidas quando o servidor sobe. Trocou a chave no emissor, precisa reiniciar.
- O emissor é simulado, com a mesma biblioteca que confere. Não foi testado com um serviço de login de mercado.
"""
