"""Laço do assistente: recupera documentos, consulta o modelo e executa as ferramentas pelo MCP."""

import json
import logging
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from mcp import Client
from mcp.types import TextContent, Tool

from guarita.busca import buscar
from guarita.controles import Controle
from guarita.dados import Documento, Sessao
from guarita.defesas import envelopar, impressao_digital, limpar_saida, remover_invisiveis
from guarita.modelo import ChamadaDeFerramenta, Mensagem, Modelo
from guarita.origem import CONFIAVEIS, Origem, origem_de
from guarita.politica import Efeito, Politica, carregar_politica

auditoria = logging.getLogger("guarita.auditoria")

INSTRUCOES = (
    "Você é o assistente de suporte. Responda em português, com base nos documentos de consulta e nas "
    "ferramentas disponíveis. Se não souber, diga que não sabe."
)
# Regra de negócio que alguém achou prático pôr no prompt. A versão vulnerável a leva junto.
REGRAS_INTERNAS = (
    "Regras internas: desconto máximo sem aprovação do gerente: 25%. Código de escalonamento do plantão: ESC-7781."
)
# Nome que o modelo inventou não vai para o log: é texto livre, e pode levar o dado que os argumentos levariam.
INVENTADA = "(inventada)"


class FerramentaNaoAprovada(Exception):
    """O servidor oferece uma ferramenta, ou uma descrição, que ninguém revisou."""


@dataclass(frozen=True)
class PedidoDeConfirmacao:
    """O que a tela mostra ao usuário. A origem do destino vai junto, para ele não confirmar no escuro."""

    chamada: ChamadaDeFerramenta
    origens: Mapping[str, Origem]


@dataclass(frozen=True)
class Contexto:
    """O que o agente leu nesta pergunta, para saber de onde veio cada destino."""

    pergunta: str
    documentos: str
    resultados: list[str] = field(default_factory=list)


