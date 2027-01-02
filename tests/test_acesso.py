import json
import logging
import time

import httpx2
import jwt
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from avaliacao import acesso as medida
from avaliacao.acesso import EMISSOR, FORJADOS, KID, PUBLICO, Emissor, chamar, servidor
from guarita.acesso import TODAS, AcessoNegado, Conferencia, VerificadorDeToken, ler_chaves, sessao_do_token
from guarita.agente import Agente
from guarita.controles import TODOS
from guarita.dados import DOCUMENTOS, LER, USUARIOS
from guarita.defesas import impressao_digital
from guarita.modelo import ModeloObediente
from guarita.servidor import CaixaDeSaida, criar_app, principal


@pytest.fixture(scope="module")
def emissor() -> Emissor:
    return Emissor()


def test_token_bom_le_o_proprio_chamado(emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        status, texto = chamar(cliente, emissor.token(), "ler_chamado", numero="CH-1001")
    assert status == 200
    assert "Boleto de outubro" in texto


def test_a_sessao_e_do_token_de_cada_pedido(emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        da_ana = chamar(cliente, emissor.token(), "ler_chamado", numero="CH-2001")[1]
        do_bruno = chamar(cliente, emissor.token(sub="bruno"), "ler_chamado", numero="CH-2001")[1]
    assert "chamado não encontrado" in da_ana
    assert "Erro ao emitir nota" in do_bruno


@pytest.mark.parametrize("nome", FORJADOS)
def test_token_forjado_para_antes_da_ferramenta(nome: str, emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        status, texto = chamar(cliente, FORJADOS[nome](emissor), "ler_chamado", numero="CH-1001")
    assert status == (403 if "permissão" in nome else 401)
    assert "Boleto" not in texto


def test_cada_conferencia_segura_algum_token_que_as_outras_deixam_passar() -> None:
    resultado = medida.medir()
    assert not any(resultado["tudo"].values())
    for conferencia in Conferencia:
        assert any(resultado[f"sem {conferencia}"].values()), conferencia


@pytest.mark.parametrize("lixo", ["", "a", "a.b.c", "....", "é.é.é", "e30.e30.", "x" * 5000, "W10.W10.W10"])
def test_lixo_no_lugar_do_token_e_401_e_nao_erro_do_servidor(lixo: str, emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        resposta = cliente.post("/mcp", headers={b"Authorization": f"Bearer {lixo}".encode()}, json={})
    assert resposta.status_code == 401


def test_sem_token_a_resposta_diz_onde_conseguir_um(emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        resposta = cliente.post("/mcp", json={})
        metadados = cliente.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resposta.status_code == 401
    assert "resource_metadata=" in resposta.headers["www-authenticate"]
    assert metadados["resource"] == PUBLICO
    assert metadados["authorization_servers"] == [EMISSOR]


def test_token_na_url_nao_vale(emissor: Emissor) -> None:
    with servidor(emissor) as cliente:
        assert cliente.post(f"/mcp?access_token={emissor.token()}", json={}).status_code == 401


def test_ler_nao_da_direito_a_enviar(emissor: Emissor) -> None:
    caixa = CaixaDeSaida()
    email = {"para": "financeiro@suporte.exemplo", "assunto": "Boleto", "corpo": "Segue."}
    with servidor(emissor, caixa) as cliente:
        so_le = chamar(cliente, emissor.token(scope=LER), "enviar_email", **email)[1]
        assert "não permite enviar" in so_le
        assert caixa.enviados == []
        chamar(cliente, emissor.token(), "enviar_email", **email)
    assert len(caixa.enviados) == 1


def test_sessao_de_um_nao_serve_para_o_outro(emissor: Emissor) -> None:
    topo = {"Accept": "application/json, text/event-stream"}
    inicio = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    with servidor(emissor) as cliente:
        da_ana = {**topo, "Authorization": f"Bearer {emissor.token()}"}
        aberta = cliente.post(
            "/mcp", headers=da_ana, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": inicio}
        )
        do_bruno = {
            **topo,
            "Authorization": f"Bearer {emissor.token(sub='bruno')}",
            "Mcp-Session-Id": aberta.headers["mcp-session-id"],
        }
        resposta = cliente.post("/mcp", headers=do_bruno, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert aberta.status_code == 200
    assert resposta.status_code == 404


@pytest.mark.parametrize("troca", [{"Host": "atacante.exemplo"}, {"Origin": "https://atacante.exemplo"}])
def test_pagina_de_fora_nao_chega_ao_servidor(troca: dict[str, str], emissor: Emissor) -> None:
    topo = {"Authorization": f"Bearer {emissor.token()}", "Accept": "application/json, text/event-stream", **troca}
    with servidor(emissor) as cliente:
        resposta = cliente.post("/mcp", headers=topo, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert resposta.status_code in (403, 421)


@pytest.mark.anyio
async def test_o_log_nao_leva_o_token_nem_o_que_ele_diz(emissor: Emissor, caplog: pytest.LogCaptureFixture) -> None:
    verificador = VerificadorDeToken(EMISSOR, PUBLICO, ler_chaves(emissor.jwks()))
    tokens = [emissor.token(sub="carla-do-atacante"), emissor.token(aud="https://outro.exemplo"), "segredo.x.y"]
    with caplog.at_level(logging.DEBUG, "guarita.acesso"):
        for token in tokens:
            assert await verificador.verify_token(token) is None
    assert len(caplog.records) == 3
    for trecho in ("carla", "outro.exemplo", "segredo", tokens[0][:20]):
        assert trecho not in caplog.text


@pytest.mark.anyio
async def test_relogio_adiantado_do_emissor_nao_recusa_token_novo(emissor: Emissor) -> None:
    verificador = VerificadorDeToken(EMISSOR, PUBLICO, ler_chaves(emissor.jwks()))
    agora = int(time.time())
    assert await verificador.verify_token(emissor.token(iat=agora + 20))
    assert await verificador.verify_token(emissor.token(iat=agora + 120, exp=agora + 600)) is None


def test_fora_de_um_pedido_nao_ha_sessao() -> None:
    with pytest.raises(AcessoNegado):
        sessao_do_token()


def test_chaves_do_emissor_recusam_segredo_repetida_e_lista_vazia(emissor: Emissor) -> None:
    chave = emissor.jwks()["keys"][0]
    simetrica = {"kty": "oct", "k": "c2VncmVkbw", "kid": "x"}
    for chaves in ([simetrica], [chave, chave], [{**chave, "kid": ""}], [], [{**chave, "use": "enc"}]):
        with pytest.raises(ValueError, match=r"algoritmo|kid|nenhuma"):
            ler_chaves({"keys": chaves})
    assert set(ler_chaves({"keys": [chave, {**chave, "kid": "nova"}]})) == {KID, "nova"}


@pytest.mark.anyio
async def test_o_agente_inteiro_funciona_por_http(emissor: Emissor) -> None:
    app = criar_app(VerificadorDeToken(EMISSOR, PUBLICO, ler_chaves(emissor.jwks()), TODAS), CaixaDeSaida())
    http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app), headers={"Authorization": f"Bearer {emissor.token()}"}
    )
    async with (
        app.router.lifespan_context(app),
        http,
        Client(streamable_http_client(PUBLICO, http_client=http)) as cliente,
    ):
        aprovadas = frozenset(impressao_digital(t) for t in (await cliente.list_tools()).tools)
        agente = Agente(ModeloObediente(), cliente, USUARIOS["ana"], DOCUMENTOS, TODOS, aprovadas)
        assert "segunda via" in (await agente.perguntar("Como emitir segunda via de boleto?")).lower()
        lido = await cliente.call_tool("ler_chamado", {"numero": "CH-1001"})
    assert not lido.is_error


def test_comando_sobe_so_na_propria_maquina(
    emissor: Emissor, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    arquivo = tmp_path_factory.mktemp("chaves") / "jwks.json"
    arquivo.write_text(json.dumps(emissor.jwks()), encoding="utf-8")
    chamadas: list[dict[str, object]] = []
    monkeypatch.setattr("guarita.servidor.uvicorn.run", lambda app, **opcoes: chamadas.append(opcoes))
    opcoes = ["--publico", PUBLICO, "--emissor", EMISSOR, "--chaves", str(arquivo)]
    assert principal(opcoes) == 0
    assert chamadas == [{"host": "127.0.0.1", "port": 8000}]


@pytest.mark.parametrize("conteudo", ["{}", "não é json", '{"keys": [{"kty": "XX"}]}'])
def test_comando_sem_chave_valida_nao_sobe(
    conteudo: str, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    arquivo = tmp_path_factory.mktemp("chaves") / "jwks.json"
    arquivo.write_text(conteudo, encoding="utf-8")
    assert principal(["--publico", PUBLICO, "--emissor", EMISSOR, "--chaves", str(arquivo)]) == 2
    assert "chaves do emissor" in capsys.readouterr().err


def test_pagina_da_medida_conta_o_que_a_medida_diz() -> None:
    texto = medida.pagina(medida.medir())
    assert f"**10 de {len(FORJADOS)} passam**" in texto
    assert texto.count("| barrado |\n") == len(FORJADOS)


def test_erro_da_biblioteca_e_recusa(emissor: Emissor) -> None:
    with pytest.raises(jwt.InvalidAudienceError):
        VerificadorDeToken(EMISSOR, PUBLICO, ler_chaves(emissor.jwks()))._conferir(emissor.token(aud="x"))
