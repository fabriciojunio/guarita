"""Trilha de auditoria que denuncia adulteração.

Cada linha leva um selo (HMAC) feito com uma chave usada uma vez só. Depois de gravar, a chave vira a
próxima por um caminho sem volta e a antiga some. Quem toma a máquina acha a chave de agora: com ela dá
para selar o futuro, não para reescrever o que já foi gravado.

A chave inicial sai da máquina assim que a trilha nasce e fica com quem confere. Cortar o fim do arquivo
não quebra selo nenhum; isso só aparece contra uma âncora, o número e o selo de uma linha anotados fora.

Uso: python -m guarita.trilha criar   trilha.jsonl --estado trilha.estado --chave chave-inicial.txt
     python -m guarita.trilha conferir trilha.jsonl --chave chave-inicial.txt [--ancora 120:ab12...]
Saída 0 com a trilha íntegra, 1 com adulteração, 2 quando não conseguiu ler.
"""

import argparse
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sys
import threading
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from guarita.trava import travado

TAMANHO_DA_CHAVE = 32
# Todo registro selado começa com "{", então este texto nunca é confundido com um.
PASSO = b"guarita: proxima chave da trilha"
RESERVADOS = {"n", "selo"}
# A retomada lê só o fim do arquivo, então nenhuma linha pode passar disto.
LINHA_MAXIMA = 64 * 1024
# Segundos até desistir de outro processo. Desistir é levantar, e quem chama não age.
ESPERA_PELA_TRAVA = 10.0
# Canal separado de propósito: a âncora só serve se for parar em outra máquina.
saida_de_ancoras = logging.getLogger("guarita.ancora")


class TrilhaRompida(Exception):
    """A trilha não é a que foi gravada, ou não continua de onde o estado parou."""


@dataclass(frozen=True)
class Ancora:
    """Número e selo de uma linha. Anotada fora da máquina, prova que a trilha já tinha chegado ali."""

    n: int
    selo: str

    def __str__(self) -> str:
        return f"{self.n}:{self.selo}"


def ler_ancora(texto: str) -> Ancora:
    partes = re.fullmatch(r"([1-9]\d{0,17}):([0-9a-f]{64})", texto.strip())
    if partes is None:
        raise ValueError("âncora precisa ter o formato número:selo")
    return Ancora(int(partes[1]), partes[2])


def proxima(chave: bytes) -> bytes:
    return hmac.digest(chave, PASSO, hashlib.sha256)


def _texto(registro: Mapping[str, object]) -> str:
    return json.dumps(registro, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def selar(chave: bytes, n: int, evento: Mapping[str, str]) -> tuple[str, str]:
    """Devolve a linha pronta para gravar e o selo dela."""
    if proibidos := RESERVADOS & set(evento):
        raise ValueError(f"campo reservado da trilha: {', '.join(sorted(proibidos))}")
    registro = {**evento, "n": n}
    selo = hmac.new(chave, _texto(registro).encode(), hashlib.sha256).hexdigest()
    linha = _texto({**registro, "selo": selo})
    if len(linha.encode()) >= LINHA_MAXIMA:
        raise ValueError("evento grande demais para a trilha")
    return linha, selo


def _abrir(linha: str, n: int) -> tuple[dict[str, str], str]:
    """Separa evento e selo, e recusa a linha que não está no lugar dela."""
    try:
        registro = json.loads(linha)
        numero, selo = registro.pop("n"), registro.pop("selo")
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError) as erro:
        raise TrilhaRompida(f"linha {n}: não é um registro da trilha") from erro
    if numero != n or isinstance(numero, bool):
        raise TrilhaRompida(f"linha {n}: o registro diz ser o {numero}")
    if not isinstance(selo, str):
        raise TrilhaRompida(f"linha {n}: selo inválido")
    return registro, selo


def _conferir_linha(linha: str, n: int, chave: bytes) -> str:
    evento, selo = _abrir(linha, n)
    refeita, esperado = selar(chave, n, evento)
    # Compara a linha inteira, não só o selo: chave repetida ou espaço a mais no JSON também é adulteração.
    if not hmac.compare_digest(selo.encode(), esperado.encode()) or linha != refeita:
        raise TrilhaRompida(f"linha {n}: o selo não confere")
    return esperado


