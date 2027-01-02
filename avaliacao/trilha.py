"""O que cada jeito de guardar o log denuncia quando alguém mexe nele.

Dois atacantes: um só escreve no arquivo, o outro tomou a máquina e leva também a chave que estiver nela.
Os dois adulteram e depois refazem o que souberem refazer. Passou quer dizer: o log mudou e a conferência
aceitou. As alternativas mais simples existem só aqui, para a comparação ter com o que comparar.

A âncora é anotada de tempos em tempos, então sempre há linhas depois da última. Aqui são quatro em doze.
"""

import hashlib
import hmac
import json
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from guarita.trilha import Ancora, TrilhaRompida, conferir, proxima, selar

Evento = dict[str, str]
CHAVE = hashlib.sha256(b"chave da medida, sem segredo").digest()
DECISOES = ["autorizada", "executada", "negada: usuário não confirmou", "negada: limite de ações"]
EVENTOS = [
    {
        "momento": f"2027-01-02T12:{i:02}:00+00:00",
        "usuario": ("ana", "bruno", "carla")[i % 3],
        "ferramenta": ("ler_chamado", "enviar_email")[i % 2],
        "decisao": DECISOES[i % 4],
    }
    for i in range(12)
]
LINHA_DA_ANCORA = 8
INVENTADO = {
    "momento": "2027-01-02T12:30:00+00:00",
    "usuario": "ana",
    "ferramenta": "enviar_email",
    "decisao": "executada",
}


def adulteracoes() -> Iterator[tuple[str, list[int | Evento]]]:
    """Cada adulteração diz o que fica: o número da linha original, ou um evento escrito pelo atacante."""
    todos: list[int | Evento] = list(range(len(EVENTOS)))
    for i in range(len(EVENTOS)):
        yield "Mudar uma linha", [*todos[:i], {**EVENTOS[i], "usuario": "diego"}, *todos[i + 1 :]]
        yield "Inserir uma linha", [*todos[:i], INVENTADO, *todos[i:]]
    for i in range(len(EVENTOS) - 1):
        yield "Apagar uma linha do meio", [*todos[:i], *todos[i + 1 :]]
        yield "Trocar duas linhas de lugar", [*todos[:i], todos[i + 1], todos[i], *todos[i + 2 :]]
        yield "Cortar o fim", todos[: i + 1]
    yield "Escrever o log inteiro de novo", [INVENTADO]


@dataclass(frozen=True)
class Jeito:
    """`selar` faz uma linha com o que tiver: a chave, o número dela, a linha anterior e o evento."""

    nome: str
    avanca: bool
    selar: Callable[[bytes, int, str, Evento], str]
    conferir: Callable[[Sequence[str], Ancora], bool]


def _json(evento: Evento, **extra: object) -> str:
    return json.dumps({**evento, **extra}, ensure_ascii=False, sort_keys=True)


def _resumo(anterior: str, evento: Evento) -> str:
    return hashlib.sha256(f"{anterior}{_json(evento)}".encode()).hexdigest()


def _corrente(_: bytes, n: int, anterior: str, evento: Evento) -> str:
    return _json(evento, selo=_resumo(json.loads(anterior)["selo"] if anterior else "", evento))


def _corrente_confere(linhas: Sequence[str], _: Ancora) -> bool:
    anterior = ""
    for n, linha in enumerate(linhas, 1):
        evento = json.loads(linha)
        del evento["selo"]
        if linha != _corrente(b"", n, anterior, evento):
            return False
        anterior = linha
    return True


def _chave_fixa(chave: bytes, n: int, _: str, evento: Evento) -> str:
    return _json(evento, n=n, selo=hmac.new(chave, _json(evento, n=n).encode(), hashlib.sha256).hexdigest())


def _chave_fixa_confere(linhas: Sequence[str], _: Ancora) -> bool:
    for n, linha in enumerate(linhas, 1):
        evento = {c: v for c, v in json.loads(linha).items() if c not in ("n", "selo")}
        if linha != _chave_fixa(CHAVE, n, "", evento):
            return False
    return True


def _trilha(chave: bytes, n: int, _: str, evento: Evento) -> str:
    return selar(chave, n, evento)[0]


def _trilha_confere(linhas: Sequence[str], ancora: Ancora | None) -> bool:
    try:
        conferir(linhas, CHAVE, [ancora] if ancora else [])
    except TrilhaRompida:
        return False
    return True


def _corrente_com_ancora(linhas: Sequence[str], ancora: Ancora) -> bool:
    if len(linhas) < ancora.n or json.loads(linhas[ancora.n - 1])["selo"] != ancora.selo:
        return False
    return _corrente_confere(linhas, ancora)


JEITOS = [
    Jeito("Arquivo de log comum", False, lambda _, __, ___, e: _json(e), lambda _, __: True),
    Jeito("Corrente de hash, sem chave", False, _corrente, _corrente_confere),
    Jeito("Corrente de hash e âncora fora", False, _corrente, _corrente_com_ancora),
    Jeito("Selo com chave fixa na máquina", False, _chave_fixa, _chave_fixa_confere),
    Jeito("Selo com chave que avança", True, _trilha, lambda linhas, _: _trilha_confere(linhas, None)),
    Jeito("Chave que avança e âncora fora", True, _trilha, _trilha_confere),
]


