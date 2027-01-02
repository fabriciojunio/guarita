"""Trava entre processos, no sistema operacional.

Cai sozinha quando o processo morre, então queda no meio da gravação não deixa a trilha presa.
"""

import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

ENTRE_TENTATIVAS = 0.005

if sys.platform == "win32":
    import msvcrt

    def _tentar(arquivo: int) -> None:
        msvcrt.locking(arquivo, msvcrt.LK_NBLCK, 1)

    def _soltar(arquivo: int) -> None:
        msvcrt.locking(arquivo, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _tentar(arquivo: int) -> None:
        fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _soltar(arquivo: int) -> None:
        fcntl.flock(arquivo, fcntl.LOCK_UN)


@contextmanager
def travado(caminho: Path, espera: float) -> Iterator[None]:
    """Segura a trava durante o bloco. Passou da espera, levanta TimeoutError."""
    arquivo = os.open(caminho, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        limite = time.monotonic() + espera
        while True:
            try:
                _tentar(arquivo)
                break
            except OSError as erro:
                if time.monotonic() >= limite:
                    raise TimeoutError(f"outro processo segura {caminho.name} há mais de {espera:g} s") from erro
                time.sleep(ENTRE_TENTATIVAS)
        try:
            yield
        finally:
            _soltar(arquivo)
    finally:
        os.close(arquivo)