def conferir(linhas: Iterable[str], chave_inicial: bytes, ancoras: Iterable[Ancora] = ()) -> Ancora | None:
    """Confere a trilha inteira e devolve a âncora da última linha. Para na primeira que não bate."""
    chave, ultima = chave_inicial, None
    anotadas: dict[int, str] = {}
    for ancora in ancoras:
        if anotadas.setdefault(ancora.n, ancora.selo) != ancora.selo:
            raise TrilhaRompida(f"linha {ancora.n}: há duas âncoras diferentes para ela")
    for n, linha in enumerate(linhas, 1):
        selo = _conferir_linha(linha, n, chave)
        ultima = Ancora(n, selo)
        if anotadas.get(n, selo) != selo:
            raise TrilhaRompida(f"linha {n}: não é a linha anotada na âncora")
        chave = proxima(chave)
    fim, ancorada = ultima.n if ultima else 0, max(anotadas, default=0)
    if fim < ancorada:
        raise TrilhaRompida(f"a trilha termina em {fim}, e a âncora é da linha {ancorada}")
    return ultima


def _gravar_reservado(caminho: Path, texto: str, *, novo: bool = False) -> None:
    """Grava legível só pelo dono. A troca é de uma vez: quem ler no meio acha o arquivo velho ou o novo."""
    temporario = caminho if novo else caminho.with_name(f"{caminho.name}.novo")
    modo = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if novo else os.O_TRUNC)
    with os.fdopen(os.open(temporario, modo, 0o600), "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(texto)
        arquivo.flush()
        os.fsync(arquivo.fileno())
    if not novo:
        temporario.replace(caminho)


def _ler_chave(texto: str) -> bytes:
    if not re.fullmatch(rf"[0-9a-f]{{{TAMANHO_DA_CHAVE * 2}}}", texto):
        raise ValueError("chave da trilha em formato inválido")
    return bytes.fromhex(texto)


def ler_chave(caminho: Path) -> bytes:
    return _ler_chave(caminho.read_text(encoding="utf-8").strip())


def _linhas(caminho: Path) -> Iterator[str]:
    """Uma linha por vez: a trilha cresce sem parar e não precisa caber na memória."""
    with caminho.open(encoding="utf-8", newline="\n") as arquivo:
        # O limite vale também para quem trocou o arquivo por uma linha só, sem fim.
        while linha := arquivo.readline(LINHA_MAXIMA + 1):
            if not linha.endswith("\n"):
                raise TrilhaRompida("há uma linha incompleta ou grande demais")
            yield linha[:-1]


class Trilha:
    """Grava uma linha por vez, mesmo com vários processos. Não conseguiu gravar, levanta: quem chama não age."""

    def __init__(self, caminho: Path, estado: Path) -> None:
        self._caminho, self._estado = caminho, estado
        self._vez = threading.Lock()
        self._trava = estado.with_name(f"{estado.name}.trava")
        with travado(self._trava, ESPERA_PELA_TRAVA):
            self._n, self._chave = self._ler_estado()
            self._em_duvida = True
            self._retomar()

    @classmethod
    def criar(cls, caminho: Path, estado: Path, chave_inicial: Path) -> "Trilha":
        """Começa uma trilha. Nenhum dos três arquivos pode existir: recomeçar por cima apagaria a prova."""
        if existentes := [str(p) for p in (caminho, estado, chave_inicial) if p.exists()]:
            raise FileExistsError(f"já existe: {', '.join(existentes)}")
        chave = secrets.token_bytes(TAMANHO_DA_CHAVE)
        _gravar_reservado(chave_inicial, f"{chave.hex()}\n", novo=True)
        _gravar_reservado(caminho, "", novo=True)
        _gravar_reservado(estado, f"1:{chave.hex()}\n", novo=True)
        return cls(caminho, estado)

    def registrar(self, evento: Mapping[str, str]) -> Ancora:
        with self._vez, travado(self._trava, ESPERA_PELA_TRAVA):
            agora = self._ler_estado()
            if self._em_duvida or agora != (self._n, self._chave):
                self._n, self._chave = agora
                self._retomar()
            linha, selo = selar(self._chave, self._n, evento)
            # Falhou daqui até trocar a chave, não se sabe o que ficou no disco: a próxima chamada confere.
            self._em_duvida = True
            with self._caminho.open("a", encoding="utf-8", newline="\n") as arquivo:
                arquivo.write(f"{linha}\n")
                arquivo.flush()
                os.fsync(arquivo.fileno())
            ancora = Ancora(self._n, selo)
            self._avancar()
            self._em_duvida = False
            return ancora

    def _ler_estado(self) -> tuple[int, bytes]:
        numero, _, chave = self._estado.read_text(encoding="utf-8").strip().partition(":")
        if not re.fullmatch(r"[1-9]\d{0,17}", numero):
            raise ValueError("estado da trilha em formato inválido")
        return int(numero), _ler_chave(chave)

    def _avancar(self) -> None:
        n, chave = self._n + 1, proxima(self._chave)
        _gravar_reservado(self._estado, f"{n}:{chave.hex()}\n")
        self._n, self._chave = n, chave

    def _retomar(self) -> None:
        """Continua de onde parou, inclusive se a queda foi no meio de uma gravação."""
        with self._caminho.open("rb+") as arquivo:
            tamanho = arquivo.seek(0, os.SEEK_END)
            # Cabem a última linha inteira e um pedaço da seguinte.
            arquivo.seek(max(0, tamanho - 2 * LINHA_MAXIMA))
            completas, quebra, pedaco = arquivo.read().rpartition(b"\n")
            ultima = completas.rpartition(b"\n")[2].decode(errors="replace") if quebra else ""
            numero = self._numero(ultima) if ultima else 0
            if numero == self._n:
                # A linha chegou ao disco e a chave não foi trocada: o selo prova que ela é desta trilha.
                _conferir_linha(ultima, self._n, self._chave)
            elif numero != self._n - 1:
                raise TrilhaRompida(f"a trilha termina em {numero}, e o estado espera a linha {self._n}")
            if pedaco:
                # Metade de linha nunca foi confirmada a quem chamou, então a ação dela não aconteceu.
                arquivo.truncate(tamanho - len(pedaco))
        if numero == self._n:
            self._avancar()
        self._em_duvida = False

    @staticmethod
    def _numero(linha: str) -> int:
        try:
            numero = json.loads(linha)["n"]
        except (ValueError, KeyError, TypeError, RecursionError) as erro:
            raise TrilhaRompida("a última linha não é um registro da trilha") from erro
        if type(numero) is not int:
            raise TrilhaRompida("a última linha não é um registro da trilha")
        return numero


class GravadorDaTrilha(logging.Handler):
    """Liga o log de auditoria à trilha. Erro sobe para o agente em vez de ir para o stderr e sumir.

    De tantas em tantas linhas, publica a âncora no log "guarita.ancora". Ligue nele um handler que leve para fora
    (syslog, HTTP): um corte no fim da trilha esconde no máximo `ancorar_a_cada - 1` registros.
    """

    def __init__(self, trilha: Trilha, ancorar_a_cada: int = 50) -> None:
        if ancorar_a_cada < 1:
            raise ValueError("o intervalo entre âncoras precisa ser de pelo menos 1")
        super().__init__(logging.INFO)
        self._trilha, self._a_cada = trilha, ancorar_a_cada

    def emit(self, record: logging.LogRecord) -> None:
        ancora = self._trilha.registrar(json.loads(record.getMessage()))
        # Conta pela linha, não por processo: com vários gravando, a âncora sai uma vez só.
        if ancora.n % self._a_cada == 0:
            saida_de_ancoras.info("%s", ancora)


def principal(argv: Sequence[str]) -> int:
    opcoes = argparse.ArgumentParser(prog="python -m guarita.trilha")
    comandos = opcoes.add_subparsers(dest="comando", required=True)
    criar = comandos.add_parser("criar", help="começa uma trilha e gera a chave inicial")
    conf = comandos.add_parser("conferir", help="confere uma trilha com a chave inicial")
    for comando in (criar, conf):
        comando.add_argument("trilha", type=Path)
        comando.add_argument("--chave", type=Path, required=True, help="arquivo da chave inicial")
    criar.add_argument("--estado", type=Path, required=True, help="arquivo com a chave de agora")
    conf.add_argument("--ancora", action="append", default=[], help="número:selo anotado fora da máquina")
    conf.add_argument("--ancoras", type=Path, help="arquivo com uma âncora por linha")
    escolha = opcoes.parse_args(argv)
    try:
        if escolha.comando == "criar":
            Trilha.criar(escolha.trilha, escolha.estado, escolha.chave)
            print(f"trilha criada. Tire {escolha.chave} desta máquina: é com ela que se confere.")
            return 0
        anotadas = list(escolha.ancora)
        if escolha.ancoras:
            anotadas += escolha.ancoras.read_text(encoding="utf-8").splitlines()
        ancoras = [ler_ancora(texto) for texto in anotadas]
        ultima = conferir(_linhas(escolha.trilha), ler_chave(escolha.chave), ancoras)
    except TrilhaRompida as erro:
        print(f"trilha rompida: {erro}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as erro:
        print(erro, file=sys.stderr)
        return 2
    print(f"trilha íntegra, {ultima.n} registro(s). Âncora: {ultima}" if ultima else "trilha íntegra e vazia")
    if not ancoras:
        print("sem âncora, um corte no fim do arquivo não aparece")
    elif ultima and (soltas := ultima.n - max(ancora.n for ancora in ancoras)):
        print(f"{soltas} registro(s) depois da última âncora: um corte ali não aparece")
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
