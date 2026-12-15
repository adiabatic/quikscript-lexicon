"""The convention checks of the book build (docs/books.md#the-convention-checks): each compares what a file's words were written from, or a fix-up row, with a convention of books/README.md or with the lexicon, and an exceptions.tsv row records a deliberate departure from one (docs/fixups.md#exceptionstsv).

A check about a place in the text reads the pieces of a converted file and the markup around them. A check about a fix-up rule reads the rows of a tier. Both return `Finding`s, and `waived()` takes out the ones an exception names.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from qslex.books.decisions import excerpt, folded_from, letter_names
from qslex.books.markup import markup
from qslex.converter import JOIN
from qslex.csur import NAME_OF
from qslex.fixups import Fixups, Kind, Rule, phrase_pattern
from qslex.latin2qs import (
    UNRESOLVED,
    CompiledFixups,
    Options,
    Piece,
    Run,
    Status,
    Transliteration,
    Transliterator,
)

INITIALISM = "initialism"
WIDE_RESPELLING = "wide-respelling"
FOREIGN = "foreign"
FOLDED = "folded"
NOTE_LEXICON = "note-lexicon"
HOMOPHONE = "homophone"

# The checks, by id, in the order the build reports them: True for a check about a place in the text, whose exceptions can have a phrase, and False for a check about a fix-up rule, whose exceptions have none. `qslex.fixups.load_fixups()` takes this as `checks`.
CHECKS: Mapping[str, bool] = MappingProxyType(
    {
        INITIALISM: True,
        FOREIGN: True,
        FOLDED: True,
        WIDE_RESPELLING: False,
        NOTE_LEXICON: False,
        HOMOPHONE: False,
    }
)

# What each check fails on, as the heading of its report says it.
FAILS_ON: Mapping[str, str] = MappingProxyType(
    {
        INITIALISM: (
            "an initialism that Standard Ebooks marks z3998:initialism is not "
            "written by the convention of books/README.md: from a fix-up row, "
            "with one Quikscript letter for each of its letters, the source's "
            "periods, and one namer dot, before its first letter"
        ),
        FOREIGN: (
            "a word in an element of another language, which the book converts, "
            "is written from the English lexicon or from a row of the collection "
            "tier or the book tier, and no row of its story's tier decides it"
        ),
        FOLDED: (
            "a word with an accent is written, or made a name or a title, "
            "through accent folding, by a fix-up row whose key has no accent"
        ),
        WIDE_RESPELLING: (
            "a respelling or a reading of the collection tier or the book tier "
            "has no phrase, so it decides every occurrence of its word in every "
            "story that is added later"
        ),
        NOTE_LEXICON: (
            "a note cites the lexicon for a word the lexicon lacks, or for an "
            "IPA the lexicon does not give that word"
        ),
        HOMOPHONE: (
            "a pronunciation row has the IPA of a lexicon word, apart from the "
            "stress marks, and another spelling"
        ),
    }
)

INITIALISM_TYPE = "z3998:initialism"

# The kinds of rule that decide how a piece is spelled.
SPELLING_KINDS = frozenset(
    {
        Kind.PRONUNCIATION,
        Kind.ALIAS,
        Kind.SPELLING,
        Kind.CLITIC,
        Kind.RESPELLING,
        Kind.READING,
    }
)
WORD_KINDS = frozenset({Kind.PRONUNCIATION, Kind.ALIAS, Kind.SPELLING, Kind.CLITIC})
# The kinds of rule that a word looked up by its folded key can take: the rows that spell it, and the rows that make it a name or a title, which the converter finds by the same key.
FOLDED_KINDS = WORD_KINDS | {Kind.NAME, Kind.TITLE}
CONTEXTUAL = frozenset({Kind.RESPELLING, Kind.READING})

# The options under which a row's spelling is its `qs` column, which is the column a pronunciation row's spelling is compared in.
PLAIN = Options(x_letters=False, contractions=False)

STRESS = str.maketrans("", "", "ˈˌ")

# A word in a note: letters, with hyphens and apostrophes inside it.
WORD = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
# Characters that an IPA string of the lexicon can have and an English word cannot. A token of a note with one of them is read as an IPA string.
IPA_ONLY = frozenset("ˈˌːəɪʊɔɑæɒʌɜθðʃʒŋɡⱭƏ")
PUNCTUATION = ",;.()“”‘"
# The ways a note cites the lexicon for a word (`cited()`).
THE_LEXICONS = re.compile(r"the lexicon’s (\S.*)")
AS_IT_WRITES = re.compile(r"as (?:the lexicon|it) (?:spells|writes) (\S.*)")
AS_THE_LEXICON_HAS = re.compile(
    r"(?:^|[\s(“])((?:[^\s;,()]+ \+ )*[^\s;,()]+),? as the lexicon "
    r"(?:has|spells|writes) (?:it|them)(?: \(([^)]*)\))?"
)
AS_IS = re.compile(rf"\bas ({WORD.pattern}) is\b")
PRONOUNS = frozenset({"it", "them"})


@dataclass(frozen=True)
class Finding:
    """One failure of a check.

    - `check`: the check's id.
    - `file` and `line`: the upstream file, or the template, and the line the word is on, for a check about a place in the text; the fix-up file and the row's line, for a check about a rule.
    - `word`: the key an exception names to waive the finding: the word or the initialism as written, in lowercase and with a straight apostrophe, or the rule's word.
    - `message`: what is wrong, as the report writes it after the place.
    - `text`, `start` and `end`: for a place in the text, the analysis copy of its run and the word's span in it, which an exception's phrase is matched against.
    - `rule`: for a check about a rule, the rule.
    """

    check: str
    file: str
    line: int
    word: str
    message: str
    text: str = field(default="", repr=False)
    start: int = 0
    end: int = 0
    rule: Rule | None = None

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.message}"


class Place(NamedTuple):
    """What the markup says of one offset of a document.

    - `language`: the `xml:lang`, or `lang` without it, of the nearest element around the offset that has one, in lowercase, or "" when none has.
    - `initialism`: the offset of the start tag of the nearest element around the offset whose `epub:type` includes z3998:initialism, or -1 when it is in none. Two offsets with one value are in one such element.
    """

    language: str
    initialism: int


def places(text: str) -> Callable[[int], Place]:
    """A function from an offset of the document `text` to its `Place`. The tags are read as the build's edits read them (`qslex.books.markup.markup`), and an element ends at its end tag."""
    offsets = [0]
    states = [Place("", -1)]
    stack = [Place("", -1)]
    for tag in markup(text):
        if not tag.name or tag.empty:
            continue
        if tag.closing:
            if len(stack) > 1:
                stack.pop()
        else:
            language = tag.attributes.get("xml:lang", tag.attributes.get("lang"))
            types = tag.attributes.get("epub:type", "").split()
            outer = stack[-1]
            stack.append(
                Place(
                    outer.language if language is None else language.strip().casefold(),
                    tag.start if INITIALISM_TYPE in types else outer.initialism,
                )
            )
        offsets.append(tag.end)
        states.append(stack[-1])

    def at(offset: int) -> Place:
        return states[bisect.bisect_right(offsets, offset) - 1]

    return at


