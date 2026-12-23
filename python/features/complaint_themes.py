"""Sort Portuguese complaint comments into themes with plain, readable rules.

A comment can have several themes. A comment that matches none is left unsorted and counted.
Rules were written from a 90-comment sample and checked on a separate sample of 100 comments labelled by the AI assistant
(docs/results/complaint_check_labels.csv).
"""

import re
import unicodedata

# "nao" (not) followed within a few words by a receiving or delivering verb.
_NOT = r"\b(?:nao|nada de|sem)\b(?: \w+){0,3}? "

_SWAP = "preto|preta|branco|branca|azul|vermelh[oa]|rosa|prata|amarel[oa]|cinza|dourad[oa]|outro|outra|110|220"

THEMES: dict[str, list[str]] = {
    # Part of the order, or part of the product, did not come.
    "missing_part": [
        r"\b(?:so|somente|apenas)\b(?: \w+){0,4}? (?:veio|vieram|recebi|chegou|chegaram|entreg\w+|enviar\w+|mandar\w+)\b",
        r"\b(?:veio|vieram|recebi|chegou|chegaram|entreg\w+|enviar\w+|mandar\w+)\b(?: \w+){0,3}? (?:so|somente|apenas)\b",
        r"\bfalt(?:a|ou|ando|aram|am)\b", r"\bincompleto", r"\bparcial", r"\bparte d[oa] (?:pedido|compra)",
        r"\b(?:veio|vieram|recebi|chegou) (?:a )?menos\b",
    ],
    # Nothing arrived, or the buyer is still waiting.
    "not_received": [
        _NOT + r"(?:recebi\w*|recebemos|chegou|chegaram|entreg\w+)\b",
        r"\baguard(?:o|ando)\b(?: \w+){0,4}? (?:produto|entrega|mercadoria|pedido|chegada)",
        r"\bonde esta\b", r"\bnada de (?:produto|entrega)",
    ],
    "wrong_or_not_as_shown": [
        r"\berrad[oa]s?\b", r"\bdiferente", r"\btrocad[oa]\b", r"\bfals(?:o|a|ificad\w+)\b",
        r"\b(?:outro|outra) (?:produto|modelo|cor|marca|tamanho)", r"\bveio outr[oa]\b", r"\bnao (?:e|eh) original",
        r"\bnao (?:condiz|corresponde)", r"\bpropaganda enganosa",
        # "I ordered black and got silver": a colour or voltage named after what arrived.
        r"\b(?:veio|vieram|chegou|recebi|mandaram|entregaram|entregue)\b(?: \w+){0,4}? (?:" + _SWAP + r")\b",
        r"\bnao (?:e|era) (?:o |a )?(?:original|que|mesm[oa])", r"\bnao (?:veio|foi) (?:como|o que)",
        r"\bpirat", r"\bvoltagem (?:errada|110|220)", r"\bnao serve\b",
    ],
    "damaged_or_poor_quality": [
        r"\bquebrad", r"\bquebrou", r"\bdefeito", r"\bdanificad", r"\bavaria", r"\bamassad", r"\brasgad",
        r"\btrincad", r"\bestragad", r"\bvazad", r"\bviolad", r"\bnao (?:esta )?funcion", r"\bnao liga\b",
        r"\bqualidade (?:\w+ )?(?:ruim|pessima|baixa|inferior)", r"\b(?:pessima|baixa|ma) qualidade",
        r"\bmuito (?:ruim|frac[oa]|fragil)",
    ],
    "slow_or_late": [
        r"\bdemor", r"\batras", r"\b(?:fora|depois|alem) d[oa] (?:prazo|data)", r"\bprazo\b(?: \w+){0,4}? (?:passou|venceu|expirou|esgot\w+)",
        r"\bpassou (?:o |do )?prazo",
    ],
    "no_help_or_refund": [
        r"\b(?:sem|nenhum\w*) (?:resposta|retorno|satisfacao|solucao|contato)", r"\bninguem\b",
        r"\bnao (?:\w+ ){0,3}?(?:respond\w+|retorn\w+|resolv\w+)", r"\bestorn", r"\breembols", r"\bdevolv\w+ (?:o |meu )?dinheiro",
        r"\bdinheiro de volta", r"\bcancel", r"\bnao consigo (?:contato|falar|contat\w+)",
    ],
}
_COMPILED = {name: [re.compile(p) for p in patterns] for name, patterns in THEMES.items()}


def normalize(text: str) -> str:
    """Lower case, no accents, single spaces, no punctuation."""
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def themes(comment: str) -> set[str]:
    clean = normalize(comment)
    found = {name for name, patterns in _COMPILED.items() if any(p.search(clean) for p in patterns)}
    # "I only received one of two" is a partial delivery, not a parcel that never came.
    if "missing_part" in found:
        found.discard("not_received")
    return found
