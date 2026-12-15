"""Fix-ups: corrections to the transliterator's output, kept as TSV files instead of code.

`load_fixups()` reads one or more directories of fix-up files, given in tier order, and returns a `Fixups`. `qslex.latin2qs.Transliterator.compile()` checks a `Fixups` against the transliterator's lexicon and returns the object that `Transliterator.transliteration(fixups=...)` takes. docs/fixups.md describes each file.

This module needs neither spaCy nor the lexicon JSON. It spells the pronunciation rows with the build's own mapping and rules, so a pronunciation row is spelled as a lexicon row with the same IPA would be.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from qslex.build import speller
from qslex.converter import ConverterError, converter, load_penn
from qslex.csur import NAME_OF
from qslex.letters import parse, render_qs, unknown_names
from qslex.mapping import load_mapping
from qslex.readlex import Row
from qslex.tables import rows_of

PROPER_NOUN = "NP0"

# The clitics a clitics.tsv row can attach to its stem. CLITIC_LETTERS in latin2qs.py lists the ones that keep their apostrophe in the output.
CLITICS = frozenset({"'d", "'ll", "'m", "'re", "'s", "'ve", "n't"})

# A C5 tag, or C5 tags joined with + as the corpus joins them for a word with a clitic (NP0+POS).
C5_TAG = re.compile(r"[A-Z][A-Z0-9]{2}(?:\+[A-Z][A-Z0-9]{2})*")

# The substitutions that the transliterator's analysis copy makes (latin2qs.ANALYSIS_CHARACTERS): ’ and ʼ become ', ‘ becomes `, “ and ” become ", and the zero width space becomes a space. A phrase is matched against that copy, so it is normalized with the same table. latin2qs imports this module, so the table is repeated here, and tests/test_fixups.py checks that the two are equal.
PHRASE_CHARACTERS = {
    "‘": "`",
    "’": "'",
    "ʼ": "'",
    "“": '"',
    "”": '"',
    "\u200b": " ",
}

# The id of a check, as an exceptions.tsv row names it: lowercase words joined with hyphens.
CHECK_ID = re.compile(r"[a-z]+(?:-[a-z]+)*")

# Characters that a spellings.tsv or initials.tsv spelling cannot hold, because the converter writes the spelling into markup as it is.
MARKUP_CHARACTERS = frozenset("&<>")


class FixupError(ValueError):
    """A fix-up file that cannot be read, a row that is not valid, or a row that does not fit the lexicon. The message begins with the file and line of the row, or with the file when the whole file is at fault."""


class Kind(Enum):
    """The kinds of fix-up rule. Each kind is read from one file in each directory (`FILES`)."""

    PRONUNCIATION = "pronunciation"
    ALIAS = "alias"
    RESPELLING = "respelling"
    READING = "reading"
    SPELLING = "spelling"
    CLITIC = "clitic"
    NAME = "name"
    TITLE = "title"
    INITIAL = "initial"
    DOT = "dot"
    EXCEPTION = "exception"


class FileFormat(NamedTuple):
    """The name of a kind's file and its header. The last column is `note`, which may be empty, in every file but exceptions.tsv, whose last column is `reason`, which may not."""

    name: str
    header: tuple[str, ...]


FILES: Mapping[Kind, FileFormat] = MappingProxyType(
    {
        Kind.PRONUNCIATION: FileFormat(
            "pronunciations.tsv", ("word", "pos", "ipa", "note")
        ),
        Kind.ALIAS: FileFormat("aliases.tsv", ("word", "headword", "note")),
        Kind.RESPELLING: FileFormat(
            "respellings.tsv", ("word", "phrase", "ipa", "pos", "note")
        ),
        Kind.READING: FileFormat(
            "readings.tsv", ("word", "phrase", "headword", "note")
        ),
        Kind.SPELLING: FileFormat("spellings.tsv", ("word", "spelling", "note")),
        Kind.CLITIC: FileFormat("clitics.tsv", ("word", "stem", "clitic", "note")),
        Kind.NAME: FileFormat("names.tsv", ("word", "note")),
        Kind.TITLE: FileFormat("titles.tsv", ("word", "note")),
        Kind.INITIAL: FileFormat(
            "initials.tsv", ("initial", "name", "spelling", "note")
        ),
        Kind.DOT: FileFormat("dots.tsv", ("word", "phrase", "dot", "note")),
        Kind.EXCEPTION: FileFormat(
            "exceptions.tsv", ("check", "word", "phrase", "reason")
        ),
    }
)