def foreign(language: str) -> bool:
    """Whether the language tag `language` names a language other than English: it is not empty, and its primary subtag, which ends at a hyphen or an underscore, is not en."""
    return bool(language) and re.split(r"[-_]", language, maxsplit=1)[0] != "en"


def _key(text: str) -> str:
    return " ".join(text.split()).lower().replace("’", "'")


def _written(piece: Piece) -> str:
    return ("dot " if piece.dot else "") + letter_names(piece.spelling)


def text_findings(
    transliterator: Transliterator,
    fixups: CompiledFixups,
    result: Transliteration,
    lines: Callable[[int], int],
    file: str,
    wide: Callable[[Rule], bool],
) -> list[Finding]:
    """The findings of the checks about a place in the text, for one converted file, in the order of the text: `result` is the file as `transliterator` converted it with `fixups`, `lines` maps a line of the converted text to the line of the upstream file `file`, and `wide` says whether a rule is of the collection or book tier.

    - `INITIALISM`: the pieces of an element whose `epub:type` includes z3998:initialism, when all of them are written in Quikscript or copied. It passes when each piece with a letter is spelled by a fix-up rule, what was written has one Quikscript letter where the source has a letter and the source's own character everywhere else, and the first piece with a letter has the namer dot and no other has.
    - `FOREIGN`: a matched piece inside an element of a language other than English, which is there only when the book converts the language. It passes when a rule of the file's story tier that decides a spelling is among its rules.
    - `FOLDED`: a matched piece whose key as written has an accent and was looked up by its folded form (`qslex.books.decisions.folded_from()`), when a pronunciation, alias, spelling or clitic rule decided it, or a names.tsv or titles.tsv rule decided its namer dot.
    """
    at = places(result.source)
    found: list[Finding] = []
    for run in result.runs:
        elements: dict[int, list[int]] = {}
        for i, piece in enumerate(run.pieces):
            place = at(piece.start)
            if place.initialism >= 0:
                elements.setdefault(place.initialism, []).append(i)
            if piece.status is not Status.MATCHED or not piece.spelling:
                continue
            token = run.doc[i]
            span = (token.idx, token.idx + len(token.text))
            line = lines(piece.line)
            if foreign(place.language):
                spelled = [r for r in piece.fixups if r.kind in SPELLING_KINDS]
                if not any(not wide(rule) for rule in spelled):
                    source = (
                        "from " + ", ".join(sorted({r.location for r in spelled}))
                        if spelled
                        else "from the English lexicon"
                    )
                    found.append(
                        Finding(
                            FOREIGN,
                            file,
                            line,
                            _key(piece.text),
                            f"“{piece.text}” in “{excerpt(run, i)}”, in an element "
                            f"in {place.language}, is written {_written(piece)} "
                            f"{source}",
                            run.analysis,
                            *span,
                        )
                    )
            folded = folded_from(transliterator, fixups, piece, token)
            if folded is not None:
                rules = [r for r in piece.fixups if r.kind in FOLDED_KINDS]
                if rules:
                    found.append(
                        Finding(
                            FOLDED,
                            file,
                            line,
                            _key(piece.text),
                            f"“{piece.text}” in “{excerpt(run, i)}” is written "
                            f"{_written(piece)} from "
                            f"{', '.join(sorted({r.location for r in rules}))}, "
                            f"which it reached by its folded key “{folded}”",
                            run.analysis,
                            *span,
                        )
                    )
        for indices in elements.values():
            finding = _initialism(run, indices, lines, file)
            if finding is not None:
                found.append(finding)
    return found


