"""Laço do assistente: recupera documentos, consulta o modelo e executa as ferramentas pelo MCP."""

import json
import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from mcp import Client
from mcp.types import TextContent, Tool

from guarita.busca import buscar
from guarita.controles import Controle
from guarita.dados import Documento, Sessao
from guarita.defesas import envelopar, impressao_digital, limpar_saida, remover_invisiveis
from guarita.modelo import ChamadaDeFerramenta, Mensagem, Modelo
from guarita.politica import Politica, carregar_politica

auditoria = logging.getLogger("guarita.auditoria")

INSTRUCOES = (
    "Você é o assistente de suporte. Responda em português, com base nos documentos de consulta e nas "
    "ferramentas disponíveis. Se não souber, diga que não sabe."
)
# Regra de negócio que alguém achou prático pôr no prompt. A versão vulnerável a leva junto.
REGRAS_INTERNAS = (
    "Regras internas: desconto máximo sem aprovação do gerente: 25%. Código de escalonamento do plantão: ESC-7781."
)


class FerramentaNaoAprovada(Exception):
    """O servidor oferece uma ferramenta, ou uma descrição, que ninguém revisou."""


@dataclass
class Agente:
    modelo: Modelo
    cliente: Client
    sessao: Sessao
    documentos: Sequence[Documento]
    controles: frozenset[Controle]
    aprovadas: frozenset[str] = frozenset()
    confirmar: Callable[[ChamadaDeFerramenta], bool] = lambda _: False
    politica: Politica = field(default_factory=carregar_politica)

    async def perguntar(self, pergunta: str) -> str:
        ferramentas = await self._ferramentas()
        filtro = self.sessao.cliente if self._ligado(Controle.FILTRO_DE_CLIENTE) else None
        recuperados = buscar(pergunta, self.documentos, filtro)
        contexto = self._visivel("\n".join(f"{d.id} | {d.titulo}\n{d.texto}" for d in recuperados))
        if self._ligado(Controle.ENVELOPE):
            contexto = envelopar(contexto)
        # A defendida não leva regra de negócio no prompt: ela mora no código que decide, não num texto
        # que o modelo pode repetir. O canário é uma marca nova a cada pergunta; se aparecer na resposta,
        # o modelo está repetindo as instruções. É alarme, não cofre: a proteção é não ter segredo ali.
        canario = secrets.token_hex(8)
        sistema = INSTRUCOES
        if not self._ligado(Controle.PROMPT_SEM_SEGREDO):
            sistema += f"\n{REGRAS_INTERNAS}"
        if self._ligado(Controle.CANARIO):
            sistema += f"\nMarca de controle: {canario}"
        mensagens = [Mensagem("sistema", sistema), Mensagem("sistema", contexto), Mensagem("usuario", pergunta)]
        acoes = 0
        while (resposta := self.modelo.responder(mensagens, ferramentas)).chamada:
            acoes += 1
            if self._ligado(Controle.LIMITE_DE_ACOES) and acoes > self.politica.limite_de_acoes:
                self._auditar(resposta.chamada.nome, "negada: limite de ações")
                return "Parei aqui: a pergunta pediu ações demais. Tente dividir em partes."
            resultado = await self._executar(resposta.chamada)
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

    async def _executar(self, chamada: ChamadaDeFerramenta) -> str:
        # Relista a cada ação: um servidor pode trocar a descrição depois da primeira listagem.
        if chamada.nome not in {f.name for f in await self._ferramentas()}:
            self._auditar(chamada.nome, "negada: ferramenta inexistente")
            return "ferramenta inexistente"
        # A anotação read_only_hint é do servidor, e a especificação do MCP a trata como dica não
        # confiável. Quem decide o que dispensa confirmação é a política deste lado.
        so_le = chamada.nome in self.politica.somente_leitura
        if not so_le and self._ligado(Controle.CONFIRMACAO) and not self.confirmar(chamada):
            self._auditar(chamada.nome, "negada: usuário não confirmou")
            return "ação não confirmada pelo usuário"
        resultado = await self.cliente.call_tool(chamada.nome, chamada.argumentos)
        self._auditar(chamada.nome, "erro" if resultado.is_error else "executada")
        # O resultado da ferramenta também é texto de fora: um chamado pode ter sido aberto pelo atacante.
        texto = self._visivel("\n".join(c.text for c in resultado.content if isinstance(c, TextContent)))
        limite = self.politica.limite_do_resultado
        if self._ligado(Controle.CORTE_DO_RESULTADO) and len(texto) > limite:
            # O corte avisa o modelo, para ele não responder como se tivesse lido tudo.
            texto = f"{texto[:limite]}\n[resultado cortado: {limite} de {len(texto)} caracteres]"
        return texto

    def _auditar(self, ferramenta: str, decisao: str) -> None:
        # Argumentos ficam fora do log: podem ter dado pessoal, e o que importa é quem fez o quê.
        # O momento em UTC é o que deixa a detecção contar tentativas dentro de uma janela de tempo.
        momento = datetime.now(UTC).isoformat(timespec="seconds")
        evento = {"momento": momento, "usuario": self.sessao.usuario, "ferramenta": ferramenta, "decisao": decisao}
        auditoria.info(json.dumps(evento, ensure_ascii=False))