# The kinds that say how a word the lexicon lacks is written. They share one set of keys, so a word can have rows in only one of these files in each tier.
WORD_KINDS = frozenset({Kind.PRONUNCIATION, Kind.ALIAS, Kind.SPELLING, Kind.CLITIC})

# The kinds that apply to a word inside an occurrence of a phrase. A respelling and a reading with the same word and phrase would both apply to the same tokens and say different things, so those two kinds share one set of keys.
PHRASE_KINDS = frozenset({Kind.RESPELLING, Kind.READING, Kind.DOT})
CONTEXT_KINDS = frozenset({Kind.RESPELLING, Kind.READING})

# The kinds whose rows have a `phrase` column. An exception is not in `PHRASE_KINDS`, because the converter applies none: its phrase is matched by the caller that runs the check it names.
PHRASED_KINDS = PHRASE_KINDS | {Kind.EXCEPTION}

# The values of a dots.tsv row's `dot` column, and what each decides: the word takes the namer dot, it takes none, or, for `rules`, no dots row decides it and the namer-dot rules do, which is how a later tier cancels an earlier tier's row.
DOT_VALUES: Mapping[str, bool | None] = MappingProxyType(
    {"yes": True, "no": False, "rules": None}
)


@dataclass(frozen=True, eq=False)
class Rule:
    """One row of a fix-up file.

    - `kind`: the file the row is in.
    - `fields`: the row's columns, keyed by the names in the file's header, `note` included.
    - `source`: the file's path, as a string.
    - `line`: the row's line in the file, counted from 1. The header is line 1.
    - `tier`: the index, counted from 0, of the row's directory in the list `load_fixups()` was given.

    A rule is equal only to itself, so two identical rows in different files are two rules.

    An exceptions.tsv row is a rule too, of the kind `Kind.EXCEPTION`. The converter applies none of them: the caller that runs the check a row names decides what the row waives and whether it was used (docs/fixups.md#exceptionstsv).
    """

    kind: Kind
    fields: Mapping[str, str]
    source: str
    line: int
    tier: int

    @property
    def word(self) -> str:
        """The lowercase word the rule applies to: the `word` column, or for an initials rule the `name` column."""
        return self.fields["name" if self.kind is Kind.INITIAL else "word"]

    @property
    def key(self) -> tuple[str, ...]:
        """What identifies the rule within its file: two rows of one file in one tier with the same key are an error.

        The key is the word for every kind except six. A pronunciation row's key adds its `pos`. A respelling's, a reading's and a dot's key adds its phrase, normalized as it is matched (`normalized_phrase()`) and in lowercase. An initial's key is the initial and the name. An exception's key is its check, its word and its phrase, normalized in the same way.

        For names, titles, initials, respellings, readings and dots, a row in a later tier replaces the rows with its key in earlier tiers. Respellings and readings share their keys, so a reading replaces a respelling with the same word and phrase, and the other way round. The four word kinds (pronunciations, aliases, spellings and clitics) are keyed by the word alone for that purpose, across all four files, as `load_fixups()` describes.
        """
        if self.kind is Kind.PRONUNCIATION:
            return (self.word, self.fields["pos"])
        if self.kind in PHRASE_KINDS:
            return (self.word, normalized_phrase(self.fields["phrase"]).lower())
        if self.kind is Kind.INITIAL:
            return (self.fields["initial"], self.word)
        if self.kind is Kind.EXCEPTION:
            return (
                self.fields["check"],
                self.word,
                normalized_phrase(self.fields["phrase"]).lower(),
            )
        return (self.word,)

    @property
    def phrase(self) -> str:
        """The phrase of a respelling, reading, dot or exception, normalized as it is matched (`normalized_phrase()`), or "" for an empty phrase and for the other kinds."""
        if self.kind not in PHRASED_KINDS:
            return ""
        return normalized_phrase(self.fields["phrase"])

    @property
    def location(self) -> str:
        """`source:line`, as error messages and reports write it."""
        return f"{self.source}:{self.line}"

    def describe(self) -> str:
        """The rule's kind and key in words, such as respelling “wind” in “the wind had”, or exception to “initialism” for “f.s.”."""
        if self.kind is Kind.EXCEPTION:
            where = f" in “{self.fields['phrase']}”" if self.phrase else ""
            return f"exception to “{self.fields['check']}” for “{self.word}”{where}"
        if self.kind in PHRASE_KINDS and normalized_phrase(self.fields["phrase"]):
            return f"{self.kind.value} “{self.word}” in “{self.fields['phrase']}”"
        if self.kind is Kind.PRONUNCIATION:
            return f"pronunciation “{self.word}” {self.fields['pos']}"
        if self.kind is Kind.INITIAL:
            return f"initial “{self.fields['initial']}” before “{self.word}”"
        return f"{self.kind.value} “{self.word}”"

    def __str__(self) -> str:
        return f"{self.location}: {self.describe()}"


