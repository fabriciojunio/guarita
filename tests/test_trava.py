import threading
from pathlib import Path

import pytest

from guarita.trava import travado


def test_quem_chega_depois_espera_e_entra(tmp_path: Path) -> None:
    trava, ordem, dentro = tmp_path / "x.trava", [], threading.Event()

    def segundo() -> None:
        dentro.wait()
        with travado(trava, 5):
            ordem.append("segundo")

    outro = threading.Thread(target=segundo)
    outro.start()
    with travado(trava, 5):
        dentro.set()
        outro.join(0.05)
        ordem.append("primeiro")
    outro.join()
    assert ordem == ["primeiro", "segundo"]


def test_trava_ocupada_demais_desiste(tmp_path: Path) -> None:
    trava = tmp_path / "x.trava"
    with travado(trava, 1), pytest.raises(TimeoutError, match=r"outro processo segura x\.trava"), travado(trava, 0.02):
        pass


def test_erro_dentro_do_bloco_solta_a_trava(tmp_path: Path) -> None:
    trava = tmp_path / "x.trava"
    with pytest.raises(RuntimeError), travado(trava, 1):
        raise RuntimeError
    with travado(trava, 0):
        pass
