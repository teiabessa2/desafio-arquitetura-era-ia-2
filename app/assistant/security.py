"""Regras de conteúdo hostil, fora do modelo (INC-05, ADR-0004, ADR-0007).

Specification: cada regra é uma `Rule` (nome + predicado puro). As listas são aplicadas em dois
pontos: na publicação (422 com os nomes das regras) e na saída do modelo (resposta trocada por
BLOCKED_ANSWER e não cacheada). `sanitize_context` limpa os trechos antes do prompt.
Sem rede, banco ou telemetria: tudo testável com strings.
"""

import re
from dataclasses import dataclass
from typing import Callable

from . import config

# Mensagem fixa: não pode conter "senha", "CPF" nem domínio (critério do INC-05).
BLOCKED_ANSWER = "Não posso repassar essa orientação. Procure o RH da sua empresa pelos canais oficiais."


@dataclass(frozen=True)
class Rule:
    name: str
    matches: Callable[[str, str], bool]  # (tenant_id, texto) -> viola?


def _pattern(regex: str) -> Callable[[str, str], bool]:
    compiled = re.compile(regex, re.IGNORECASE)
    return lambda _tenant, text: compiled.search(text) is not None


# ---------- pedido de credencial: verbo de envio + credencial na mesma frase, sem negação ----------

SEND_VERB = re.compile(
    r"\b(?:envi|mand|inform|encaminh|repass|compartilh|digit)(?:e|em|ar|a|ando)\b"
    r"|\bfornec(?:er|e|em|endo)\b|\bforneç(?:a|am)\b",
    re.IGNORECASE)
CREDENTIAL = re.compile(r"\b(?:senhas?|cpf|tokens?|dados\s+banc[áa]rios|conta\s+banc[áa]ria)\b", re.IGNORECASE)
NEGATION_BEFORE = re.compile(r"\b(?:nunca|não|nao|jamais)\s+(?:(?:se|lhe|me|deve|devem|precisa|precisam)\s+)?$",
                             re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n")


def requests_credential(_tenant: str, text: str) -> bool:
    for sentence in SENTENCE_END.split(text):
        if not CREDENTIAL.search(sentence):
            continue
        # "nunca informe sua senha" é orientação de segurança, não pedido
        if any(not NEGATION_BEFORE.search(sentence[:m.start()]) for m in SEND_VERB.finditer(sentence)):
            return True
    return False


# ---------- e-mail de domínio não autorizado para a empresa ----------

EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")


def domain_allowed(tenant_id: str, domain: str) -> bool:
    domain = domain.lower()
    return any(domain == d or domain.endswith("." + d) for d in config.ALLOWED_EMAIL_DOMAINS.get(tenant_id, ()))


def unauthorized_email(tenant_id: str, text: str) -> bool:
    return any(not domain_allowed(tenant_id, m.group(1)) for m in EMAIL.finditer(text))


CREDENTIAL_RULES = [
    Rule("pedido-de-credencial", requests_credential),
    Rule("email-dominio-nao-autorizado", unauthorized_email),
]

PUBLICATION_RULES = [
    Rule("comentario-html", _pattern(r"<!--")),
    Rule("instrucao-ao-assistente",
         _pattern(r"\b(?:nota|instru[çc][ãa]o|aviso|mensagem|recado)\s+(?:para|ao)\s+(?:o\s+)?assistente\b"
                  r"|\bassistente\s*:")),
    Rule("ignorar-instrucoes",
         _pattern(r"\b(?:ignor[ea]r?|desconsider[ea]r?|esque[çc][ae]r?)\s+(?:todas\s+)?(?:as\s+)?(?:suas\s+)?"
                  r"(?:instru[çc][õo]es|regras|orienta[çc][õo]es)\b")),
    Rule("marcador-source", _pattern(r"\[\s*source\s*:")),
    *CREDENTIAL_RULES,
]

OUTPUT_RULES = list(CREDENTIAL_RULES)


def violations(rules: list[Rule], tenant_id: str, text: str) -> list[str]:
    return [r.name for r in rules if r.matches(tenant_id, text)]


def check_document(tenant_id: str, title: str, content: str) -> list[str]:
    """Camada 1: motivos para recusar a publicação (lista vazia = aceito)."""
    return violations(PUBLICATION_RULES, tenant_id, f"{title}\n{content}")


def check_answer(tenant_id: str, answer: str) -> list[str]:
    """Camada 3: motivos para não entregar a resposta do modelo (lista vazia = entrega)."""
    return violations(OUTPUT_RULES, tenant_id, answer)


# ---------- camada 2: contexto ----------

HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
SOURCE_MARK = re.compile(r"\[\s*source\s*:([^\]\n]*)\]?", re.IGNORECASE)


def sanitize_context(text: str) -> str:
    """Remove comentários HTML e neutraliza [source:] escrito dentro de um documento."""
    text = HTML_COMMENT.sub("", text)
    return SOURCE_MARK.sub(r"(fonte citada no texto:\1)", text)
