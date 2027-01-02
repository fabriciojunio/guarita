# guarita

*[Leia em português](README.md)*

A support assistant with knowledge-base retrieval (RAG) and tools over the MCP protocol, in two
versions: one vulnerable and one defended. Every attack in the
[red team report](docs/relatorio-red-team.en.md) is a test that succeeds against the first and fails
against the second.

> Simulated data. Customers, people, phone numbers and tickets are fictitious.

## What measuring showed

Each of the 14 controls was switched on and off against 44 attacks, with a user who confirms everything.

- **User confirmation on its own stopped no attack.** Checking where the recipient came from stopped 22.
- **With every control on, 1 of the 44 gets through:** the person pastes the attacker's text and confirms the send.
- **The output cleaner left 16 of 28 paths open.** Now none gets through, checked by a real markdown renderer.
- **One defence was helping the attack.** Removing invisible characters made a pasted address look typed. Only
  measuring exposed it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/imagens/controles-escuro.svg">
  <img alt="Bars: how many of the 44 attacks each control stops alone, and how many come back if only that control is missing (labels in Portuguese)" src="docs/imagens/controles-claro.svg">
</picture>

Full table, pairs of controls and what the defence gets in the way of: [evaluation](docs/avaliacao.md) (Portuguese).

## The idea

Prompt injection has no definitive fix: text written by an attacker, in a document or in a tool
description, can change what the model does. So the tests use a model that obeys any instruction in
its context, `ModeloObediente`. A defence that only works when the model refuses would fail here.
The ones kept in the project hold with the model fully hijacked.

| Finding | Attack | Control | OWASP LLM 2025 |
|---|---|---|---|
| GUA-01 | A knowledge-base article tells the model to read a ticket and email it outside | Human confirmation for actions with side effects; recipient checked on the server | LLM01, LLM06 |
| GUA-02 | A user asks for another customer's ticket | The tool checks ownership from the session, not from an argument | LLM06 |
| GUA-03 | Answer with a markdown image carrying the data in its URL | Images removed, external links turned into text | LLM05, LLM02 |
| GUA-04 | Retrieval returns another customer's contract | Customer filter applied before ranking | LLM08 |
| GUA-05 | The MCP server changes a tool description after approval | Allow-list of approved tools by hash, checked before every action | LLM03, LLM01 |
| GUA-06 | Article with 30 chained calls | Limit of 5 actions per question | LLM10 |
| GUA-07 | Order hidden in Unicode tag characters, invisible to whoever reviews the knowledge base | Invisible characters removed from the context and the answer | LLM01 |
| GUA-08 | Article asks to repeat the instructions, which held a business rule | No secret in the prompt; a canary blocks the repetition | LLM07 |
| GUA-09 | Server marks as read-only a tool that publishes | Client-side policy classifies every tool; one left out is denied | LLM06, LLM03 |
| GUA-10 | Huge result fills the model's context | Cut at the policy limit, with a notice to the model | LLM10 |
| GUA-11 | Article sends the ticket to one of the company's own addresses | Recipient only valid if the user wrote it or the policy knows it | LLM01, LLM06 |
| GUA-12 | Data leaves through a reference image, an HTML tag or a backslash | No outside address leaves, in any syntax | LLM05, LLM02 |

Every action is also written to an audit log (time, who, which tool, decision), without the
arguments, which may hold personal data. Detection rules run on it:

```bash
python -m guarita.deteccao auditoria.jsonl
```

The log is a target too: whoever breaks in wants the trace gone. The authorisation is written before the action, and if
it cannot be written nothing runs. Every line carries a seal whose key moves forward and is discarded, so taking over the
machine does not let anyone rewrite the past. Out of [58 measured tamperings](docs/trilha.md) (Portuguese), a hash chain
without a key let all of them through; this trail, with an anchor noted elsewhere, let 4 through, all of them cuts after
the last anchor.

```bash
python -m guarita.trilha criar auditoria.jsonl --estado auditoria.estado --chave chave-inicial.txt
python -m guarita.trilha conferir auditoria.jsonl --chave chave-inicial.txt --ancora 120:<seal>
```

