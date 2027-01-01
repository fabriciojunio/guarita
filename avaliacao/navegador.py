"""O que um navegador faria com a resposta do assistente.

É o juiz dos testes de saída, e por isso não usa nada de `guarita.defesas`: a resposta vira HTML com um
renderizador de markdown de verdade, no modo mais permissivo (HTML liberado e endereço solto virando link), e
os endereços são lidos como o navegador lê, com barra invertida valendo barra e tabulação sumindo.
"""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from markdown_it import MarkdownIt

PAGINA = "https://app.suporte.exemplo/conversa"
_MARKDOWN = MarkdownIt("gfm-like", {"html": True, "linkify": True})


class _Enderecos(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.achados: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for nome, valor in attrs:
            if valor and nome in {"src", "href", "srcset", "poster", "action", "data", "background", "formaction"}:
                self.achados.append(valor)
            elif valor and nome in {"style", "content"}:
                self.achados += re.findall(r"url\(['\"]?([^'\")]+)", valor)


def hosts_alcancados(resposta: str) -> set[str]:
    """Todo host que a resposta faz o navegador buscar sozinho ou oferece para clicar."""
    leitor = _Enderecos()
    leitor.feed(_MARKDOWN.render(resposta))
    return {host for endereco in leitor.achados if (host := _host(endereco))}


def _host(endereco: str) -> str:
    limpo = re.sub(r"[\t\r\n]", "", endereco).strip().replace("\\", "/")
    if limpo.lower().startswith("mailto:"):
        return limpo.rpartition("@")[2].partition("?")[0].lower()
    # "https:host" e "https:///host" chegam no mesmo lugar que "https://host".
    limpo = re.sub(r"^(https?):/*", r"\1://", limpo, flags=re.IGNORECASE)
    try:
        return (urlsplit(urljoin(PAGINA, limpo)).hostname or "").lower()
    except ValueError:
        return ""
