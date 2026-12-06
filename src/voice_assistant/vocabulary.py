"""Personal vocabulary: fix how names and jargon are written after transcription.

Works with every engine (Parakeet can't be primed with a prompt the way
Whisper can). A run of 1–4 words is compared with each vocabulary term after
removing case, spaces and punctuation, so "lang graph", "Lang-Graph" and
"M C P" become "LangGraph" and "MCP". A single word may also be a close
mis-hearing of a longer term ("Olama" → "Ollama"); runs of several words must
match exactly, because several real words ("a long chain of events") can't be
told apart from a mis-heard name ("LangChain"). Short terms always need an
exact match, so common words are never rewritten into acronyms.

For mis-hearings that look like ordinary words, list them as aliases after a
colon — they are then replaced exactly: ``"LangGraph: land graph, long graph"``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

MAX_WINDOW_WORDS = 4
MIN_FUZZY_LEN = 5  # shorter terms (MCP, AI, Vinay?) need an exact match

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9']*")


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


class VocabularyCorrector:
    def __init__(self, terms: Iterable[str], threshold: float = 0.85):
        self.threshold = threshold
        self.terms: dict[str, str] = {}  # key -> spelling, fuzzy-matched
        self.aliases: dict[str, str] = {}  # key -> spelling, exact only
        for entry in terms:
            term, _, alias_list = entry.partition(":")
            term = term.strip()
            if not _key(term):
                continue
            self.terms[_key(term)] = term
            for alias in alias_list.split(","):
                if _key(alias):
                    self.aliases[_key(alias)] = term
        self._max_words = MAX_WINDOW_WORDS

    def __bool__(self) -> bool:
        return bool(self.terms)

    def _score(self, key: str, term_key: str, fuzzy: bool) -> float:
        if key == term_key:
            return 1.0
        if not fuzzy or len(term_key) < MIN_FUZZY_LEN or self.threshold >= 1.0:
            return 0.0
        if abs(len(key) - len(term_key)) > max(2, len(term_key) // 4):
            return 0.0
        if key[0] != term_key[0]:  # mis-hearings keep the first sound
            return 0.0
        return SequenceMatcher(None, key, term_key).ratio()

    def _best(self, key: str, fuzzy: bool) -> tuple[float, str | None]:
        if key in self.aliases:
            return 1.0, self.aliases[key]
        best, best_term = 0.0, None
        for term_key, term in self.terms.items():
            if key == term_key + "s":  # keep plurals: "parakeets" → "Parakeets"
                return 1.0, term + "s"
            score = self._score(key, term_key, fuzzy)
            if score > best:
                best, best_term = score, term
        if best >= self.threshold:
            return best, best_term
        return 0.0, None

    def correct(self, text: str) -> str:
        if not self.terms or not text:
            return text
        words = list(_WORD.finditer(text))
        out: list[str] = []
        pos = 0
        i = 0
        while i < len(words):
            choice: tuple[float, int, str] | None = None
            for n in range(1, self._max_words + 1):
                if i + n > len(words):
                    break
                # Only join words separated by spaces/hyphens, not across punctuation.
                gap = text[words[i + n - 2].end() : words[i + n - 1].start()] if n > 1 else ""
                if n > 1 and gap.strip(" -"):
                    break
                span = text[words[i].start() : words[i + n - 1].end()]
                score, term = self._best(_key(span), fuzzy=n == 1)
                if term and (choice is None or (score, n) > (choice[0], choice[1])):
                    choice = (score, n, term)
            if choice:
                _, n, term = choice
                out.append(text[pos : words[i].start()])
                out.append(term)
                pos = words[i + n - 1].end()
                i += n
            else:
                i += 1
        out.append(text[pos:])
        return "".join(out)
