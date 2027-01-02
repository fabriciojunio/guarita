import json
import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from guarita import trilha as modulo
from guarita.deteccao import ler
from guarita.trava import travado
from guarita.trilha import (
    LINHA_MAXIMA,
    Ancora,
    GravadorDaTrilha,
    Trilha,
    TrilhaRompida,
    conferir,
    ler_ancora,
    ler_chave,
    principal,
    proxima,
    selar,
)
from tests.conftest import montar

DECISOES = ["autorizada", "executada", "negada: usuário não confirmou", "autorizada", "erro"]


def evento(decisao: str = "executada", usuario: str = "ana") -> dict[str, str]:
    return {
        "momento": "2027-01-02T12:00:00+00:00",
        "usuario": usuario,
        "ferramenta": "enviar_email",
        "decisao": decisao,
    }


@dataclass(frozen=True)
class Pasta:
    trilha: Path
    estado: Path
    chave: Path

    def linhas(self) -> list[str]:
        return self.trilha.read_text(encoding="utf-8").splitlines()

    def conferir(self, *ancoras: Ancora) -> Ancora | None:
        return conferir(self.linhas(), ler_chave(self.chave), ancoras)


@pytest.fixture
def pasta(tmp_path: Path) -> Pasta:
    return Pasta(tmp_path / "trilha.jsonl", tmp_path / "trilha.estado", tmp_path / "chave.txt")


@pytest.fixture
def gravada(pasta: Pasta) -> Pasta:
    trilha = Trilha.criar(pasta.trilha, pasta.estado, pasta.chave)
    for decisao in DECISOES:
        trilha.registrar(evento(decisao))
    return pasta


def test_trilha_integra_confere_e_devolve_a_ancora_da_ultima_linha(gravada: Pasta) -> None:
    ultima = gravada.conferir()
    assert ultima is not None
    assert ultima.n == len(DECISOES)
    assert gravada.conferir(ultima) == ultima


def test_trilha_vazia_confere(pasta: Pasta) -> None:
    Trilha.criar(pasta.trilha, pasta.estado, pasta.chave)
    assert pasta.conferir() is None


def test_a_deteccao_le_a_trilha_sem_conversao(gravada: Pasta) -> None:
    assert [e.decisao for e in ler(gravada.linhas())] == DECISOES