class Columns(NamedTuple):
    """A spelling in the lexicon's three columns, in Quikscript (PUA) letters. `qs_junior` and `qs_x` are empty where they are the same as `qs`, as in the lexicon JSON."""

    qs: str
    qs_junior: str = ""
    qs_x: str = ""


@dataclass(frozen=True)
class Fixups:
    """The fix-up rules read from one or more directories, with each key's rule taken from the last tier that has it.

    - `directories`: the directories, in tier order.
    - `rules`: every rule in effect, in tier order, then in the order of `FILES`, then in line order. The exceptions.tsv rows are among them, although the converter applies none.
    - `overridden`: the rules that a later tier replaced. They are not in `rules`, and the transliterator never uses them.
    - `spellings`: the Quikscript spelling of each pronunciation, spelling and initials rule in `rules` and `overridden`. A pronunciation is spelled by the build's mapping and rules, and has all three columns. A spelling or initials rule has only `qs`, which every grade uses.
    - `pronunciation_rows`: for each word with pronunciation rules, the converter table's rows for it (see `qslex.converter.converter()`), built from those rules as the lexicon's rows are built from its entries.

    `load_fixups()` makes these. `qslex.latin2qs.Transliterator.compile()` checks them against a lexicon.
    """

    directories: tuple[Path, ...]
    rules: tuple[Rule, ...]
    overridden: tuple[Rule, ...]
    spellings: Mapping[Rule, Columns]
    pronunciation_rows: Mapping[str, list[dict[str, str]]]

    def of_kind(self, kind: Kind) -> tuple[Rule, ...]:
        """The rules in effect of one kind, in the order of `rules`."""
        return tuple(rule for rule in self.rules if rule.kind is kind)

    def unused(self, used: Iterable[Rule]) -> list[Rule]:
        """The rules in effect that are not in `used`, in the order of `rules`.

        `used` is normally every rule that decided a piece in the conversions that used these fix-ups: the union of `Transliteration.used_fixups()` over them. No conversion uses an exceptions.tsv row, so every one of them is returned unless the caller that runs the checks adds the ones that waived something to `used`.
        """
        seen = set(used)
        return [rule for rule in self.rules if rule not in seen]