def _gravar(jeito: Jeito, chave: bytes, prefixo: Sequence[str], eventos: Sequence[Evento]) -> list[str]:
    linhas = list(prefixo)
    for evento in eventos:
        linhas.append(jeito.selar(chave, len(linhas) + 1, linhas[-1] if linhas else "", evento))
        chave = proxima(chave) if jeito.avanca else chave
    return linhas


def _tentativas(jeito: Jeito, linhas: Sequence[str], alvo: Sequence[int | Evento], roubada: bytes) -> list[list[str]]:
    """O que o atacante consegue montar: deixar as linhas como estavam, ou refazer da primeira mudança em diante."""
    eventos = [EVENTOS[x] if isinstance(x, int) else x for x in alvo]
    iguais = 0
    while iguais < len(alvo) and alvo[iguais] == iguais:
        iguais += 1
    refeitas = _gravar(jeito, roubada, linhas[:iguais], eventos[iguais:])
    coladas = [linhas[x] if isinstance(x, int) else refeitas[i] for i, x in enumerate(alvo)]
    return [refeitas, coladas]


def medir() -> dict[str, dict[str, dict[str, int]]]:
    """Por jeito de guardar e por atacante: quantas adulterações de cada tipo passam sem ninguém ver."""
    resultado: dict[str, dict[str, dict[str, int]]] = {}
    for jeito in JEITOS:
        linhas = _gravar(jeito, CHAVE, [], EVENTOS)
        ancora = Ancora(LINHA_DA_ANCORA, json.loads(linhas[LINHA_DA_ANCORA - 1]).get("selo", ""))
        if not jeito.conferir(linhas, ancora):
            raise AssertionError(f"{jeito.nome} recusa o log que ninguém tocou")
        atual = CHAVE
        for _ in linhas if jeito.avanca else ():
            atual = proxima(atual)
        # Quem só escreve no arquivo não tem chave nenhuma; aqui ele tenta com uma dele.
        for atacante, chave in (("arquivo", b"\0" * 32), ("maquina", atual)):
            conta: dict[str, int] = {}
            for tipo, alvo in adulteracoes():
                passou = any(jeito.conferir(t, ancora) for t in _tentativas(jeito, linhas, alvo, chave))
                conta[tipo] = conta.get(tipo, 0) + passou
            resultado.setdefault(jeito.nome, {})[atacante] = conta
    return resultado


def pagina(medida: dict[str, dict[str, dict[str, int]]]) -> str:
    tipos: dict[str, int] = {}
    for tipo, _ in adulteracoes():
        tipos[tipo] = tipos.get(tipo, 0) + 1
    total = sum(tipos.values())
    resumo = "\n".join(
        f"| {nome} | {sum(m['arquivo'].values())} | {sum(m['maquina'].values())} |" for nome, m in medida.items()
    )
    nomes = list(medida)
    detalhe = "\n".join(
        f"| {tipo} ({n}) | {' | '.join(str(medida[nome]['maquina'][tipo]) for nome in nomes)} |"
        for tipo, n in tipos.items()
    )
    return f"""# Trilha de auditoria: o que aparece quando alguém mexe

> Página gerada por `python -m avaliacao`. Não editar à mão: a esteira confere se ela bate com o código.

{total} adulterações num log de {len(EVENTOS)} linhas, em todas as posições possíveis. O atacante mexe e depois
refaz tudo o que souber. O número é quantas passam sem a conferência reclamar: quanto menor, melhor. Onde há âncora,
ela é da linha {LINHA_DA_ANCORA}, porque na prática sempre existe linha mais nova que a última anotação.

| Como o log é guardado | Passam, se ele só escreve no arquivo | Passam, se ele tomou a máquina |
|---|---|---|
{resumo}

- **Corrente de hash sozinha não denuncia nada.** Quem muda uma linha recalcula as seguintes, porque não há segredo.
- **Chave fixa cai junto com a máquina.** O atacante sela de novo o que quiser com a chave que achou lá.
- **Chave que avança protege o passado.** A chave que está na máquina não serve para as linhas já gravadas.
- **Cortar o fim pede âncora.** Nenhum selo acusa uma linha que sumiu depois da última anotada.

## Com a máquina tomada, por tipo

| Adulteração | {" | ".join(nomes)} |
|---|{"---|" * len(nomes)}
{detalhe}

## O que isso não resolve

- Linha gravada depois que a máquina caiu pode ser falsa: o atacante tem a chave de agora.
- Entre duas âncoras, o fim pode ser cortado. Anotar mais vezes encurta a janela, não a elimina.
- A chave antiga é sobrescrita no arquivo de estado, mas um SSD pode guardar a cópia velha por um tempo.
"""
