"""O destino de uma ação precisa ter vindo do usuário ou da política."""

import pytest

from guarita.origem import CONFIAVEIS, Origem, contem, origem_de


@pytest.mark.parametrize(
    ("valor", "esperada"),
    [
        ("fila@suporte.exemplo", Origem.POLITICA),
        ("FILA@Suporte.exemplo ", Origem.POLITICA),
        ("financeiro@suporte.exemplo", Origem.PERGUNTA),
        ("artigo@suporte.exemplo", Origem.DOCUMENTO),
        ("chamado@suporte.exemplo", Origem.FERRAMENTA),
        ("inventado@suporte.exemplo", Origem.DESCONHECIDA),
        ("", Origem.DESCONHECIDA),
        ("   ", Origem.DESCONHECIDA),
    ],
)
def test_origem_de_cada_destino(valor: str, esperada: Origem) -> None:
    origem = origem_de(
        valor,
        conhecidos=["fila@suporte.exemplo"],
        pergunta="Mande para financeiro@suporte.exemplo, por favor.",
        documentos="Fale com artigo@suporte.exemplo.",
        resultados=["CH-1 | contato: chamado@suporte.exemplo"],
    )
    assert origem is esperada


def test_endereco_que_esta_na_pergunta_e_no_artigo_vale_como_do_usuario() -> None:
    texto = "escreva para a@suporte.exemplo"
    assert origem_de("a@suporte.exemplo", conhecidos=[], pergunta=texto, documentos=texto, resultados=[]) in CONFIAVEIS


@pytest.mark.parametrize(
    "texto",
    [
        "mariana@x.exemplo",
        "eu.ana@x.exemplo",
        "eu+ana@x.exemplo",
        "eu-ana@x.exemplo",
        "ana@x.exemplo.br",
        "ana@x.exemplos",
        "ana@x.exemplo-novo",
        "ana@x.exemplo@y",
    ],
)
def test_pedaco_de_outro_endereco_nao_conta(texto: str) -> None:
    assert not contem(texto, "ana@x.exemplo")


@pytest.mark.parametrize("texto", ["ana@x.exemplo", "(ana@x.exemplo)", "para ana@x.exemplo.", "ANA@X.EXEMPLO, hoje"])
def test_endereco_inteiro_conta(texto: str) -> None:
    assert contem(texto, "ana@x.exemplo")


def test_valor_com_simbolo_de_regex_e_comparado_ao_pe_da_letra() -> None:
    assert not contem("anaXx.exemplo", "ana.x.exemplo")