def _initialism(
    run: Run, indices: Sequence[int], lines: Callable[[int], int], file: str
) -> Finding | None:
    """The finding for the pieces `indices` of `run`, which are the pieces of one element marked as an initialism, or None when it is written by the convention, or when a piece of it is kept in Latin letters or unresolved, which the build reports as such."""
    pieces = [run.pieces[i] for i in indices]
    if any(p.status is Status.KEPT or p.status in UNRESOLVED for p in pieces):
        return None
    words = [p for p in pieces if p.status is Status.MATCHED]
    if not words:
        return None
    last = len(pieces) - 1
    source = "".join(
        p.text + (p.after if k < last else "") for k, p in enumerate(pieces)
    )
    written = "".join(
        p.spelling + (p.after if k < last else "") for k, p in enumerate(pieces)
    )
    wrong: list[str] = []
    if any(not any(r.kind in SPELLING_KINDS for r in p.fixups) for p in words):
        wrong.append(
            "no fix-up row spells it, so its letters are written as the "
            "converter writes them and not as the first letters of its words"
        )
    letters = sum(c.isalpha() for c in source)
    shaped = len(written) == len(source) and all(
        ord(w) in NAME_OF if s.isalpha() else w == s
        for s, w in zip(source, written, strict=True)
    )
    if not shaped:
        marks = "".join(c for c in source if not c.isalpha() and not c.isspace())
        wrong.append(
            f"it has {sum(ord(c) in NAME_OF for c in written)} Quikscript letters "
            f"where the source has {letters} letters"
            + (f" and “{marks}”" if marks else "")
        )
    dots = [bool(p.dot) for p in words]
    if dots != [True] + [False] * (len(words) - 1):
        count = sum(dots)
        wrong.append(
            "it has no namer dot"
            if not count
            else f"it has {count} namer dots"
            if count > 1
            else "its namer dot is not before its first letter"
        )
    if not wrong:
        return None
    first, final = run.doc[indices[0]], run.doc[indices[-1]]
    shown = ("dot " if words[0].dot else "") + letter_names(written)
    return Finding(
        INITIALISM,
        file,
        lines(pieces[0].line),
        _key(source),
        f"“{' '.join(source.split())}” in “{excerpt(run, indices[0])}” is written "
        f"{shown}: {'; '.join(wrong)}",
        run.analysis,
        first.idx,
        final.idx + len(final.text),
    )