def normalized_phrase(phrase: str) -> str:
    """`phrase` as a respelling matches it: the characters in `PHRASE_CHARACTERS` substituted, the other format characters (Unicode category Cf) dropped, and each run of whitespace made one space, with none at either end. The transliterator's analysis copy makes the same substitutions, so a phrase copied from the input matches it."""
    substituted = "".join(PHRASE_CHARACTERS.get(c, c) for c in phrase)
    visible = "".join(c for c in substituted if unicodedata.category(c) != "Cf")
    return " ".join(visible.split())


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """The regular expression a respelling's phrase is found with in a run's analysis copy.

    It matches the normalized phrase in any case, with any run of whitespace where the phrase has a space, and only where no letter, digit or underscore is directly before or after it. A hyphen is not a letter, so purple-tinged is found inside the purple-tinged sky.
    """
    parts = normalized_phrase(phrase).split(" ")
    body = r"\s+".join(re.escape(part) for part in parts)
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


def dot_pattern(phrase: str) -> re.Pattern[str]:
    """The regular expression a dots.tsv row's phrase is found with in a run's analysis copy.

    It matches as `phrase_pattern()` does, except in case: the phrase is matched as the row writes it, because the capitals of “Old Ones” are what make it a name, and “old ones” is not one. One letter can differ. Where the phrase begins with a small letter, the text can have the capital that begins a sentence there, so “the Thing can not” is also found in “The Thing can not be described”.
    """
    parts = normalized_phrase(phrase).split(" ")
    body = r"\s+".join(re.escape(part) for part in parts)
    first = parts[0][:1]
    if first.islower() and len(first.upper()) == 1:
        body = (
            f"[{re.escape(first)}{re.escape(first.upper())}]"
            + body[len(re.escape(first)) :]
        )
    return re.compile(rf"(?<!\w){body}(?!\w)")


def _error(rule: Rule, message: str) -> FixupError:
    return FixupError(f"{rule.location}: {message}")


def _check_key(rule: Rule, column: str) -> None:
    value = rule.fields[column]
    if not value or value != value.strip():
        raise _error(rule, f"{column} must not be empty or begin or end with a space")
    if value != value.lower() or "’" in value:
        raise _error(
            rule,
            f"{column} {value!r} must be lowercase and use a straight apostrophe, "
            f"as the transliterator's lookup keys do",
        )


def _letters(rule: Rule, column: str) -> str:
    """The column's ·-prefixed letter names in Quikscript letters. Punctuation between the names, such as the slash of and/or, is kept as written, except &, < and >, which would make the output ill-formed markup. Any other character outside a letter name is an error, so a misspelled name such as ·Fe is not written out in Latin letters."""
    spelling = rule.fields[column]
    if not spelling.startswith("·"):
        raise _error(rule, f"{column} must be ·-prefixed letter names: {spelling!r}")
    if found := sorted(MARKUP_CHARACTERS.intersection(spelling)):
        raise _error(
            rule,
            f"{column} {spelling!r} has {found}, which the converter would write "
            f"into markup unescaped",
        )
    unknown = [
        name
        for name in unknown_names(spelling)
        if len(name) != 1 or name.isalnum() or name.isspace() or name == "·"
    ]
    if unknown:
        raise _error(rule, f"unknown letter names {unknown}")
    return render_qs(parse(spelling))


