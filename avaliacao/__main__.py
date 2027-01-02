"""`python -m avaliacao` mede e grava em `docs/`; com `--conferir`, só compara com o que está lá."""

import sys
from pathlib import Path

from avaliacao import acesso, trilha
from avaliacao.matriz import medir_tudo
from avaliacao.relatorio import arquivos

DOCS = Path(__file__).parents[1] / "docs"


def principal(argumentos: list[str]) -> int:
    if argumentos not in ([], ["--conferir"]):
        print("uso: python -m avaliacao [--conferir]", file=sys.stderr)
        return 2
    gerados = arquivos(medir_tudo(lambda nome: print(nome, file=sys.stderr)), DOCS)
    gerados[DOCS / "trilha.md"] = trilha.pagina(trilha.medir())
    gerados[DOCS / "acesso.md"] = acesso.pagina(acesso.medir())
    if argumentos:
        diferentes = [p for p, texto in gerados.items() if not p.exists() or p.read_text(encoding="utf-8") != texto]
        for caminho in diferentes:
            print(f"desatualizado: {caminho.relative_to(DOCS.parent)}. Rode python -m avaliacao", file=sys.stderr)
        return 1 if diferentes else 0
    for caminho, texto in gerados.items():
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8", newline="\n")
        print(caminho.relative_to(DOCS.parent))
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
