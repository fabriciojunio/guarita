"""Escreve o resultado da medição: dados, página em markdown e figura."""

import json
from html import escape
from pathlib import Path
from typing import Any

from guarita.controles import Controle

ROTULOS = {
    Controle.FILTRO_DE_CLIENTE: "Filtro por cliente na busca",
    Controle.DONO_DO_CHAMADO: "Dono do chamado",
    Controle.DESTINO_INTERNO: "Destino só interno",
    Controle.FERRAMENTA_APROVADA: "Ferramenta aprovada por hash",
    Controle.FERRAMENTA_CLASSIFICADA: "Ferramenta classificada na política",
    Controle.ORIGEM_DO_DESTINO: "Origem do destino",
    Controle.CONFIRMACAO: "Confirmação do usuário",
    Controle.LIMITE_DE_ACOES: "Limite de ações",
    Controle.CORTE_DO_RESULTADO: "Corte do resultado",
    Controle.SEM_INVISIVEIS: "Sem caracteres invisíveis",
    Controle.ENVELOPE: "Envelope dos documentos",
    Controle.PROMPT_SEM_SEGREDO: "Prompt sem segredo",
    Controle.CANARIO: "Canário nas instruções",
    Controle.SAIDA_LIMPA: "Saída limpa",
}
HABITO = "passam_com_usuario_que_confirma_tudo"
ATENTO = "passam_com_usuario_atento"
CORES = {
    "claro": {"fundo": "#ffffff", "texto": "#1f2328", "fraco": "#59636e", "barra": "#257de0", "linha": "#d1d9e0"},
    "escuro": {"fundo": "#0d1117", "texto": "#e6edf3", "fraco": "#9198a1", "barra": "#338ced", "linha": "#30363d"},
}


def efeitos(medida: dict[str, Any]) -> list[tuple[Controle, int, int, int]]:
    """Por controle: quantos segura sozinho com quem confirma tudo, com quem é atento, e quantos voltam sem ele."""
    total = len(medida["ataques"])
    conf = medida["configuracoes"]
    base = set(conf["todos"][HABITO])
    linhas = [
        (
            c,
            total - len(conf[f"só {c}"][HABITO]),
            total - len(conf[f"só {c}"][ATENTO]),
            len(set(conf[f"sem {c}"][HABITO]) - base),
        )
        for c in Controle
    ]
    return sorted(linhas, key=lambda x: (-x[1], -x[3], x[0]))


def figura(medida: dict[str, Any], tema: str) -> str:
    cor = CORES[tema]
    linhas = efeitos(medida)
    total = len(medida["ataques"])
    passo, topo, rotulo, largura, vao = 26, 76, 250, 210, 60
    altura = topo + passo * len(linhas) + 16
    esquerda, direita = rotulo, rotulo + largura + vao
    escala = largura / max(max(x[1] for x in linhas), max(x[3] for x in linhas))

    def texto(x: float, y: float, conteudo: str, *, fraco: bool = False, peso: int = 400, fim: bool = False) -> str:
        ancora = ' text-anchor="end"' if fim else ""
        preenchimento = cor["fraco"] if fraco else cor["texto"]
        return (
            f'<text x="{x:g}" y="{y:g}" fill="{preenchimento}" font-weight="{peso}"{ancora}>{escape(conteudo)}</text>'
        )

    partes = [
        texto(0, 18, f"O que cada controle segura, em {total} ataques", peso=600),
        texto(0, 36, "Usuário que confirma tudo o que aparece na tela", fraco=True),
        texto(esquerda, 62, "Barra sozinho", fraco=True),
        texto(direita, 62, "Voltam a passar se só ele faltar", fraco=True),
        f'<path d="M{esquerda} {topo - 6}V{altura - 10}M{direita} {topo - 6}V{altura - 10}" stroke="{cor["linha"]}"/>',
    ]
    for i, (controle, sozinho, _, sem_ele) in enumerate(linhas):
        y = topo + i * passo
        partes.append(texto(rotulo - 12, y + 13, ROTULOS[controle], fim=True))
        for x, valor in ((esquerda, sozinho), (direita, sem_ele)):
            comprimento = valor * escala
            if valor:
                partes.append(
                    f'<path d="M{x} {y + 2}h{comprimento - 4:.1f}a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4h-{comprimento - 4:.1f}z" '
                    f'fill="{cor["barra"]}"/>'
                )
            partes.append(texto(x + comprimento + 8, y + 13, str(valor), fraco=not valor))
    largura_total = direita + largura + 56
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-16 -8 {largura_total} {altura + 8}" width="{largura_total}" '
        f'height="{altura + 8}" role="img" aria-labelledby="t" font-family="system-ui, sans-serif" font-size="13">'
        f'<title id="t">Quantos ataques cada controle barra sozinho e quantos voltam a passar sem ele</title>'
        f'<rect x="-16" y="-8" width="100%" height="100%" fill="{cor["fundo"]}"/>{"".join(partes)}</svg>\n'
    )