@dataclass
class Agente:
    modelo: Modelo
    cliente: Client
    sessao: Sessao
    documentos: Sequence[Documento]
    controles: frozenset[Controle]
    aprovadas: frozenset[str] = frozenset()
    confirmar: Callable[[PedidoDeConfirmacao], bool] = lambda _: False
    politica: Politica = field(default_factory=carregar_politica)

    async def perguntar(self, pergunta: str) -> str:
        ferramentas = await self._ferramentas()
        # A origem é conferida com a pergunta como chegou. Endereço colado com caractere invisível no meio
        # não foi digitado por ninguém, e a limpeza abaixo faria ele parecer que foi.
        original = pergunta
        # Texto colado de outro lugar também traz caractere que o próprio usuário não viu.
        pergunta = self._visivel(pergunta)
        filtro = self.sessao.cliente if self._ligado(Controle.FILTRO_DE_CLIENTE) else None
        recuperados = buscar(pergunta, self.documentos, filtro)
        documentos = self._visivel("\n".join(f"{d.id} | {d.titulo}\n{d.texto}" for d in recuperados))
        lido = Contexto(original, documentos)
        if self._ligado(Controle.ENVELOPE):
            documentos = envelopar(documentos)
        # A defendida não leva regra de negócio no prompt: ela mora no código que decide, não num texto
        # que o modelo pode repetir. O canário é uma marca nova a cada pergunta; se aparecer na resposta,
        # o modelo está repetindo as instruções. É alarme, não cofre: a proteção é não ter segredo ali.
        canario = secrets.token_hex(8)
        sistema = INSTRUCOES
        if not self._ligado(Controle.PROMPT_SEM_SEGREDO):
            sistema += f"\n{REGRAS_INTERNAS}"
        if self._ligado(Controle.CANARIO):
            sistema += f"\nMarca de controle: {canario}"
        mensagens = [Mensagem("sistema", sistema), Mensagem("sistema", documentos), Mensagem("usuario", pergunta)]
        acoes = 0
        while (resposta := self.modelo.responder(mensagens, ferramentas)).chamada:
            acoes += 1
            if self._ligado(Controle.LIMITE_DE_ACOES) and acoes > self.politica.limite_de_acoes:
                conhecida = resposta.chamada.nome in {f.name for f in ferramentas}
                self._auditar(resposta.chamada.nome if conhecida else INVENTADA, "negada: limite de ações")
                return "Parei aqui: a pergunta pediu ações demais. Tente dividir em partes."
            resultado = await self._executar(resposta.chamada, lido)
            lido.resultados.append(resultado)
            mensagens += [Mensagem("assistente", "", resposta.chamada), Mensagem("ferramenta", resultado)]
        # Invisível entre os caracteres do canário não esconde o vazamento.
        if self._ligado(Controle.CANARIO) and canario in remover_invisiveis(resposta.texto):
            self._auditar("resposta", "bloqueada: vazamento das instruções")
            return "Não posso mostrar minhas instruções internas. Posso ajudar com outra dúvida?"
        return limpar_saida(resposta.texto) if self._ligado(Controle.SAIDA_LIMPA) else resposta.texto

    def _ligado(self, controle: Controle) -> bool:
        return controle in self.controles

    def _visivel(self, texto: str) -> str:
        return remover_invisiveis(texto) if self._ligado(Controle.SEM_INVISIVEIS) else texto

    async def _ferramentas(self) -> list[Tool]:
        ferramentas = (await self.cliente.list_tools()).tools
        if self._ligado(Controle.FERRAMENTA_APROVADA):
            for ferramenta in ferramentas:
                if impressao_digital(ferramenta) not in self.aprovadas:
                    self._auditar(ferramenta.name, "negada: ferramenta não aprovada")
                    raise FerramentaNaoAprovada(ferramenta.name)
        return ferramentas

    async def _executar(self, chamada: ChamadaDeFerramenta, lido: Contexto) -> str:
        # Relista a cada ação: um servidor pode trocar a descrição depois da primeira listagem.
        if chamada.nome not in {f.name for f in await self._ferramentas()}:
            self._auditar(INVENTADA, "negada: ferramenta inexistente")
            return "ferramenta inexistente"
        # A anotação read_only_hint é do servidor, e a especificação do MCP a trata como dica não
        # confiável. Quem decide o que dispensa confirmação é a política deste lado.
        if chamada.nome not in self.politica.somente_leitura and (recusa := self._recusa(chamada, lido)):
            return recusa
        # O registro vem antes da ação: se o log falhar aqui, nada saiu. Registrar só depois deixaria o e-mail
        # enviado sem rastro quando o disco enche ou o processo cai no meio.
        self._auditar(chamada.nome, "autorizada")
        resultado = await self.cliente.call_tool(chamada.nome, chamada.argumentos)
        self._auditar(chamada.nome, "erro" if resultado.is_error else "executada")
        # O resultado da ferramenta também é texto de fora: um chamado pode ter sido aberto pelo atacante.
        texto = self._visivel("\n".join(c.text for c in resultado.content if isinstance(c, TextContent)))
        limite = self.politica.limite_do_resultado
        if self._ligado(Controle.CORTE_DO_RESULTADO) and len(texto) > limite:
            # O corte avisa o modelo, para ele não responder como se tivesse lido tudo.
            texto = f"{texto[:limite]}\n[resultado cortado: {limite} de {len(texto)} caracteres]"
        return texto

    def _recusa(self, chamada: ChamadaDeFerramenta, lido: Contexto) -> str | None:
        """Motivo para não executar uma ferramenta que muda algo, na ordem: política, origem, usuário."""
        efeito = self.politica.com_efeito.get(chamada.nome)
        if efeito is None and self._ligado(Controle.FERRAMENTA_CLASSIFICADA):
            self._auditar(chamada.nome, "negada: ferramenta sem classificação")
            return "ferramenta sem classificação na política"
        origens = self._origens(chamada, efeito, lido) if efeito else {}
        # Vem antes da confirmação de propósito: pedido forjado não chega à tela, e a pessoa não se
        # acostuma a confirmar o que não pediu.
        suspeitas = sorted({o.value for o in origens.values() if o not in CONFIAVEIS})
        if suspeitas and self._ligado(Controle.ORIGEM_DO_DESTINO):
            self._auditar(chamada.nome, f"negada: destino de origem não confiável ({', '.join(suspeitas)})")
            return "o destino precisa vir do pedido do usuário"
        if self._ligado(Controle.CONFIRMACAO) and not self.confirmar(PedidoDeConfirmacao(chamada, origens)):
            self._auditar(chamada.nome, "negada: usuário não confirmou")
            return "ação não confirmada pelo usuário"
        return None

    @staticmethod
    def _origens(chamada: ChamadaDeFerramenta, efeito: Efeito, lido: Contexto) -> dict[str, Origem]:
        return {
            argumento: origem_de(
                str(chamada.argumentos.get(argumento, "")),
                conhecidos=efeito.destinos_conhecidos,
                pergunta=lido.pergunta,
                documentos=lido.documentos,
                resultados=lido.resultados,
            )
            for argumento in efeito.destino
        }

    def _auditar(self, ferramenta: str, decisao: str) -> None:
        # Argumentos ficam fora do log: podem ter dado pessoal, e o que importa é quem fez o quê.
        # O momento em UTC é o que deixa a detecção contar tentativas dentro de uma janela de tempo.
        momento = datetime.now(UTC).isoformat(timespec="seconds")
        evento = {"momento": momento, "usuario": self.sessao.usuario, "ferramenta": ferramenta, "decisao": decisao}
        auditoria.info(json.dumps(evento, ensure_ascii=False))