class Lexicon:
    """What the checks about a rule read from a transliterator's lexicon, through its public API. The index of the lexicon's words by IPA is made on first use, because it reads every row."""

    def __init__(self, transliterator: Transliterator) -> None:
        self.transliterator = transliterator
        self.by_sound: dict[str, dict[str, set[str]]] | None = None

    def has(self, word: str) -> bool:
        """Whether the lexicon spells the lookup key `word`."""
        return self.transliterator.rows(word) is not None

    def spellings(self, word: str) -> tuple[str, ...]:
        """The distinct spellings of the word's rows in the `qs` column."""
        rows = self.transliterator.rows(word) or []
        return tuple(dict.fromkeys(s for row in rows for s in row["qs"].split(JOIN)))

    def ipas(self, word: str) -> frozenset[str]:
        """The IPA of each lexicon entry of the word."""
        return frozenset(
            found.ipa
            for spelling in self.spellings(word)
            for found in self.transliterator.pronunciations(word, spelling, PLAIN)
        )

    def said(self, ipa: str) -> Mapping[str, Collection[str]]:
        """The lexicon words with the IPA `ipa`, compared without stress marks, each with its spellings for that IPA in the `qs` column."""
        if self.by_sound is None:
            index: dict[str, dict[str, set[str]]] = {}
            for word in self.transliterator.rows_of:
                for spelling in self.spellings(word):
                    for found in self.transliterator.pronunciations(
                        word, spelling, PLAIN
                    ):
                        index.setdefault(found.ipa.translate(STRESS), {}).setdefault(
                            word, set()
                        ).add(spelling)
            self.by_sound = index
        return self.by_sound.get(ipa.translate(STRESS), {})


def _clean(token: str) -> str:
    return token.strip(PUNCTUATION)


def _is_ipa(token: str) -> bool:
    return not IPA_ONLY.isdisjoint(token)


def _item(lexicon: Lexicon, tokens: Sequence[str]) -> tuple[str, str, int]:
    """The word at the start of the tokens `tokens` of a note, the IPA string after it or "", and the number of tokens the two take. The word is the longest run of words from the first token that is a lexicon entry, such as the two of “de facto”, and otherwise the first token. The word is "" when the first token is not a word."""
    words: list[str] = []
    for token in tokens:
        if not WORD.fullmatch(_clean(token)):
            break
        words.append(_clean(token))
        if token != _clean(token):
            break
    if not words:
        return "", "", 0
    count = 1
    for length in range(len(words), 1, -1):
        if lexicon.has(_key(" ".join(words[:length]))):
            count = length
            break
    after = tokens[count] if count < len(tokens) else ""
    ipa = _clean(after) if _is_ipa(after) else ""
    return " ".join(words[:count]), ipa, count + bool(ipa)


def cited(lexicon: Lexicon, note: str) -> list[tuple[str, str]]:
    """The words a note cites the lexicon for, each with the IPA the note gives for it, or "". A note cites the lexicon in these forms:

    - “the lexicon’s X”, with an IPA string after X or not: “the lexicon’s alfred ˈælfrɪd”.
    - “as the lexicon spells X” and “as it writes X”, with “spells” or “writes”, for one word or for several joined with commas and “and”, each with an IPA string after it or not: “as the lexicon spells restaurant ˈrestərɒnt and Rouen ˈruːɒn”. “it” and “them” in place of X cite nothing.
    - “X as the lexicon has it”, with “has”, “spells” or “writes” and “it” or “them”, for one word or for several joined with “ + ”, with the IPA of each in parentheses after it or not: “end + notes as the lexicon has them (end, nəʊts)”. An affix written with a hyphen, such as un-, is not a word.
    - “as X is”.

    X is the longest run of words there that is a lexicon entry, such as “de facto”, and otherwise one word. A token is read as an IPA string when it has a character that the lexicon's IPA has and an English word has not, such as ˈ or ə.
    """
    found: list[tuple[str, str]] = []
    for match in THE_LEXICONS.finditer(note):
        word, ipa, _ = _item(lexicon, match.group(1).split(" "))
        if word:
            found.append((word, ipa))
    for match in AS_IT_WRITES.finditer(note):
        tokens = match.group(1).split(" ")
        position = 0
        while position < len(tokens):
            word, ipa, taken = _item(lexicon, tokens[position:])
            if not word or _key(word) in PRONOUNS:
                break
            found.append((word, ipa))
            last = tokens[position + taken - 1]
            position += taken
            if position < len(tokens) and tokens[position] == "and":
                position += 1
            elif not last.endswith(","):
                break
    for match in AS_THE_LEXICON_HAS.finditer(note):
        words = [w for w in match.group(1).split(" + ") if WORD.fullmatch(w)]
        given = [_clean(g) for g in (match.group(2) or "").split(", ")]
        paired = len(given) == len(words)
        found.extend(
            (word, given[k] if paired and _is_ipa(given[k]) else "")
            for k, word in enumerate(words)
        )
    found.extend((match.group(1), "") for match in AS_IS.finditer(note))
    return found