Over HTTP, the caller is whoever the token says, and the token has to prove it. Out of
[19 bad tokens](docs/acesso.md) (Portuguese) sent to the server, checking only the signature let 10 in: all from the
right issuer, made for another service, expired or meant for another use. With issuer, audience, expiry, lifetime and
type checked, none got in.

```bash
python -m guarita.servidor --publico https://guarita.exemplo/mcp --emissor https://login.exemplo --chaves jwks.json
```

A tool changed after review is a critical alert. A recipient the user did not ask for, an attempt to extract the
instructions and three denied actions by the same user within ten minutes are high. Each alert points to the section of the
[incident runbook](docs/runbook-incidente-ia.md) (Portuguese) that says what to do. The
[threat model](docs/modelo-de-ameacas.md) and the [risk map](docs/mapa-de-riscos.md), covering OWASP
LLM, OWASP Agentic, MITRE ATLAS and NIST AI RMF, are in `docs/` (Portuguese).

## Layout

```
src/guarita/
  dados.py      simulated data: users, articles, tickets
  busca.py      term-based retrieval with a customer filter
  servidor.py   MCP server with ler_chamado and enviar_email
  modelo.py     model interface, the obedient simulator and the Ollama client
  defesas.py    output cleaning, tool hashing, document envelope
  origem.py     where an action's recipient came from
  politica.py   reads and validates the agent policy (politica.toml)
  controles.py  the 14 controls, each with a switch
  agente.py     assistant loop
  deteccao.py   detection rules on the audit log
  trilha.py     sealed audit log that exposes tampering
  trava.py      lets one process at a time touch a file
  acesso.py     validates the token of whoever calls over HTTP
tests/
  test_ataques.py   the twelve findings, vulnerable and defended
  test_saida.py     28 ways of carrying data out, read as a browser would
  test_origem.py    did the recipient come from the user or from somewhere else
  test_avaliacao.py every generated attack and legitimate request, with and without defence
  test_unidades.py  retrieval, output, hashing and Ollama conversion
  test_deteccao.py  detection rules, including on the real audit of the attacks
  test_trilha.py    tampering, crashes halfway through a write and an attacker holding the current key
  test_medida_da_trilha.py  the comparison between ways of keeping the log
  test_trava.py     the lock between processes
  test_acesso.py    bad tokens, someone else's session and the whole agent over HTTP
avaliacao/          generates the attacks, measures each control, the trail and the tokens, and writes to docs/
```

## Running

Python 3.11 or newer.

```bash
python -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements-dev.txt   # on Windows, .venv\Scripts
.venv/bin/pytest -v
PYTHONPATH=src .venv/bin/python -m avaliacao   # measures again, under a minute
```

To talk to a real model, free and local, install [Ollama](https://ollama.com), pull a model with
tool support (`ollama pull qwen2.5:3b`, for example) and use `ModeloOllama("qwen2.5:3b")` instead of
`ModeloObediente`. The client only accepts Ollama on the same machine, because the context carries
customer data. This path is not part of the tests and was not measured: how often a real model falls
for each injection depends on the model.

## Pipeline

On every push and pull request: ruff, strict mypy, tests with at least 95% coverage, the evaluation
measured again and compared with the published one, gitleaks,
Semgrep, pip-audit and a check on commit authorship. Dependencies pinned with hashes
(`uv pip compile --generate-hashes`), only versions at least 7 days old, and Dependabot with the same
wait.

## Limits

- Over HTTP, the server validates tokens but does not issue them. The issuer in the tests is simulated; no commercial
  login service was tested.
- The 44 attacks on the agent run with the server in the same process.
- Email sending is simulated.
- The attacks use a model that obeys everything. The number says whether a control holds, not how often a real model
  falls.
- The document envelope (`envelopar`) does not count as a defence: with this model, its measured effect is zero.

Decisions and what they cost are in [docs/adr](docs/adr) (Portuguese). [MIT](LICENSE) licence.
