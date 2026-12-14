# Fix-ups

This is the spec for [`src/qslex/fixups.py`](../src/qslex/fixups.py) and for the parts of [`src/qslex/latin2qs.py`](../src/qslex/latin2qs.py) that apply fix-ups. A fix-up is a correction to the [transliterator](latin2qs.md)’s output for one text or one collection of texts, written as a row in a TSV file instead of as code. Fix-ups can spell words the lexicon lacks, choose between a heteronym’s spellings in context, and say which words are names or titles.

Fix-ups are kept in tiers. Each tier is a directory of TSV files. A collection of books might keep a collection-wide tier in `books/fixups/` and a tier for each book in `books/<slug>/fixups/`, so that the book’s rows take precedence. The lexicon’s own tables in `src/qslex/data/` are a separate layer that fix-ups do not change.

## Using them

On the command line, `--fixups DIR` names a tier. Repeat it for each tier, from the most general to the most specific:

```sh
uv run python -m qslex.latin2qs --strict --fixups books/fixups --fixups books/omnilingual/fixups book.xhtml
```

From Python, `load_fixups()` reads the tiers, `Transliterator.compile()` checks them against the lexicon, and the conversion methods take the result as `fixups`:

```python
from pathlib import Path

from qslex.fixups import load_fixups
from qslex.latin2qs import Transliterator

transliterator = Transliterator()
fixups = transliterator.compile(
    load_fixups([Path("books/fixups"), Path("books/omnilingual/fixups")])
)
result = transliterator.transliteration(text, fixups=fixups)
unused = fixups.unused(result.used_fixups())
```

The fix-ups apply only to the calls they are passed to. They change nothing in the `Transliterator`, so a call without them gives the same output before and after a call with them. One compiled object can be passed to any number of calls to the transliterator that compiled it, and passing it to another transliterator raises `ValueError`.

## Tiers

`load_fixups(directories)` reads the directories in the order given. Every file is optional. A directory that does not exist is read as an empty tier, so a directory’s index in the list is always its tier, counted from 0. A `.tsv` file in a directory that is not one of the eight files below is an error, so a misspelled file name is not ignored.

Each rule has a key. A row whose key is already in an earlier tier replaces the earlier row, and a key that appears twice in one tier is an error. The replaced rows are in `Fixups.overridden` and are never applied.