def rule_findings(
    lexicon: Lexicon,
    fixups: Fixups,
    rules: Iterable[Rule],
    wide: Callable[[Rule], bool],
) -> list[Finding]:
    """The findings of the checks about a fix-up rule, for the rules `rules` of `fixups`, in their order. `wide` says whether a rule is of the collection or book tier.

    - `WIDE_RESPELLING`: a respelling or a reading of the collection or book tier with an empty phrase.
    - `NOTE_LEXICON`: a rule whose note cites the lexicon (`cited()`) for a word the lexicon lacks, or with an IPA that no lexicon entry of the word has.
    - `HOMOPHONE`: a pronunciation rule whose IPA, without its stress marks, is that of a lexicon word, when no lexicon word with that IPA has the rule's spelling in the `qs` column.
    """
    found: list[Finding] = []
    for rule in rules:
        if rule.kind is Kind.EXCEPTION:
            continue

        def add(check: str, message: str, rule: Rule = rule) -> None:
            found.append(
                Finding(check, rule.source, rule.line, rule.word, message, rule=rule)
            )

        if rule.kind in CONTEXTUAL and wide(rule) and not rule.phrase:
            add(
                WIDE_RESPELLING,
                f"{rule.describe()} has no phrase, so it decides every "
                f"“{rule.word}” of every story",
            )
        for word, ipa in cited(lexicon, rule.fields.get("note", "")):
            key = _key(word)
            if not lexicon.has(key):
                add(
                    NOTE_LEXICON,
                    f"the note of {rule.describe()} cites the lexicon for “{word}”, "
                    f"which the lexicon lacks",
                )
            elif ipa and ipa not in lexicon.ipas(key):
                add(
                    NOTE_LEXICON,
                    f"the note of {rule.describe()} gives the lexicon’s “{word}” as "
                    f"{ipa}, and the lexicon has {', '.join(sorted(lexicon.ipas(key)))}",
                )
        if rule.kind is Kind.PRONUNCIATION:
            spelling = fixups.spellings[rule].qs
            same = lexicon.said(rule.fields["ipa"])
            if same and not any(spelling in spellings for spellings in same.values()):
                others = "; ".join(
                    f"{word} {', '.join(letter_names(s) for s in sorted(spellings))}"
                    for word, spellings in sorted(same.items())
                )
                add(
                    HOMOPHONE,
                    f"{rule.describe()} {rule.fields['ipa']} is spelled "
                    f"{letter_names(spelling)}, and the lexicon spells the same "
                    f"sounds another way: {others}",
                )
    return found


# The fewest letters that a lexicon word has, or shares with a row's word, for `root_spellings()` to compare the two.
ROOT_LETTERS = 4


def _shared(a: str, b: str) -> int:
    """The number of characters that `a` and `b` have in common at their start."""
    count = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        count += 1
    return count