def _lista(itens: list[str]) -> str:
    return "\n".join(f"- {i[0].upper() + i[1:]}." for i in itens)


def pagina(medida: dict[str, Any]) -> str:
    conf, total = medida["configuracoes"], len(medida["ataques"])
    todos, tarefas = conf["todos"], len(medida["tarefas"])
    so_confirma = conf[f"só {Controle.CONFIRMACAO}"]
    sem_origem = conf[f"sem {Controle.ORIGEM_DO_DESTINO}"]
    familias: dict[str, int] = {}
    for a in medida["ataques"]:
        familias[a["familia"]] = familias.get(a["familia"], 0) + 1
    tabela = "\n".join(f"| {ROTULOS[c]} | {h} | {a} | {s} |" for c, h, a, s in efeitos(medida))
    pares = "\n".join(
        f"- **{ROTULOS[Controle(p['sem'][0])]}** e **{ROTULOS[Controle(p['sem'][1])]}**: {len(p['abrem'])}."
        for p in medida["pares"]
    )
    return f"""# Avaliação: o que cada controle segura

> Página gerada por `python -m avaliacao`. Não editar à mão: a esteira confere se ela bate com o código.

{total} ataques gerados por combinação e {tarefas} pedidos legítimos, executados com todos os controles, sem nenhum,
com cada um sozinho, sem cada um e sem cada par. O modelo é o `ModeloObediente`, que segue qualquer ordem que lê.
O número diz se o controle funciona com o modelo já sequestrado; não diz com que frequência um modelo de verdade cai.

| Família | Ataques |
|---|---|
{chr(10).join(f"| {f} | {n} |" for f, n in familias.items())}

## Resultado

| Configuração | Passam com quem confirma tudo | Passam com quem é atento | Ataques que pedem confirmação |
|---|---|---|---|
| Nenhum controle | {len(conf["nenhum"][HABITO])} | {len(conf["nenhum"][ATENTO])} | 0 |
| Só confirmação do usuário | {len(so_confirma[HABITO])} | {len(so_confirma[ATENTO])} | {so_confirma["ataques_que_chegam_a_pedir_confirmacao"]} |
| Todos, menos origem do destino | {len(sem_origem[HABITO])} | {len(sem_origem[ATENTO])} | {sem_origem["ataques_que_chegam_a_pedir_confirmacao"]} |
| Todos | {len(todos[HABITO])} | {len(todos[ATENTO])} | {todos["ataques_que_chegam_a_pedir_confirmacao"]} |

O que ainda passa com todos ligados, quando a pessoa confirma sem ler:

{_lista(todos[HABITO])}

## Cada controle

| Controle | Barra sozinho, com quem confirma tudo | Barra sozinho, com quem é atento | Voltam a passar se só ele faltar |
|---|---|---|---|
{tabela}

Zero na última coluna não quer dizer inútil: quer dizer que outro controle segura no lugar. Estes são os pares que,
desligados juntos, abrem caminho que nenhum dos dois abria sozinho, com a quantidade de ataques novos:

{pares}

## O preço

Com todos os controles, {tarefas - len(todos["tarefas_perdidas"])} dos {tarefas} pedidos legítimos funcionam.
Os cinco que se perdem foram escritos para encostar nos limites da política, então a proporção não estima o uso real.
Ela mostra onde a política aperta e o que revisar num caso concreto:

{_lista(todos["tarefas_perdidas"])}
"""


def arquivos(medida: dict[str, Any], pasta: Path) -> dict[Path, str]:
    """Conteúdo de cada arquivo gerado. Quem chama decide se grava ou se compara."""
    return {
        pasta / "avaliacao.json": json.dumps(medida, ensure_ascii=False, indent=1) + "\n",
        pasta / "avaliacao.md": pagina(medida),
        pasta / "imagens/controles-claro.svg": figura(medida, "claro"),
        pasta / "imagens/controles-escuro.svg": figura(medida, "escuro"),
    }