- **Words.** pronunciations.tsv, aliases.tsv, spellings.tsv and clitics.tsv say how a word the lexicon lacks is written, and they share their keys: the word. So a word can be in only one of these four files in a tier. A word can have several pronunciation rows with different `pos` in one tier, and a later tier’s pronunciation rows for a word replace all of the earlier tier’s rows for it, whichever of the four files the earlier rows were in.
- **Respellings** are keyed by the word and the phrase, as the phrase is matched: normalized and in lowercase. Respellings with different phrases in different tiers can apply to the same word. [Respellings](#respellingstsv) says which one decides it.
- **Names** and **titles** are keyed by the word, and **initials** by the initial and the name.

## The files

Every file has a header row, and its last column is `note`, which the converter does not read and which may be empty. The fields are separated by tabs, and every row has every field, so a row with an empty note ends in a tab. A bad header or a row with the wrong number of fields is an error that names the file and the line, as in this project’s other tables.

A `word` column is a key in the form the converter looks words up by (`Piece.key`): lowercase, with a straight apostrophe where the text has ’. So `level'll` matches level’ll, Level’ll and LEVEL’LL in the text. A word the tokenizer splits into several tokens can still be a key ([Keys that spaCy splits](#keys-that-spacy-splits)).

### pronunciations.tsv

| Column | Meaning                                                                              |
| ------ | ------------------------------------------------------------------------------------ |
| `word` | a word the lexicon lacks                                                             |
| `pos`  | its C5 part-of-speech tag, as a corpus row has (`NN1`, `VVD`, `NP0`, `NP0+POS`)      |
| `ipa`  | its pronunciation in ReadLex’s conventions: British, with `R` for an r not before a vowel |
| `note` |                                                                                      |

```tsv
word	pos	ipa	note
lattimer	NP0	ˈlætɪməR	a surname
glasslike	AJ0	ˈɡlⱭːslaɪk
```

Each row is spelled by the build’s own mapping and rules ([`qslex.build.speller()`](../src/qslex/build.py)), as a lexicon row with the same IPA would be: the quirk table, the segment mapping, Read’s rules and the word signs. That gives all three spelling columns, so the row follows `--junior` and `--x-letters` as a lexicon word does. A word’s rows are combined into converter rows as the lexicon’s are ([the converter table](pipeline.md#the-converter-table)), so rows with different spellings and parts of speech whose Penn tags differ let the tag choose between them.

A row with the tag `NP0` also makes its word a name ([names.tsv](#namestsv)).

A row for a word the lexicon already spells is an error when the fix-ups are compiled, so a row is removed once the lexicon gains its word. An IPA string that the segment mapping cannot tokenize is an error when the file is loaded, and so is one that spells no Quikscript letter, such as a stress mark or a space alone.

### aliases.tsv

| Column     | Meaning                                                     |
| ---------- | ----------------------------------------------------------- |
| `word`     | a spelling the lexicon lacks                                |
| `headword` | the word it is written as, which the lexicon or a pronunciation row spells |
| `note`     |                                                             |

```tsv
word	headword	note
odor	odour	American spelling
dessicated	desiccated	the story’s misspelling
```

The word is written as its headword is, with the headword’s rows and the token’s tag. The piece’s `key` is the headword. An alias for a word the lexicon spells, or to a headword that nothing spells, is an error when the fix-ups are compiled.

### respellings.tsv

| Column   | Meaning                                                                         |
| -------- | ------------------------------------------------------------------------------- |
| `word`   | a word the lexicon spells more than one way, or that the tag spells the wrong way |
| `phrase` | the text it occurs in, or empty for every occurrence                            |
| `ipa`    | the IPA of the row it means, exactly as the lexicon’s `ipa` column writes it     |
| `note`   |                                                                                 |

```tsv
word	phrase	ipa	note
wind	The wind had shifted	wɪnd
tinged	purple-tinged	tɪndʒd	from tinge
again		əˈɡen	one word said two ways
```

A respelling writes each occurrence of its word inside an occurrence of its phrase with the spelling of the row whose IPA it gives. With an empty phrase it writes every occurrence of the word that way, which suits a word whose two spellings are one word said two ways, such as again and against.

The phrase is matched against the analysis copy of each [run](latin2qs.md#the-structured-result): one line of plain text, or one block of markup. So a phrase is found across inline tags (`The <i>wind</i> had shifted`) and across hyphens (wind-rotor, purple-tinged), but not across the end of a block.

- The match ignores case, so one row covers a phrase at the start of a sentence and inside one.
- The phrase is normalized as the [analysis copy](latin2qs.md#the-analysis-copy) is: ’ and ʼ become `'`, ‘ becomes a backtick, “ and ” become `"`, the zero width space becomes a space, and the other format characters are dropped. Each space matches any run of whitespace.
- A phrase matches only where no letter, digit or underscore is directly before or after it, so `the wind` is not found in `bathe windows`.
- Occurrences of the phrase can overlap: the row for wind in `wind and wind` applies to all three winds of “Wind and wind and wind”.
- The word must be in its phrase as a whole word, or loading the file fails.

The IPA must match the `ipa` of at least one of the word’s rows in the lexicon, or of its pronunciation rows. Those rows must all have one spelling, or compiling the fix-ups fails. The only word in the lexicon whose rows with one IPA have different spellings is that /ðæt/, which the part of speech decides. The chosen row’s spelling follows the options as any lexicon row does: the X-letter column when X-letters are on, and the Junior column at the Junior grade.

A respelling is applied before the §III contraction layer and the forms before “to”, because it names the row that the occurrence means. “people used to keep” with /juːzd/ is written ·Ye·Ooze·Zoo·Day, where the converter otherwise writes every “used to” as the habitual ·Ye·Ooze·See·Tea.

When several respellings apply to one word, the converter keeps the ones from the latest tier, and of those, the ones with a phrase if there are any. If the ones it keeps choose different spellings, the conversion raises `FixupError` naming both rows.

### spellings.tsv

| Column     | Meaning                                                   |
| ---------- | --------------------------------------------------------- |
| `word`     | a word or abbreviation that has no pronunciation row       |
| `spelling` | its spelling in ·-prefixed letter names (`qslex.letters.parse`) |
| `note`     |                                                           |

```tsv
word	spelling	note
f.s.	·Fee·Pea·See	feet per second, written as its modern form fps
and/or	·No/·Awe·Roe
```

The spelling is written in every grade, with no Junior or X-letter form. Punctuation between letter names, such as the slash of and/or, is kept as written, except `&`, `<` and `>`, which are an error when the file is loaded, because the converter writes a spelling into markup as it is. Any other character outside a letter name is an error, so a misspelled name such as ·Fe is reported instead of being written in Latin letters. A spelling for a word the lexicon spells is an error when the fix-ups are compiled.

### clitics.tsv

| Column   | Meaning                                                          |
| -------- | ---------------------------------------------------------------- |
| `word`   | a contraction the tokenizer keeps whole and the lexicon lacks     |
| `stem`   | the word before the clitic, which the lexicon or a pronunciation row spells |
| `clitic` | one of `'d` `'ll` `'m` `'re` `'s` `'ve` `n't`                     |
| `note`   |                                                                  |

```tsv
word	stem	clitic	note
level'll	level	'll	“Street level’ll be cleaned out”
anybody'd	anybody	'd
```

The word must be the stem followed by the clitic. It is written as the stem’s spelling with the clitic’s letters after it, and the apostrophe follows the [rule for lexicon words](latin2qs.md#apostrophes): ’ is kept before the letters of `'d`, `'ll`, `'m`, `'re` and `'ve`, and `'s` and `n't` attach solid. `'s` is voiced by the stem’s last letter. A row for a word the lexicon spells, or with a stem that nothing spells, is an error when the fix-ups are compiled.

### names.tsv

| Column | Meaning                                     |
| ------ | ------------------------------------------- |
| `word` | a word that is a name wherever it is capitalized |
| `note` |                                             |

```tsv
word	note
sid	spaCy marks no named entity for it in “Sid, you get the camera”
```

A capitalized occurrence of the word begins a name, and takes the namer dot, where spaCy marks no entity, unless it continues the name before it ([The namer dot](latin2qs.md#the-namer-dot)). It also counts as a name after a title and after von. A lowercase occurrence is never a name. A pronunciation row with the tag `NP0` makes its word a name in the same way. The converter looks a word up in those rows before names.tsv, so a names.tsv row for such a word is never used and is reported as unused.

### titles.tsv

| Column | Meaning                                             |
| ------ | --------------------------------------------------- |
| `word` | a word that, capitalized, is a title before a name   |
| `note` |                                                     |

```tsv
word	note
major	a military rank
```

These are added to the converter’s own list (`TITLES` in `latin2qs.py`). A capitalized title before a name takes the namer dot, and the name takes none, as the Manual puts the dot on the Mr of ·Mr Harold Jones. A row for a word already in `TITLES` is an error when the fix-ups are compiled.

### initials.tsv

| Column     | Meaning                                                        |
| ---------- | -------------------------------------------------------------- |
| `initial`  | one capital letter                                             |
| `name`     | the word after the initial and its period, in lowercase         |
| `spelling` | the initial’s spelling in ·-prefixed letter names               |
| `note`     |                                                                |

```tsv
initial	name	spelling	note
H	beam	·He	H. Beam Piper’s H is Henry
```

An initial followed by a period and then by the name is written with the namer dot and the row’s spelling, instead of as the name of the Latin letter. The name after it takes no dot. spaCy makes the period after a single capital letter a token of its own, and the period is copied as written. Whitespace tokens between the initial, the period and the name are skipped. An initial inside an element kept in Latin letters, or one that a respelling applies to, is not written by the row, and the row does not apply to the name after it either. The spelling cannot contain `&`, `<` or `>`, as in [spellings.tsv](#spellingstsv).

## Keys that spaCy splits

A word key that spaCy splits into several tokens, such as f.s. (f. and s.) or Ph. D., is merged into one token before the pieces are written, as the lexicon’s phrases are. The key is tokenized as written and in its capitalized forms, because spaCy’s tokenizer exceptions are case-sensitive: it keeps Ph.D. as one token and splits ph.d. into three. A match is merged only when it is spaced as the key is spaced.

## Where fix-ups apply

For each token, the converter takes the first of these that applies:

1. A token inside an element kept in Latin letters is kept. No fix-up changes it.
2. A respelling that applies to the token.
3. An initials row whose initial the token is.
4. The §III contraction layer, the halves of a contraction written apart, the possessive, the forms before “to” and ordinals, as without fix-ups.
5. A standalone letter.
6. The lexicon, by the key as written.
7. The word fix-ups (pronunciations, aliases, spellings and clitics), by the key as written.
8. The lexicon and then the word fix-ups, by the key with its accents folded. So a fix-up for résumé is used before the lexicon’s resume is looked up by the folded key.
9. The affix fallback, which builds a word from a root the lexicon or a word fix-up spells. A word built with a prefix or a suffix is constructed, whichever kind of root it has. A fix-up root with -s added is matched, because the letter the -s takes follows from the root’s last letter alone: with a pronunciation row for hittite, Hittites needs no row of its own. A lexicon root with -s added stays constructed. The -s form of a fix-up name is a name too.
10. Unmatched, for a token with a letter in it, and copied otherwise.

The namer dot of every word written in Quikscript is then decided by the rules in [The namer dot](latin2qs.md#the-namer-dot), which use names.tsv, titles.tsv, initials.tsv and the `NP0` pronunciation rows.

## What counts as used

Each piece lists the rules that decided it in `Piece.fixups`, and `Transliteration.used_fixups()` joins them for a whole conversion. `Fixups.unused(used)` returns the rules in effect that are not in `used`, each with its file and line. A rule is used when it changed or decided a piece:

| Kind          | Used when                                                                                                      |
| ------------- | -------------------------------------------------------------------------------------------------------------- |
| pronunciation | a piece is spelled from the word’s rows (every row of the word counts), or an `NP0` row is used as a name row is |
| alias         | a piece is spelled from it. The headword’s pronunciation rows count too, when they spell it                    |
| respelling    | its phrase matched and it chose the row, even when the tag would have chosen the same row                      |
| spelling      | a piece is spelled from it                                                                                     |
| clitic        | a piece is spelled from it. The stem’s pronunciation rows count too, when they spell it                        |
| name          | one of the namer-dot decisions below uses it                                                                   |
| title         | one of the namer-dot decisions below uses it                                                                   |
| initial       | it writes the initial: the initial is not kept in Latin letters and no respelling applies to it                |

A pronunciation, alias, spelling or clitic row is also used when its word is the root of a word the affix fallback builds, such as the hittite of Hittites or of unhittite.

A name, title or initial row is used for a namer dot only when the word’s dot would be different without it. Here a *name row* is a names.tsv row or a word’s `NP0` pronunciation rows, and a *title row* is a titles.tsv row. The [namer-dot rules](latin2qs.md#the-namer-dot) first decide whether a word begins a name, and a word that does not begin a name takes no dot whatever rows there are, so no row is used for it. For a word that begins a name, the rows used are these:

- **The word takes the dot.** If it is marked (the first capitalized word of a named entity of a kind that takes the dot, or an initialism), no row is used. Otherwise the rows that make it begin a name are used: its own name row, when it begins a name as a fix-up name; or, when it begins a name as a title or as von before a name, its title row if it has one, and the next word’s name row if spaCy does not tag the next word as a proper noun.
- **The word takes no dot because it is the name after an initial.** The initial row is used. It is also used for writing the initial.
- **The word takes no dot because it is a name after a title.** The title’s title row is used, if it has one. The word’s own name row is used too when the word is marked and spaCy does not tag it as a proper noun. When the word is not marked, its name row is not used: without the row it would take no dot either.
- **The word takes no dot because it follows von, or a hyphen that follows part of a name.** After a hyphen, the row that makes the word before the hyphen part of a name is used: its title row, or its name row. No row is used after von, or when the word before the hyphen is in a named entity of a kind that takes the dot or is in `TITLES`.
- **The word takes no dot because the word before it is part of a name.** This applies only to a word that is not marked. The row that makes the word before it part of a name is used, as after a hyphen. The word’s own name row is not used, because without it the word would take no dot either.

So in `<i xml:lang="x-martian">Kukan</i> Sid`, with names.tsv rows for kukan and sid, Sid takes no dot and the kukan row is used, while the sid row is not: without it, Sid would take no dot either. A name that spaCy already dots everywhere is never used, and a title before a hyphen and a lowercase word (Major-general) is not used, because the lowercase word does not begin a name.

A collection-wide rule is normally unused by any one text, so unused rules are a failure only for the most specific tier.

## Strict mode

With `--fixups`, `--strict` lists each unused rule on stderr after the unresolved words, one line each, with its file and line:

```text
books/fixups/aliases.tsv:6: unused alias “vise”
books/omnilingual/fixups/respellings.tsv:4: unused respelling “bows” in “swords and bows”
```

It exits with status 1 if any word is unresolved, or if any unused rule is from the last `--fixups` directory given. An unused rule from an earlier directory is listed but does not change the exit status. An error in a fix-up file, or two respellings that disagree, ends the run with status 2 and a message that names the file and line. `--fixups` with a path that is not a directory is a usage error.

## Errors

`FixupError` is a `ValueError`. Its message begins with the file and line of the row at fault, or with the file when the whole file is at fault.

`load_fixups()` raises it for a file that is not one of the eight, a file that is not UTF-8, a bad header, a row with the wrong number of fields, a key repeated within a tier, an empty or malformed column, a word key that is not lowercase or has a curly apostrophe, a spelling with an unknown letter name or with `&`, `<` or `>`, an IPA string the segment mapping cannot tokenize or that spells no Quikscript letter, and pronunciation rows for one word that the converter table cannot combine. The message names the row at fault: for a key repeated within a tier, the later row, and the earlier row it repeats; for rows that cannot be combined, the row with a C5 tag that `c5-to-penn.tsv` lacks, or the row whose Junior or X-letter spelling differs from an earlier row’s with the same spelling. For a file that is not UTF-8 it names the line of the first byte that cannot be decoded.

`Transliterator.compile()` raises it for rows that do not fit the lexicon: a word row for a word the lexicon spells, an alias’s headword or a clitic’s stem that nothing spells, a respelling whose IPA matches no row or matches rows spelled differently, and a title the converter already has.
