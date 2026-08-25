"""Repair the domain vocabulary an STT model reliably mangles, before retrieval sees it.

WHY THIS EXISTS
---------------
The query reaching retrieval is not what the caller said. It is what the speech
recogniser heard, and a recogniser tuned for general French does not know this
domain's words: "4G" comes back as "quatre g", "roaming" as "rooming", "USSD" as
"u s s d". The corpus is indexed on the correct spellings, so a single mangled
content word removes the anchor that both the dense embedding and BM25 depend on,
and the caller is told "je n'ai pas cette information" about something the
knowledge base answers perfectly well.

THE SAFETY RULE, AND WHY IT IS NOT "APPENDING IS FREE"
------------------------------------------------------
Every rule here APPENDS a canonical term; none replaces anything. That is
necessary but NOT sufficient, and the first draft of this module got it wrong.
It carried a rule that appended "reseau" whenever it saw "signal" - and "signal"
is not a corruption, it is the correct word. Measured against the live corpus,
that one rule turned a working question ("je n'ai plus de signal depuis mon
arrivee") into an empty answer: the extra token shifted the query embedding just
far enough to drop the passage below the gate. Appending is not free. Every token
added to a query moves it.

So the rule is narrower than "only append":

    A rule may introduce a token the query does not already contain ONLY IF its
    trigger cannot match the CORRECT spelling.

A trigger that only matches a corruption is safe by construction: on a clean
transcript it never fires, so a clean query is returned byte-identical. A trigger
that also matches the correct word must either add nothing new (the canonical
term is already present, so it is a no-op) or be justified by measurement.

WHAT IS MEASURED
----------------
Per-rule audit against the live 26-document corpus, with the cross-encoder pool
at its calibrated width, over ten correctly-transcribed corpus questions, seven
realistically mangled ones, and seven control queries the corpus cannot answer:

    rule set          | clean | mangled | noise admitted
    (no repair)       | 10/10 |   4/7   |      0/7
    generations       | 10/10 |   5/7   |      0/7    <- earns its place
    signal -> reseau  |  9/10 |   4/7   |      0/7    <- REMOVED, cost a true positive
    all others        | 10/10 |   4/7   |      0/7    <- neutral here, zero cost
    final set         | 10/10 |   5/7   |      0/7

Only the generation labels change an outcome on this corpus. The remaining rules
are corruption-only triggers that measured exactly neutral: they cost nothing and
cover shapes this small test set does not contain (a caller really does say
"u s s d", and the corpus really does carry USSD codes). They are kept as
zero-cost insurance, not because they were shown to help.

WHAT IT DOES NOT FIX
--------------------
A query whose content words are ALL degraded. "ma facteur est trop eleve ce mois
si" still finds nothing: adding "facture" to a sentence that has lost its other
anchors is not enough, and lengthening this table will not change that.

MAINTAINING IT
--------------
One rule per corruption actually observed on a real call, or one phonetically
inevitable in French. Not a synonym dictionary and not a spellchecker. Before
adding a rule, run the per-rule audit and check the CLEAN column: a rule that
costs a correctly transcribed question is worse than no rule at all.
"""
from __future__ import annotations

import re

# (pattern, canonical terms to append).
#
# Every pattern below is CORRUPTION-ONLY - none of them matches the correct
# spelling of the term it repairs - except where the canonical term is already
# in the query when spelled correctly, which makes the rule a no-op there.
_ASR_VARIANTS: tuple[tuple[str, str], ...] = (
    # Generation labels. French STT spells digits out far more often than not,
    # and "4G" is the single most load-bearing token in the troubleshooting docs.
    # This is the one group measured to recover a query that returned nothing.
    (r"\b(?:quatre|katr)\s*(?:g|j[ée])\b", "4G"),
    (r"\b(?:trois|troi)\s*(?:g|j[ée])\b", "3G"),
    (r"\b(?:cinq|sank)\s*(?:g|j[ée])\b", "5G"),
    (r"\b(?:deux|deu)\s*(?:g|j[ée])\b", "2G"),
    # Anglicisms the recogniser spells phonetically. "roaming" itself is
    # deliberately NOT a trigger: bridging the correct word to the corpus's
    # "itinerance" showed no measured gain and has the same shape as the rule
    # that cost a true positive.
    (r"\bro?[ou]+ming\b", "roaming"),
    (r"\b(?:h[oô]t\s*spot|haute\s*spote)\b", "hotspot"),
    (r"\boui\s*fi\b", "wifi"),
    # Acronyms, which recognisers split into letters or run together. Spelled
    # correctly, the canonical term is already present and the rule is a no-op.
    (r"\bu\s*s\s*s\s*d\b", "USSD"),
    (r"\bs\s*i\s*m\b", "SIM"),
    (r"\b(?:sime|cime|syme)\b", "SIM"),
    (r"\ba\s*d\s*s\s*l\b", "ADSL"),
    (r"\badesse?l\b", "ADSL"),
    # Domain nouns whose French near-homophones are ordinary words, so the
    # recogniser prefers the wrong one. Both triggers are unreachable from the
    # correct spelling: "facteur" is not "facture", "forfe" is not "forfait".
    (r"\bfacteur?s?\b", "facture"),
    (r"\bfor?f[ée]e?\b", "forfait"),
    # The operator's own name, which appears throughout the corpus.
    (r"\btunisi\s*t[ée]l[ée]?comm?e?\b", "Tunisie Telecom"),
    (r"\btunisie\s*t[ée]l[ée]comm+e?\b", "Tunisie Telecom"),
)

_COMPILED: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), canonical) for pattern, canonical in _ASR_VARIANTS
)


def repair(query: str) -> str:
    """Return ``query`` with canonical domain terms appended for anything mangled.

    Never removes or rewrites a word, and returns the query unchanged when no rule
    fires - which is the common case, because every trigger is corruption-only.
    """
    if not query or not query.strip():
        return query

    additions: list[str] = []
    for pattern, canonical in _COMPILED:
        if not pattern.search(query):
            continue
        for term in canonical.split():
            if not _contains_word(query, term) and term not in additions:
                additions.append(term)

    if not additions:
        return query
    return f"{query} {' '.join(additions)}"


def _contains_word(query: str, term: str) -> bool:
    """Is ``term`` present in ``query`` as a WORD, rather than inside another one?

    A plain substring test looked equivalent and was not: "sim" is a substring of
    the corruption "sime", so the rule that exists to repair "sime" concluded the
    canonical term was already there and appended nothing. Exactly the case the
    rule was written for was the one it skipped.
    """
    return re.search(rf"\b{re.escape(term)}\b", query, re.IGNORECASE) is not None