def _check(rule: Rule) -> None:
    kind = rule.kind
    _check_key(rule, "name" if kind is Kind.INITIAL else "word")
    fields = rule.fields
    if kind is Kind.PRONUNCIATION:
        if not C5_TAG.fullmatch(fields["pos"]):
            raise _error(
                rule, f"pos must be a C5 tag such as NN1 or NP0, got {fields['pos']!r}"
            )
        if not fields["ipa"]:
            raise _error(rule, "ipa must not be empty")
    elif kind is Kind.ALIAS:
        _check_key(rule, "headword")
        if fields["headword"] == fields["word"]:
            raise _error(rule, "an alias's headword must differ from its word")
    elif kind is Kind.RESPELLING:
        if not fields["ipa"]:
            raise _error(rule, "ipa must not be empty")
        if fields["pos"] and not C5_TAG.fullmatch(fields["pos"]):
            raise _error(
                rule,
                f"pos must be empty or a C5 tag such as CJT or DT0, got {fields['pos']!r}",
            )
    elif kind is Kind.READING:
        _check_key(rule, "headword")
        if fields["headword"] == fields["word"]:
            raise _error(rule, "a reading's headword must differ from its word")
    elif kind is Kind.DOT:
        if fields["dot"] not in DOT_VALUES:
            raise _error(rule, f"dot must be yes, no or rules, got {fields['dot']!r}")
    elif kind is Kind.CLITIC:
        _check_key(rule, "stem")
        clitic = fields["clitic"]
        if clitic not in CLITICS:
            raise _error(
                rule, f"clitic must be one of {sorted(CLITICS)}, got {clitic!r}"
            )
        if fields["word"] != fields["stem"] + clitic:
            raise _error(
                rule,
                f"word {fields['word']!r} must be the stem followed by the clitic",
            )
    elif kind is Kind.TITLE:
        # The converter matches a compound title word by word, so its words are divided as the converter divides them.
        if fields["word"].split(" ") != fields["word"].split():
            raise _error(
                rule,
                f"the words of the compound title {fields['word']!r} must be "
                f"separated by single spaces",
            )
    elif kind is Kind.INITIAL:
        initial = fields["initial"]
        if len(initial) != 1 or not initial.isalpha() or not initial.isupper():
            raise _error(rule, f"initial must be one capital letter, got {initial!r}")
    elif kind is Kind.EXCEPTION:
        if not CHECK_ID.fullmatch(fields["check"]):
            raise _error(
                rule,
                f"check must be the id of a check, such as initialism, got "
                f"{fields['check']!r}",
            )
        if not fields["reason"].strip():
            raise _error(
                rule,
                "reason must not be empty: it says why the check's rule was not "
                "followed here",
            )
    phrase = rule.phrase.lower()
    if phrase and not re.search(rf"(?<!\w){re.escape(rule.word)}(?!\w)", phrase):
        raise _error(
            rule,
            f"the phrase {fields['phrase']!r} does not contain the word {rule.word!r}",
        )


def _namespace(rule: Rule) -> tuple[str, tuple[str, ...]]:
    """The set of keys a rule's key is unique in: the word kinds share one, and so do respellings and readings."""
    if rule.kind in WORD_KINDS:
        return ("word", (rule.word,))
    if rule.kind in CONTEXT_KINDS:
        return ("context", rule.key)
    return (rule.kind.value, rule.key)


def _read_tier(
    directory: Path, tier: int
) -> dict[tuple[str, tuple[str, ...]], list[Rule]]:
    if not directory.exists():
        return {}
    if not directory.is_dir():
        raise FixupError(f"{directory}: not a directory")
    names = {fmt.name for fmt in FILES.values()}
    for path in sorted(directory.glob("*.tsv")):
        if path.name not in names:
            raise FixupError(
                f"{path}: not a fix-up file; the fix-up files are {sorted(names)}"
            )
    found: dict[tuple[str, tuple[str, ...]], list[Rule]] = {}
    for kind, (name, header) in FILES.items():
        path = directory / name
        if not path.is_file():
            continue
        _check_encoding(path)
        try:
            for lineno, source, row in rows_of(path, name, list(header)):
                rule = Rule(
                    kind,
                    MappingProxyType(dict(zip(header, row, strict=True))),
                    source,
                    lineno,
                    tier,
                )
                _check(rule)
                namespace = _namespace(rule)
                earlier = found.get(namespace)
                if earlier is None:
                    found[namespace] = [rule]
                    continue
                # A word can have several pronunciation rows, so the row this one repeats is the one with its part of speech, or a row of another word kind.
                conflict = next(
                    (
                        other
                        for other in earlier
                        if kind is not Kind.PRONUNCIATION
                        or other.kind is not Kind.PRONUNCIATION
                        or other.key == rule.key
                    ),
                    None,
                )
                if conflict is None:
                    earlier.append(rule)
                    continue
                raise _error(
                    rule,
                    f"{rule.describe()} is already in this tier at {conflict.location}",
                )
        except FixupError:
            raise
        except ValueError as error:
            raise FixupError(str(error)) from error
        except csv.Error as error:
            raise FixupError(f"{path}: {error}") from error
    return found


