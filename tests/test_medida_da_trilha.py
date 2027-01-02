from avaliacao.trilha import JEITOS, adulteracoes, medir, pagina

TOTAL = sum(1 for _ in adulteracoes())


def test_cada_peca_da_trilha_fecha_um_caminho_que_a_anterior_deixava() -> None:
    medida = medir()
    passam = {nome: (sum(m["arquivo"].values()), sum(m["maquina"].values())) for nome, m in medida.items()}
    assert passam["Corrente de hash, sem chave"] == (TOTAL, TOTAL)
    assert passam["Selo com chave fixa na máquina"] == (11, TOTAL)
    assert passam["Selo com chave que avança"] == (11, 11)
    assert passam["Chave que avança e âncora fora"] == (4, 4)


def test_com_a_trilha_completa_so_passa_o_corte_depois_da_ancora() -> None:
    final = medir()["Chave que avança e âncora fora"]["maquina"]
    assert {tipo for tipo, n in final.items() if n} == {"Cortar o fim"}


def test_a_pagina_mostra_todos_os_jeitos() -> None:
    texto = pagina(medir())
    assert all(texto.count(j.nome) == 2 for j in JEITOS)