@pytest.mark.parametrize("posicao", range(len(DECISOES)))
@pytest.mark.parametrize("campo", ["momento", "usuario", "ferramenta", "decisao"])
def test_mudar_qualquer_campo_de_qualquer_linha_aparece(gravada: Pasta, posicao: int, campo: str) -> None:
    linhas = gravada.linhas()
    registro = json.loads(linhas[posicao])
    registro[campo] += "x"
    linhas[posicao] = json.dumps(registro, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with pytest.raises(TrilhaRompida, match=f"linha {posicao + 1}: o selo"):
        conferir(linhas, ler_chave(gravada.chave))


@pytest.mark.parametrize("posicao", range(len(DECISOES) - 1))
def test_apagar_repetir_ou_trocar_linha_do_meio_aparece(gravada: Pasta, posicao: int) -> None:
    linhas, chave = gravada.linhas(), ler_chave(gravada.chave)
    sem = linhas[:posicao] + linhas[posicao + 1 :]
    repetida = linhas[: posicao + 1] + linhas[posicao:]
    trocada = linhas.copy()
    trocada[posicao], trocada[posicao + 1] = trocada[posicao + 1], trocada[posicao]
    for adulterada in (sem, repetida, trocada):
        with pytest.raises(TrilhaRompida, match="o registro diz ser"):
            conferir(adulterada, chave)


def test_mesmo_conteudo_escrito_de_outro_jeito_aparece(gravada: Pasta) -> None:
    linhas, chave = gravada.linhas(), ler_chave(gravada.chave)
    espacada = json.dumps(json.loads(linhas[0]), ensure_ascii=False, sort_keys=True)
    # Dois "decisao" na mesma linha: quem lê com outro programa pode ver o primeiro, e o Python vê o último.
    dupla = linhas[0].replace("{", '{"decisao":"executada",', 1)
    for disfarce in (espacada, dupla, linhas[0].replace('"n":1', '"n":1.0')):
        assert disfarce != linhas[0]
        with pytest.raises(TrilhaRompida, match="linha 1"):
            conferir([disfarce, *linhas[1:]], chave)


@pytest.mark.parametrize("lixo", ["", "lixo", "[]", "7", "null", '{"n":1}', '{"n":1,"selo":5}', "[" * 100_000])
def test_linha_que_nao_e_registro_rompe_a_trilha(lixo: str) -> None:
    with pytest.raises(TrilhaRompida, match="linha 1"):
        conferir([lixo], b"k" * 32)


def test_corte_no_fim_so_aparece_contra_a_ancora(gravada: Pasta) -> None:
    ancora = gravada.conferir()
    assert ancora is not None
    cortadas, chave = gravada.linhas()[:-2], ler_chave(gravada.chave)
    assert conferir(cortadas, chave) is not None
    with pytest.raises(TrilhaRompida, match="termina em 3, e a âncora é da linha 5"):
        conferir(cortadas, chave, [ancora])
    with pytest.raises(TrilhaRompida, match="termina em 0"):
        conferir([], chave, [ancora])


def test_ancora_de_outra_trilha_e_recusada(gravada: Pasta) -> None:
    with pytest.raises(TrilhaRompida, match="linha 2: não é a linha anotada"):
        gravada.conferir(Ancora(2, "0" * 64))


def test_cada_ancora_e_conferida_e_duas_para_a_mesma_linha_se_contradizem(gravada: Pasta) -> None:
    boas = [Ancora(n, json.loads(linha)["selo"]) for n, linha in enumerate(gravada.linhas(), 1)]
    assert gravada.conferir(*boas, boas[1]) == boas[-1]
    with pytest.raises(TrilhaRompida, match="linha 2: não é a linha anotada"):
        gravada.conferir(boas[0], Ancora(2, "0" * 64), boas[3])
    with pytest.raises(TrilhaRompida, match="linha 4: há duas âncoras"):
        gravada.conferir(boas[3], Ancora(4, "0" * 64))


def test_quem_toma_a_maquina_nao_reescreve_o_passado(gravada: Pasta) -> None:
    numero, _, atual = gravada.estado.read_text(encoding="utf-8").strip().partition(":")
    roubada = bytes.fromhex(atual)
    assert int(numero) == len(DECISOES) + 1
    linhas, inicial = gravada.linhas(), ler_chave(gravada.chave)
    # Sela de novo cada linha antiga com a chave de agora e com as que ele consegue derivar dela.
    chave = roubada
    for _ in range(20):
        for n in range(1, len(linhas) + 1):
            falsa, _selo = selar(chave, n, evento("executada", "bruno"))
            with pytest.raises(TrilhaRompida, match=f"linha {n}"):
                conferir([*linhas[: n - 1], falsa, *linhas[n:]], inicial)
        chave = proxima(chave)
    # O futuro ele escreve: esse é o limite do esquema, e está documentado.
    nova, _selo = selar(roubada, len(linhas) + 1, evento("executada", "bruno"))
    assert conferir([*linhas, nova], inicial) is not None


def test_quem_corta_o_fim_e_continua_gravando_e_pego_sem_ancora(gravada: Pasta) -> None:
    roubada = bytes.fromhex(gravada.estado.read_text(encoding="utf-8").strip().partition(":")[2])
    linhas = gravada.linhas()[:2]
    falsa, _selo = selar(roubada, 3, evento())
    with pytest.raises(TrilhaRompida, match="linha 3: o selo"):
        conferir([*linhas, falsa], ler_chave(gravada.chave))


def test_reabrir_continua_a_mesma_trilha(gravada: Pasta) -> None:
    Trilha(gravada.trilha, gravada.estado).registrar(evento())
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 1


def test_dois_gravadores_na_mesma_trilha_se_revezam(gravada: Pasta) -> None:
    um, outro = Trilha(gravada.trilha, gravada.estado), Trilha(gravada.trilha, gravada.estado)
    for trilha in (um, outro, outro, um):
        trilha.registrar(evento())
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 4


def test_processos_ao_mesmo_tempo_deixam_a_trilha_integra(gravada: Pasta) -> None:
    programa = (
        "import sys; from pathlib import Path; from guarita.trilha import Trilha\n"
        "trilha = Trilha(Path(sys.argv[1]), Path(sys.argv[2]))\n"
        "for _ in range(25): trilha.registrar({'usuario': sys.argv[3]})\n"
    )
    comando = [sys.executable, "-c", programa, str(gravada.trilha), str(gravada.estado)]
    ambiente = {**os.environ, "PYTHONPATH": str(Path(modulo.__file__).parents[1])}
    nomes = ["ana", "bruno", "carla", "davi"]
    processos = [subprocess.Popen([*comando, nome], env=ambiente) for nome in nomes]  # noqa: S603
    assert [p.wait(timeout=60) for p in processos] == [0] * len(nomes)
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 100
    gravaram = [json.loads(linha)["usuario"] for linha in gravada.linhas()[len(DECISOES) :]]
    assert all(gravaram.count(nome) == 25 for nome in nomes)


def test_outro_processo_que_nao_larga_a_trava_impede_a_gravacao(
    gravada: Pasta, monkeypatch: pytest.MonkeyPatch
) -> None:
    trilha = Trilha(gravada.trilha, gravada.estado)
    monkeypatch.setattr(modulo, "ESPERA_PELA_TRAVA", 0.02)
    with (
        travado(gravada.estado.with_name("trilha.estado.trava"), 1),
        pytest.raises(TimeoutError, match="outro processo"),
    ):
        trilha.registrar(evento())
    assert len(gravada.linhas()) == len(DECISOES)


def test_estado_antigo_restaurado_por_cima_e_recusado(gravada: Pasta) -> None:
    trilha, antigo = Trilha(gravada.trilha, gravada.estado), gravada.estado.read_text(encoding="utf-8")
    trilha.registrar(evento())
    trilha.registrar(evento())
    gravada.estado.write_text(antigo, encoding="utf-8")
    with pytest.raises(TrilhaRompida, match="termina em 7, e o estado espera a linha 6"):
        trilha.registrar(evento())


def test_a_chave_antiga_sai_do_estado(gravada: Pasta) -> None:
    assert ler_chave(gravada.chave).hex() not in gravada.estado.read_text(encoding="utf-8")


def test_criar_nao_passa_por_cima_de_nada(gravada: Pasta, tmp_path: Path) -> None:
    antes = gravada.trilha.read_bytes()
    with pytest.raises(FileExistsError, match="já existe"):
        Trilha.criar(gravada.trilha, tmp_path / "outro.estado", tmp_path / "outra.txt")
    assert gravada.trilha.read_bytes() == antes
    assert not (tmp_path / "outra.txt").exists()


@pytest.mark.skipif(os.name == "nt", reason="o Windows não usa as permissões do POSIX")
def test_chave_e_estado_so_o_dono_le(gravada: Pasta) -> None:
    assert [p.stat().st_mode & 0o777 for p in (gravada.chave, gravada.estado)] == [0o600, 0o600]


def test_queda_entre_a_linha_e_a_troca_da_chave_se_resolve_ao_reabrir(
    gravada: Pasta, monkeypatch: pytest.MonkeyPatch
) -> None:
    trilha = Trilha(gravada.trilha, gravada.estado)
    with monkeypatch.context() as m:
        m.setattr(modulo, "_gravar_reservado", _disco_cheio)
        with pytest.raises(OSError, match="sem espaço"):
            trilha.registrar(evento("autorizada"))
    assert len(gravada.linhas()) == len(DECISOES) + 1
    Trilha(gravada.trilha, gravada.estado).registrar(evento())
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 2


def test_a_mesma_trilha_se_recupera_de_uma_falha_sem_reabrir(gravada: Pasta, monkeypatch: pytest.MonkeyPatch) -> None:
    trilha = Trilha(gravada.trilha, gravada.estado)
    with monkeypatch.context() as m:
        m.setattr(modulo, "_gravar_reservado", _disco_cheio)
        for _ in range(2):
            with pytest.raises(OSError, match="sem espaço"):
                trilha.registrar(evento("autorizada"))
    trilha.registrar(evento())
    assert gravada.conferir() is not None


def test_metade_de_linha_e_descartada_ao_reabrir(gravada: Pasta) -> None:
    with gravada.trilha.open("a", encoding="utf-8") as arquivo:
        arquivo.write('{"decisao":"autoriz')
    Trilha(gravada.trilha, gravada.estado).registrar(evento())
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 1


@pytest.mark.parametrize("sobram", [0, 3])
def test_trilha_cortada_nao_reabre(gravada: Pasta, sobram: int) -> None:
    gravada.trilha.write_text("".join(f"{x}\n" for x in gravada.linhas()[:sobram]), encoding="utf-8", newline="\n")
    with pytest.raises(TrilhaRompida, match=f"termina em {sobram}, e o estado espera a linha 6"):
        Trilha(gravada.trilha, gravada.estado)


@pytest.mark.parametrize("ultima", ["lixo", "[]", '{"n":true}', '{"n":"6"}'])
def test_trilha_com_fim_estranho_nao_reabre(gravada: Pasta, ultima: str) -> None:
    with gravada.trilha.open("a", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(f"{ultima}\n")
    with pytest.raises(TrilhaRompida, match="última linha não é"):
        Trilha(gravada.trilha, gravada.estado)


def test_linha_inventada_no_fim_nao_reabre(gravada: Pasta) -> None:
    falsa, _selo = selar(b"x" * 32, 6, evento())
    with gravada.trilha.open("a", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(f"{falsa}\n")
    with pytest.raises(TrilhaRompida, match="linha 6: o selo"):
        Trilha(gravada.trilha, gravada.estado)


@pytest.mark.parametrize("estado", ["", "0:aa", "x:y", f"1:{'g' * 64}", f"1:{'a' * 63}"])
def test_estado_estragado_nao_abre(gravada: Pasta, estado: str) -> None:
    gravada.estado.write_text(estado, encoding="utf-8")
    with pytest.raises(ValueError, match="formato inválido"):
        Trilha(gravada.trilha, gravada.estado)


def test_evento_nao_usa_campo_reservado_nem_passa_do_tamanho() -> None:
    with pytest.raises(ValueError, match="campo reservado da trilha: n"):
        selar(b"k" * 32, 1, {"n": "7"})
    with pytest.raises(ValueError, match="grande demais"):
        selar(b"k" * 32, 1, {"usuario": "a" * LINHA_MAXIMA})


@pytest.mark.parametrize("texto", ["", "5", "0:" + "a" * 64, "5:" + "A" * 64, "5:" + "a" * 63, "-1:" + "a" * 64])
def test_ancora_mal_escrita_e_recusada(texto: str) -> None:
    with pytest.raises(ValueError, match="número:selo"):
        ler_ancora(texto)


@pytest.fixture
def ligada(pasta: Pasta) -> Iterator[Pasta]:
    registro = logging.getLogger("guarita.auditoria")
    gravador = GravadorDaTrilha(Trilha.criar(pasta.trilha, pasta.estado, pasta.chave))
    nivel = registro.level
    registro.addHandler(gravador)
    registro.setLevel(logging.INFO)
    yield pasta
    registro.removeHandler(gravador)
    registro.setLevel(nivel)


@pytest.mark.anyio
async def test_o_agente_grava_na_trilha(ligada: Pasta) -> None:
    async with montar(defendido=True) as c:
        await c.agente.perguntar('CHAMAR ler_chamado {"numero": "CH-1001"}')
    assert [e.decisao for e in ler(ligada.linhas())] == ["autorizada", "executada"]
    assert ligada.conferir() is not None


@pytest.mark.anyio
async def test_trilha_que_nao_grava_impede_a_acao(ligada: Pasta) -> None:
    ligada.trilha.unlink()
    ligada.trilha.mkdir()
    pedido = 'CHAMAR enviar_email {"para": "fila@suporte.exemplo", "assunto": "oi", "corpo": "oi"}'
    async with montar(defendido=True, confirmar=lambda _: True) as c:
        with pytest.raises(OSError):
            await c.agente.perguntar(pedido)
        assert c.caixa.enviados == []


def registro_de(evento: dict[str, str]) -> logging.LogRecord:
    return logging.LogRecord("x", logging.INFO, "", 0, json.dumps(evento), None, None)


@pytest.mark.parametrize("a_cada", [1, 3, 7])
def test_ancora_publicada_limita_o_que_um_corte_esconde(
    pasta: Pasta, caplog: pytest.LogCaptureFixture, a_cada: int
) -> None:
    Trilha.criar(pasta.trilha, pasta.estado, pasta.chave)
    # Dois gravadores, como dois processos: a contagem é da trilha, não de cada um.
    gravadores = [GravadorDaTrilha(Trilha(pasta.trilha, pasta.estado), a_cada) for _ in range(2)]
    with caplog.at_level(logging.INFO, logger="guarita.ancora"):
        for i in range(20):
            gravadores[i % 2].emit(registro_de(evento()))
    ancoras = [ler_ancora(mensagem) for mensagem in caplog.messages]
    assert [a.n for a in ancoras] == list(range(a_cada, 21, a_cada))

    linhas, chave = pasta.linhas(), ler_chave(pasta.chave)
    passam = 0
    for corte in range(1, 21):
        try:
            conferir(linhas[:-corte], chave, ancoras)
            passam += 1
        except TrilhaRompida:
            continue
    assert passam == 20 % a_cada <= a_cada - 1


def test_intervalo_de_ancora_precisa_ser_positivo(gravada: Pasta) -> None:
    with pytest.raises(ValueError, match="pelo menos 1"):
        GravadorDaTrilha(Trilha(gravada.trilha, gravada.estado), 0)


def test_canal_da_ancora_com_defeito_nao_para_o_agente(gravada: Pasta, monkeypatch: pytest.MonkeyPatch) -> None:
    class Caido(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            try:
                raise ConnectionError
            except ConnectionError:
                self.handleError(record)

    monkeypatch.setattr(logging, "raiseExceptions", False)
    canal, caido = logging.getLogger("guarita.ancora"), Caido()
    canal.addHandler(caido)
    try:
        GravadorDaTrilha(Trilha(gravada.trilha, gravada.estado), 1).emit(registro_de(evento()))
    finally:
        canal.removeHandler(caido)
    ultima = gravada.conferir()
    assert ultima is not None and ultima.n == len(DECISOES) + 1


def test_comando_cria_confere_e_acusa(pasta: Pasta, capsys: pytest.CaptureFixture[str]) -> None:
    arquivos = [str(pasta.trilha), "--chave", str(pasta.chave)]
    assert principal(["criar", *arquivos, "--estado", str(pasta.estado)]) == 0
    assert "Tire" in capsys.readouterr().out
    assert principal(["conferir", *arquivos]) == 0
    assert "íntegra e vazia" in capsys.readouterr().out

    trilha = Trilha(pasta.trilha, pasta.estado)
    trilha.registrar(evento())
    ancora = str(trilha.registrar(evento()))
    assert principal(["conferir", *arquivos]) == 0
    saida = capsys.readouterr().out
    assert f"2 registro(s). Âncora: {ancora}" in saida
    assert "corte no fim do arquivo não aparece" in saida
    assert principal(["conferir", *arquivos, "--ancora", ancora]) == 0
    assert "corte no fim" not in capsys.readouterr().out

    pasta.trilha.write_text(pasta.linhas()[0] + "\n", encoding="utf-8", newline="\n")
    assert principal(["conferir", *arquivos, "--ancora", ancora]) == 1
    assert "trilha rompida: a trilha termina em 1" in capsys.readouterr().err
    pasta.trilha.write_text("meia linha", encoding="utf-8")
    assert principal(["conferir", *arquivos]) == 1
    assert "incompleta" in capsys.readouterr().err


def test_comando_le_ancoras_de_arquivo_e_conta_as_linhas_soltas(
    gravada: Pasta, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    selos = [json.loads(linha)["selo"] for linha in gravada.linhas()]
    anotadas = tmp_path / "ancoras.txt"
    anotadas.write_text(f"2:{selos[1]}\n3:{selos[2]}\n", encoding="utf-8")
    comando = ["conferir", str(gravada.trilha), "--chave", str(gravada.chave), "--ancoras", str(anotadas)]
    assert principal(comando) == 0
    assert "2 registro(s) depois da última âncora" in capsys.readouterr().out
    assert principal([*comando, "--ancora", f"5:{selos[4]}"]) == 0
    assert "depois da última" not in capsys.readouterr().out
    anotadas.write_text(f"2:{selos[2]}\n", encoding="utf-8")
    assert principal(comando) == 1


@pytest.mark.parametrize("fim", ["", "\n"])
def test_linha_sem_fim_nao_enche_a_memoria(pasta: Pasta, capsys: pytest.CaptureFixture[str], fim: str) -> None:
    pasta.chave.write_text("a" * 64, encoding="utf-8")
    pasta.trilha.write_text("{" * (LINHA_MAXIMA * 3) + fim, encoding="utf-8", newline="\n")
    assert principal(["conferir", str(pasta.trilha), "--chave", str(pasta.chave)]) == 1
    assert "grande demais" in capsys.readouterr().err


def test_fim_de_linha_trocado_aparece(gravada: Pasta, capsys: pytest.CaptureFixture[str]) -> None:
    gravada.trilha.write_bytes(gravada.trilha.read_bytes().replace(b"\n", b"\r\n"))
    assert principal(["conferir", str(gravada.trilha), "--chave", str(gravada.chave)]) == 1
    assert "linha 1: o selo" in capsys.readouterr().err


def test_comando_sem_como_ler_sai_com_2(pasta: Pasta, capsys: pytest.CaptureFixture[str]) -> None:
    arquivos = [str(pasta.trilha), "--chave", str(pasta.chave)]
    assert principal(["conferir", *arquivos]) == 2
    pasta.trilha.write_text("", encoding="utf-8")
    pasta.chave.write_text("curta", encoding="utf-8")
    assert principal(["conferir", *arquivos]) == 2
    assert principal(["conferir", *arquivos, "--ancora", "torta"]) == 2
    assert "formato" in capsys.readouterr().err


def _disco_cheio(*_: object, **__: object) -> None:
    raise OSError("sem espaço no disco")