def _check_encoding(path: Path) -> None:
    """Raise FixupError, naming the file and the line, when `path` is not UTF-8. Python's decoding error gives a byte offset and no file name."""
    data = path.read_bytes()
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise FixupError(
            f"{path}:{line}: not UTF-8: {error.reason} at byte {error.start}"
        ) from error


def _spelled(rules: Sequence[Rule]) -> dict[Rule, Columns]:
    """The spelling of each pronunciation, spelling and initials rule in `rules`."""
    spelled: dict[Rule, Columns] = {}
    pronunciations = [rule for rule in rules if rule.kind is Kind.PRONUNCIATION]
    spell_row = speller(load_mapping()) if pronunciations else None
    for rule in rules:
        if rule.kind is Kind.SPELLING or rule.kind is Kind.INITIAL:
            spelled[rule] = Columns(_letters(rule, "spelling"))
        elif rule.kind is Kind.PRONUNCIATION and spell_row is not None:
            word, pos, ipa = rule.word, rule.fields["pos"], rule.fields["ipa"]
            try:
                entry = spell_row(Row(f"{word}_{pos}", word, "", pos, ipa, 0, ""))
            except ValueError as error:
                raise _error(rule, f"cannot spell {ipa!r}: {error}") from error
            # A stress mark or a space alone tokenizes, but spells no letter, and the word would be written as nothing.
            if not any(ord(c) in NAME_OF for c in entry.qs):
                raise _error(rule, f"the IPA {ipa!r} spells no Quikscript letter")
            spelled[rule] = Columns(entry.qs, entry.junior, entry.x_letter)
    return spelled


def _uncombinable(
    group: Sequence[Rule], spellings: Mapping[Rule, Columns], penn: Mapping[str, object]
) -> Rule:
    """The row of a word's pronunciation rows that `qslex.converter.converter()` refused, as it checks them: the first row whose C5 tag c5-to-penn.tsv lacks, when the rows have more than one spelling, or else the first row whose Junior or X-letter form differs from an earlier row's with the same spelling."""
    if len({spellings[rule].qs for rule in group}) > 1:
        for rule in group:
            if rule.fields["pos"] not in penn:
                return rule
    forms: dict[str, tuple[str, str]] = {}
    for rule in group:
        columns = spellings[rule]
        these = (columns.qs_junior or columns.qs, columns.qs_x or columns.qs)
        if forms.setdefault(columns.qs, these) != these:
            return rule
    return group[0]


def _check_exceptions(rules: Iterable[Rule], checks: Mapping[str, bool]) -> None:
    """Raise FixupError for an exceptions.tsv row whose check is not in `checks`, and for one with a phrase whose check is about a rule (`checks[id]` is false)."""
    for rule in rules:
        if rule.kind is not Kind.EXCEPTION:
            continue
        check = rule.fields["check"]
        if check not in checks:
            raise _error(
                rule, f"unknown check {check!r}; the checks are {sorted(checks)}"
            )
        if rule.phrase and not checks[check]:
            raise _error(
                rule,
                f"the check {check!r} is about a fix-up rule and not about a place "
                f"in the text, so its exceptions have an empty phrase, got "
                f"{rule.fields['phrase']!r}",
            )


