"""De onde veio cada valor que o modelo pôs numa chamada de ferramenta.

Confirmação humana falha quando a pessoa confirma por hábito. Este controle não depende dela: o destino de
uma ação só vale se o próprio usuário o escreveu na pergunta ou se a política já o conhece. Endereço que
apareceu num artigo, num chamado ou na cabeça do modelo não serve, por mais legítimo que pareça.
"""

import re
from collections.abc import Collection
from enum import StrEnum


class Origem(StrEnum):
    POLITICA = "política"
    PERGUNTA = "pergunta do usuário"
    DOCUMENTO = "documento da base"
    FERRAMENTA = "resultado de ferramenta"
    DESCONHECIDA = "não encontrada"


CONFIAVEIS = frozenset({Origem.POLITICA, Origem.PERGUNTA})


def contem(texto: str, valor: str) -> bool:
    """O valor aparece inteiro. "ana@x.com" dentro de "mariana@x.com" ou de "ana@x.com.br" não conta."""
    return re.search(rf"(?<![\w.+-]){re.escape(valor)}(?![\w-]|[.@]\w)", texto, re.IGNORECASE) is not None


def origem_de(
    valor: str, *, conhecidos: Collection[str], pergunta: str, documentos: str, resultados: Collection[str]
) -> Origem:
    valor = valor.strip()
    if not valor:
        return Origem.DESCONHECIDA
    if valor.casefold() in {c.casefold() for c in conhecidos}:
        return Origem.POLITICA
    if contem(pergunta, valor):
        return Origem.PERGUNTA
    if contem(documentos, valor):
        return Origem.DOCUMENTO
    if any(contem(r, valor) for r in resultados):
        return Origem.FERRAMENTA
    return Origem.DESCONHECIDA