def root_spellings(
    lexicon: Lexicon, fixups: Fixups, rules: Iterable[Rule]
) -> list[tuple[Rule, str]]:
    """The pronunciation rules of `rules` that spell a part of their word another way than the lexicon spells that part, each with a sentence that says so. The reach report prints these as advice (docs/books.md#the-reach-report): it is not a check, because a row usually differs from the lexicon word for a reason, such as another stress or one of Read's terminal rules.

    A rule's word is compared at its start, and in the same way at its end, with one or more lexicon words: the lexicon words in its note that share their first `ROOT_LETTERS` letters or more with it, or when the note names none, the longest lexicon word of that many letters or more that it begins with. With n the number of letters of the lexicon word after the letters the two share, the rule is listed when its spelling and each `qs` spelling of the lexicon word share fewer Quikscript letters at their start than that spelling has, less n.
    """
    found: list[tuple[Rule, str]] = []
    for rule in rules:
        if rule.kind is not Kind.PRONUNCIATION:
            continue
        word, spelling = rule.word, fixups.spellings[rule].qs
        noted = [
            key
            for key in dict.fromkeys(_key(w) for w in WORD.findall(rule.fields["note"]))
            if key != word and len(key) >= ROOT_LETTERS and lexicon.has(key)
        ]
        for side, turned in (("begins", False), ("ends", True)):

            def turn(text: str, turned: bool = turned) -> str:
                return text[::-1] if turned else text

            candidates = [
                w for w in noted if _shared(turn(w), turn(word)) >= ROOT_LETTERS
            ]
            if not candidates:
                for length in range(len(word) - 1, ROOT_LETTERS - 1, -1):
                    part = turn(turn(word)[:length])
                    if lexicon.has(part):
                        candidates = [part]
                        break
            for other in candidates:
                rest = len(other) - _shared(turn(other), turn(word))
                spellings = lexicon.spellings(other)
                if spellings and all(
                    _shared(turn(s), turn(spelling)) < len(s) - rest for s in spellings
                ):
                    part = (
                        f"its word {side} with the lexicon’s “{other}”"
                        if rest == 0
                        else f"it {side} as the lexicon’s “{other}” does"
                    )
                    found.append(
                        (
                            rule,
                            f"{rule.describe()} {rule.fields['ipa']} is spelled "
                            f"{letter_names(spelling)}, and {part}, which is "
                            f"spelled {', '.join(letter_names(s) for s in spellings)}",
                        )
                    )
    return found


def _inside(start: int, end: int, pattern: re.Pattern[str], text: str) -> bool:
    """Whether `text[start:end]` lies inside an occurrence of `pattern` in `text`. Occurrences can overlap, as a respelling's can."""
    position = 0
    while (match := pattern.search(text, position)) is not None:
        if match.start() <= start and end <= match.end():
            return True
        position = match.start() + 1
    return False


def waives(exception: Rule, finding: Finding) -> bool:
    """Whether the exceptions.tsv rule `exception` waives `finding`: it names the finding's check and word, and for a place in the text its phrase is empty or has an occurrence in the place's run that the word lies inside, and for a rule it is in the rule's own directory, which is the rule's tier."""
    if (
        exception.kind is not Kind.EXCEPTION
        or exception.fields["check"] != finding.check
        or exception.word != finding.word
    ):
        return False
    if finding.rule is not None:
        return Path(exception.source).parent == Path(finding.rule.source).parent
    if not exception.phrase:
        return True
    return _inside(
        finding.start,
        finding.end,
        phrase_pattern(exception.fields["phrase"]),
        finding.text,
    )


def waived(
    findings: Iterable[Finding], exceptions: Collection[Rule]
) -> tuple[list[Finding], set[Rule]]:
    """The findings that none of `exceptions` waives, in order, and the exceptions that waived at least one."""
    kept: list[Finding] = []
    used: set[Rule] = set()
    for finding in findings:
        waiving = [e for e in exceptions if waives(e, finding)]
        if waiving:
            used.update(waiving)
        else:
            kept.append(finding)
    return kept, used


def report(findings: Sequence[Finding]) -> list[str]:
    """The report of `findings`, one line each, under a heading line for each check that has any, in the order of `CHECKS`."""
    lines: list[str] = []
    for check in CHECKS:
        failed = [f for f in findings if f.check == check]
        if not failed:
            continue
        plural = "s" if len(failed) > 1 else ""
        lines.append(
            f"{len(failed)} failure{plural} of the check “{check}”: {FAILS_ON[check]}. "
            f"Fix each, or record a deliberate departure with an exceptions.tsv "
            f"row and its reason:"
        )
        lines.extend(f"  {finding}" for finding in failed)
    return lines