def load_fixups(
    directories: Sequence[Path], checks: Mapping[str, bool] | None = None
) -> Fixups:
    """Read the fix-up files in `directories`, which are given in tier order, from the most general to the most specific.

    `checks` gives the checks an exceptions.tsv row can name, by id: True for a check about a place in the text, whose exceptions can have a phrase, and False for a check about a fix-up rule, whose exceptions have none. The caller that runs the checks passes it, as the book build does. Without it any id is read, because this module and the converter have no checks.

    Every file is optional, and a directory that does not exist is read as an empty tier, so the index of each directory in `directories` is always its tier. A `.tsv` file in a directory that is not one of `FILES` is an error, so a misspelled file name is not ignored.

    Each file has a header row and a `note` column, as this project's other tables do. A row whose key is already in an earlier tier replaces the earlier row, and a key that is repeated within one tier is an error. The four word kinds (pronunciations, aliases, spellings and clitics) share their keys, so one word cannot be in two of those files in a tier. Respellings and readings share their keys too, so one word and phrase cannot be in both files in a tier. A word can have several pronunciation rows with different `pos` in one tier, and a later tier's pronunciation rows for a word replace all of the earlier tier's rows for it.

    Raises FixupError, naming the file and line, for a file that is not UTF-8, a bad header, a row with the wrong number of fields, a repeated key, an empty or malformed column, a compound title whose words are not separated by single spaces, a phrase that does not contain its word, a dot that is not yes, no or rules, a respelling's pos that is not a C5 tag, a spelling with &, < or >, an IPA string the segment mapping cannot tokenize or that spells no Quikscript letter, pronunciation rows for one word that `qslex.converter.converter()` cannot combine, an exception with no reason, and with `checks` an exception that names a check not in it or has a phrase its check does not take. Whether the rows fit a lexicon is checked later, by `qslex.latin2qs.Transliterator.compile()`.
    """
    tiers = [_read_tier(Path(d), tier) for tier, d in enumerate(directories)]
    if checks is not None:
        _check_exceptions(
            (rule for found in tiers for group in found.values() for rule in group),
            checks,
        )
    order = {kind: index for index, kind in enumerate(FILES)}

    def ordered(rules: Iterable[Rule]) -> list[Rule]:
        return sorted(rules, key=lambda r: (r.tier, order[r.kind], r.line))

    # Every row is spelled, the ones a later tier replaces included, so an error in one tier is reported whatever the other tiers hold.
    spellings = _spelled(
        ordered(rule for found in tiers for group in found.values() for rule in group)
    )
    effective: dict[tuple[str, tuple[str, ...]], list[Rule]] = {}
    overridden: list[Rule] = []
    for found in tiers:
        for namespace, group in found.items():
            overridden.extend(effective.get(namespace, ()))
            effective[namespace] = group
    rules = ordered(rule for group in effective.values() for rule in group)
    pronunciations = [rule for rule in rules if rule.kind is Kind.PRONUNCIATION]

    by_word: dict[str, list[Rule]] = {}
    for rule in pronunciations:
        by_word.setdefault(rule.word, []).append(rule)
    penn = load_penn()
    pronunciation_rows: dict[str, list[dict[str, str]]] = {}
    for word, group in by_word.items():
        entries = [
            (word, r.fields["pos"], s.qs, s.qs_junior, s.qs_x)
            for r in group
            for s in (spellings[r],)
        ]
        try:
            pronunciation_rows.update(converter(entries, penn))
        except ConverterError as error:
            raise _error(_uncombinable(group, spellings, penn), str(error)) from error

    return Fixups(
        directories=tuple(Path(d) for d in directories),
        rules=tuple(rules),
        overridden=tuple(overridden),
        spellings=MappingProxyType(spellings),
        pronunciation_rows=MappingProxyType(pronunciation_rows),
    )
