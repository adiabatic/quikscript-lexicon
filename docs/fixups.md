# Fix-ups

This is the spec for [`src/qslex/fixups.py`](../src/qslex/fixups.py) and for the parts of [`src/qslex/latin2qs.py`](../src/qslex/latin2qs.py) that apply fix-ups. A fix-up is a correction to the [transliterator](latin2qs.md)’s output for one text or one collection of texts, written as a row in a TSV file instead of as code. Fix-ups can spell words the lexicon lacks, choose between a heteronym’s spellings in context, read a word as another word in context, say which words are names or titles, and set the namer dot of a word in context. One more file, exceptions.tsv, changes nothing in the output: it records a deliberate departure from a check of the caller that converts the text, with the reason for it.

Fix-ups are kept in tiers. Each tier is a directory of TSV files. A collection of books might keep a collection-wide tier in `books/fixups/` and a tier for each book in `books/<slug>/fixups/`, so that the book’s rows take precedence. The book build adds a third tier for each story of a book, in a directory of the book’s tier ([Books: the fix-up tiers](books.md#the-fix-up-tiers)). The lexicon’s own tables in `src/qslex/data/` are a separate layer that fix-ups do not change.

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

`load_fixups(directories)` reads the directories in the order given. Every file is optional. A directory that does not exist is read as an empty tier, so a directory’s index in the list is always its tier, counted from 0. A `.tsv` file in a directory that is not one of the eleven files below is an error, so a misspelled file name is not ignored. Only the files directly in a directory are read: a directory inside it, such as a story tier inside a book’s tier, is not read and is not an error.

Each rule has a key. A row whose key is already in an earlier tier replaces the earlier row, and a key that appears twice in one tier is an error. The replaced rows are in `Fixups.overridden` and are never applied.

- **Words.** pronunciations.tsv, aliases.tsv, spellings.tsv and clitics.tsv say how a word the lexicon lacks is written, and they share their keys: the word. So a word can be in only one of these four files in a tier. A word can have several pronunciation rows with different `pos` in one tier, and a later tier’s pronunciation rows for a word replace all of the earlier tier’s rows for it, whichever of the four files the earlier rows were in.
- **Respellings**, **readings** and **dots** are keyed by the word and the phrase, normalized as the phrase is matched, and in lowercase. So two dots rows whose phrases differ only in their capitals have one key, although a dots row’s phrase is matched with its capitals. Respellings and readings share their keys, so a word and phrase can be in only one of those two files in a tier, and a reading replaces an earlier tier’s respelling with the same key, or the other way round. Rows with different phrases can apply to the same word. [Respellings](#respellingstsv), [readings](#readingstsv) and [dots](#dotstsv) say which one decides it.
- **Names** and **titles** are keyed by the word, and **initials** by the initial and the name.
- **Exceptions** are keyed by the check, the word and the phrase, normalized as the other phrases are and in lowercase.

## The files

Every file has a header row. The last column of every file but exceptions.tsv is `note`, which the converter does not read and which may be empty. The last column of [exceptions.tsv](#exceptionstsv) is `reason`, which may not be empty. The fields are separated by tabs, and every row has every field, so a row with an empty note ends in a tab. A bad header or a row with the wrong number of fields is an error that names the file and the line, as in this project’s other tables.

A `word` column is a key in the form the converter looks words up by (`Piece.key`): lowercase, with a straight apostrophe where the text has ’. So `level'll` matches level’ll, Level’ll and LEVEL’LL in the text. A word the tokenizer splits into several tokens can still be a key ([Keys that spaCy splits](#keys-that-spacy-splits)).

A key cannot name one case alone. The alias `p.m.`, written for the time of day, also writes the initialism P.M. of Prime Minister, as the letters’ names, with the one namer dot of an [initialism in capitals](latin2qs.md#letters-and-initialisms). Where Standard Ebooks marks that P.M. as an initialism, the book build’s check [`initialism`](books.md#the-convention-checks) fails on it. A story with both words gives the initialism a story-tier spellings.tsv row keyed `p.m.`, which replaces the alias for the story, and gives each time of day a [reading](#readingstsv) with its phrase and the headword `pm`.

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
| `pos`    | the C5 tag of the row it means, when the IPA alone does not choose a row, and otherwise empty |
| `note`   |                                                                                 |

```tsv
word	phrase	ipa	pos	note
wind	The wind had shifted	wɪnd		
tinged	purple-tinged	tɪndʒd		from tinge
again		əˈɡen		one word said two ways
that	always find that	ðæt	DT0	the demonstrative pronoun; spaCy tags it a conjunction
that	meant that sounds	ðæt	CJT	the conjunction; spaCy tags it a determiner
```

A respelling writes each occurrence of its word inside an occurrence of its phrase with the spelling of the row whose IPA it gives. With an empty phrase it writes every occurrence of the word that way, which suits a word whose two spellings are one word said two ways, such as again and against.

The phrase is matched against the analysis copy of each [run](latin2qs.md#the-structured-result): one line of plain text, or one block of markup. So a phrase is found across inline tags (`The <i>wind</i> had shifted`) and across hyphens (wind-rotor, purple-tinged), but not across the end of a block.

- The match ignores case, so one row covers a phrase at the start of a sentence and inside one.
- The phrase is normalized as the [analysis copy](latin2qs.md#the-analysis-copy) is: ’ and ʼ become `'`, ‘ becomes a backtick, “ and ” become `"`, the zero width space becomes a space, and the other format characters are dropped. Each space matches any run of whitespace.
- A phrase matches only where no letter, digit or underscore is directly before or after it, so `the wind` is not found in `bathe windows`.
- Occurrences of the phrase can overlap: the row for wind in `wind and wind` applies to all three winds of “Wind and wind and wind”.
- The word must be in its phrase as a whole word, or loading the file fails.
- The word can be a word of a [lexicon phrase](latin2qs.md#lexicon-phrases), which the converter otherwise merges into one token: lead singer, at present, re-read. Where a respelling with a phrase applies to such a word, the lexicon phrase is not merged there, and its other words are written as they are anywhere else. A respelling with an empty phrase does not reach inside a merged phrase.

The IPA must match the `ipa` of at least one of the word’s rows in the lexicon, or of its pronunciation rows, or be the IPA of the word’s form before “to”. When those rows all have one spelling, the IPA chooses the row, and `pos` is empty. A `pos` on such a row is an error when the fix-ups are compiled, so a row has a `pos` only where the IPA does not choose.

When the rows with that IPA have more than one spelling, `pos` names the one that is meant by its C5 tag, as the lexicon’s `pos` column or a pronunciation row’s `pos` writes it. Compiling the fix-ups fails when `pos` is empty, when no row with that IPA has that tag, and when the rows with that IPA and that tag still have more than one spelling. The only word in the lexicon whose rows with one IPA have different spellings is that /ðæt/: `DT0` is the demonstrative, written ·They·At·Tea, and `CJT` is the conjunction and the relative, written ·They·Tea, as its `AJ0` and `AV0` rows are. Two pronunciation rows of a fix-up word can share an IPA too, as the noun and the adjective of a word in -ful do, because the build spells that ending by the part of speech.

The chosen row’s spelling follows the options as any lexicon row does: the X-letter column when X-letters are on, and the Junior column at the Junior grade. So a `CJT` respelling of that is written ·They·At·Tea at the Junior grade, as every that is there.

The book build fails on a word whose tag-chosen spelling a second model reads another way, until a respelling decides it ([Books: doubtful words](books.md#doubtful-words)). The respelling can name the row the tag chose: it then changes nothing in the text, counts as used, and records that a person read the sentence.

A respelling is applied before the §III contraction layer and the [words before “to”](latin2qs.md#the-words-before-to), because it names the row that the occurrence means. The form of have, has, used, unused or supposed before “to” has no lexicon row, and a respelling names it by its IPA, with an empty `pos`: `hæf`, `hæs`, `juːst`, `ʌnˈjuːst` and `səˈpəʊst`. So “the shifts these people used to keep” with /juːzd/ is written ·Ye·Ooze·Zoo·Day and “the books he used to read” with /juːst/ ·Ye·Ooze·See·Tea, where the converter writes both spellings and reports the word as ambiguous, because a noun before the subject of used can be the object of use.

When several respellings apply to one word, the converter keeps the ones from the latest tier, and of those, the ones with a phrase if there are any. If the ones it keeps choose different spellings, the conversion raises `FixupError` naming both rows. Readings take part in the same choice ([readings.tsv](#readingstsv)).

### readings.tsv

| Column     | Meaning                                                                      |
| ---------- | ---------------------------------------------------------------------------- |
| `word`     | a word that means another word in some places                                 |
| `phrase`   | the text it occurs in, or empty for every occurrence                          |
| `headword` | the word it is read as, which the lexicon or a pronunciation row spells       |
| `note`     |                                                                              |

```tsv
word	phrase	headword	note
st.	Thomas St.	street	the lexicon reads St. as Saint, which is right in “St. Louis”
la	New Orleans, LA	louisiana	the state’s abbreviation in an address
w.	W. Longitude	west	a compass point; spaCy splits W. into W and a period
```

A reading writes each occurrence of its word inside an occurrence of its phrase as its headword is written, with the headword’s rows and the token’s tag, as an alias does. The piece’s `key` is the headword. Unlike an alias, a reading applies to a word the lexicon spells, and only inside its phrase. Unlike a respelling, the spelling it writes does not have to be one of the word’s own rows. The phrase is matched as a respelling’s is, and an empty phrase applies to every occurrence.

A reading with a phrase reaches a word inside a lexicon phrase as a respelling does.

A reading’s key can be a word that spaCy splits into several tokens, such as w., which spaCy splits into W and a period. The tokens are merged only inside an occurrence of one of the key’s phrases, or everywhere when one of its readings has an empty phrase, so in “W. Scott-Eliott” the initial W is not merged and is written as before.

A reading is applied where a respelling is, before the §III contraction layer and the forms before “to” ([Where fix-ups apply](#where-fix-ups-apply)). The namer dot of the word it writes is decided by the [usual rules](latin2qs.md#the-namer-dot), with the headword in place of the word: the headword’s names.tsv row or `NP0` pronunciation makes it a fix-up name, the headword is what is checked against the titles, and the initialism test compares the word’s letters with the headword’s spelling. So LA read as Louisiana is not an initialism, and takes the dot when spaCy marks it as a place, and St. read as Street is not a title.

Readings and respellings that apply to one word are chosen between together. The converter keeps the rules from the latest tier, and of those, the ones with a phrase if there are any. So a reading in a later tier decides a word that an earlier tier respells, and a reading with a phrase decides a word that a respelling in the same tier gives no phrase. If the rules it keeps are a respelling and a reading, readings with different headwords, or respellings that choose different spellings, the conversion raises `FixupError` naming two of them. A respelling and a reading with the same word and phrase cannot be in one tier, because they share a key.

A reading whose headword nothing spells is an error when the fix-ups are compiled. A headword that is the word itself, or a phrase that does not contain the word as a whole word, is an error when the file is loaded.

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

A capitalized occurrence of the word begins a name, and takes the namer dot, where spaCy marks no entity, unless it continues the name before it ([The namer dot](latin2qs.md#the-namer-dot)). A name that is also a common word in the lexicon, as God is, gives its dot to the first word of a capitalized epithet that it ends: “the ·Fish-God”, “·Great God of Khift” ([Epithets](latin2qs.md#epithets)). It also counts as a name after a title and after von. A lowercase occurrence is never a name. A pronunciation row with the tag `NP0` makes its word a name in the same way. The converter looks a word up in those rows before names.tsv, so a names.tsv row for such a word is never used and is reported as unused.

### titles.tsv

| Column | Meaning                                             |
| ------ | --------------------------------------------------- |
| `word` | a word that, capitalized, is a title before a name, or the words of a compound title, separated by single spaces |
| `note` |                                                     |

```tsv
word	note
major	a military rank
deputy inspector	a police rank of two words
```

These are added to the converter’s own list (`TITLES` in `latin2qs.py`). A capitalized title before a name takes the namer dot, and the name takes none, as the Manual puts the dot on the Mr of ·Mr Harold Jones. A compound title is matched where its words stand capitalized, each directly after the one before. It has one dot, on its first word, when a name follows its last word, and none when no name follows it, even when one of its words is a title on its own ([Titles](latin2qs.md#titles)). A row for a word or a compound title already in `TITLES` is an error when the fix-ups are compiled, and a compound title whose words are not separated by single spaces is an error when the file is loaded.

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

An initial followed by a period and then by the name is written with the row’s spelling, instead of as the name of the Latin letter. spaCy makes the period after a single capital letter a token of its own, and the period is copied as written. Whitespace tokens between the initial, the period and the name are skipped. An initial inside an element kept in Latin letters, or one that a respelling or reading applies to, is not written by the row, and the row does not apply to the name after it either. Neither is a letter of an [initialism written with periods](latin2qs.md#letters-and-initialisms), which is a capital letter joined to the next by a period with no space: with a row for H before p, the H of “H. P. Lovecraft” is written by the row, and the H of “a 40 H.P. engine” is the name of the letter. The spelling cannot contain `&`, `<` or `>`, as in [spellings.tsv](#spellingstsv).

An initial that a row writes begins a name, and follows the [namer-dot rules](latin2qs.md#the-namer-dot) as any word that begins a name does: it takes the dot only when it does not continue the name before it, because one name takes one dot. The name after it continues its name and takes no dot, whether a row writes that name or not: with a row for H before p and none for P, the P of “H. P. Robinson” is written as the letter’s name with no dot of its own. So with rows for H before A and for A before Wilcox, “H. A. Wilcox” is written with one namer dot, before the initial H: A is the name after the initial H, and Wilcox is the name after the initial A. In “Inspector John R. Legrasse”, with inspector a title, the dot is on the title, and John, the initial R and Legrasse take none, because R follows John, which spaCy marks as part of a person’s name.

### dots.tsv

| Column   | Meaning                                                  |
| -------- | -------------------------------------------------------- |
| `word`   | a word whose namer dot the rules get wrong in some places |
| `phrase` | the text it occurs in, or empty for every occurrence      |
| `dot`    | `yes`, `no` or `rules`                                   |
| `note`   |                                                          |

```tsv
word	phrase	dot	note
tale	The Tale of Inspector Legrasse	no	the first word of a chapter title
inspector	The Tale of Inspector Legrasse	yes	the title before Legrasse
eskimos		no	a nationality word, which spaCy marked as an entity
breton		rules	a surname in this book; cancels the collection’s row for the nationality word
```

Inside an occurrence of its phrase, a `yes` row gives its word the namer dot and a `no` row gives it none, whatever spaCy’s entities and the [namer-dot rules](latin2qs.md#the-namer-dot) would decide. A `rules` row gives its word back to those rules ([Cancelling a row](#cancelling-a-row)). An empty phrase applies to every occurrence.

The phrase is matched as a respelling’s is, with the same normalization and only at word boundaries, except in case: it is matched as the row writes it, because the capitals are what make a phrase a name. The row for Old in “Old Ones” applies in “the Old Ones” and not in “Old ones and young ones alike”, where the capital only begins the sentence, and the row for “Great Old Ones” does not apply in “Great old ones they were, the elms”. One letter can differ: where the phrase begins with a small letter, the text can have a capital there, so a row written `the Thing can not` also applies in “The Thing can not be described”. A phrase written with a capital first letter is found only with it. So a phrase copied from the start of a sentence is written with a small first letter, unless its first word is capitalized wherever it stands. The word is matched against the tokens as the converter has them after it merges the lexicon’s phrases and the fix-up keys that spaCy splits. A dots row does not merge tokens, because it does not change how a word is spelled.

A row also decides how the word after its word is dotted:

- A `no` row means the word is not part of a name for the word after it. A title with `no` does not make the name after it continue its name, and a word with `no` does not make a name word after it continue a name. A word after it that begins a name takes the dot, unless another rule makes it continue a name. A word after it that spaCy puts in the same entity does not begin a name, because it is not the entity’s first capitalized word, so it takes no dot either: a `no` row on the Mr of “Mr Harold Jones” leaves the name with no dot, and the Harold needs a `yes` row of its own.
- A `yes` row means the word begins a name. A word directly after it that begins a name continues that name and takes no dot, even when spaCy marks it as the start of an entity of its own. So in the chant “Ph’nglui mglw’nafh Cthulhu R’lyeh”, a `yes` row for Cthulhu needs a `yes` row for R’lyeh too, or R’lyeh would take no dot.

A row applies only to a word written in Quikscript. A `yes` row whose word is written in Latin letters, kept or unmatched, raises `FixupError` naming the row when the text is converted. A `no` row on such a word does nothing, for the word or for the word after it. A `yes` row applies only to a capitalized occurrence of its word, because a lowercase word never begins a name: the word of a row is a key, which matches the word in any case, so a row for they in “and They had” needs its phrase to say which they it means.

When several rows apply to one word, the converter keeps the ones from the latest tier, and of those, the ones with the longest phrase, counted in characters of the normalized phrase. An empty phrase is the shortest. So a row for a word inside a longer phrase decides it there: with rows for Old in “Old Ones” (`yes`) and in “Great Old Ones” (`no`), Old takes the dot in “the Old Ones” and none in “the Great Old Ones”. If the rows it keeps disagree, the conversion raises `FixupError` naming two of them. This is not the rule for respellings and readings, where rows with different phrases in one tier that choose differently are an error: a dot for a word inside a longer name is the usual case, and a respelling inside a longer phrase is not.

A `dot` that is not `yes`, `no` or `rules`, or a phrase that does not contain the word as a whole word, is an error when the file is loaded.

#### Cancelling a row

A row of an earlier tier is replaced only by a row with its key, and a `yes` or `no` row that replaces it still sets the dot itself. A collection-tier `no` row for the nationality word Breton is wrong in a book where Breton is a surname: with a `yes` row in the book’s tier, “Ronald Breton” has two dots, because a dots row sets its word’s dot whatever is before it. A `rules` row cancels instead. Where it applies and is kept by the choice above (the latest tier, then the longest phrase), no dots row decides the word: the namer-dot rules decide it, and it is not a word with a dots row for the word after it or for an [epithet](latin2qs.md#epithets). So `breton`, with an empty phrase and `rules`, in the book’s tier gives “Ronald Breton” its one dot, on Ronald, and a names.tsv row can then make Breton a name where it stands alone.

A `rules` row with a phrase cancels only inside the phrase. With a longer phrase it also takes one place out of a row of its own tier: with `yes` for Old in “Old Ones” and `rules` for Old in “Old Ones Road”, the street is decided by the rules. A `rules` row and a `yes` or `no` row that are both kept disagree, which raises `FixupError`. A `rules` row for a word that has no `yes` or `no` row in its own tier or an earlier one cancels nothing, and is an error when the fix-ups are compiled.

### exceptions.tsv

| Column   | Meaning                                                                                  |
| -------- | ---------------------------------------------------------------------------------------- |
| `check`  | the id of the check the row departs from, such as `initialism`                           |
| `word`   | the word the check reports, as a key: lowercase, with a straight apostrophe              |
| `phrase` | for a check about a place in the text, the text the word occurs in, or empty for every occurrence; for a check about a fix-up rule, empty |
| `reason` | why the check’s rule was not followed here, in a sentence a reviewer can check; not empty |

```tsv
check	word	phrase	reason
initialism	f.s.		the owner’s deliberate modernization of “4000-f.s.”, feet per second, which is written fps today
wide-respelling	again		again is one word said two ways, with one meaning, so one choice for every story loses nothing
```

A check compares what was written, or a fix-up row, with a convention, and fails on each departure from it. Most departures are mistakes, and a few are decisions. An exception records a decision: it waives the check for the departure it names, and its `reason` is the record of why, which the files otherwise would not have. The converter has no checks and applies no exception. The caller that runs the checks reads the rows, which are rules of the kind `exception` in `Fixups.rules`, and decides what each waives. The [book build](books.md#the-convention-checks) is such a caller, and its spec lists the checks and says what `word` is for each.

What a row waives depends on what its check is about:

- **A check about a place in the text**, such as `initialism`. The row waives the check’s finding for `word` inside an occurrence of `phrase`, which is matched against the run as a [respelling](#respellingstsv)’s phrase is, with the same normalization, in any case, and only at word boundaries. With an empty phrase it waives the finding for every occurrence of `word` in the texts its tier is read for. The phrase must contain the word as a whole word.
- **A check about a fix-up rule**, such as `wide-respelling`. `word` is the rule’s word, and the phrase is empty, because a rule is not an occurrence: a row with a phrase is an error. The row waives the check for the rules with that word in its own directory, which is its own tier. So the exception to a collection-tier rule is in the collection tier, beside the rule, and a book cannot waive a check of a rule that reaches every book.

`load_fixups(directories, checks=…)` takes the checks the rows can name, each with whether it is about a place in the text. With it, a row that names another check is an error, and so is a phrase on a row whose check is about a rule. Without it, as the transliterator’s command line loads the files, any id is read.

A row in a later tier replaces a row of an earlier tier with the same check, word and phrase. An exception is used when it waives at least one finding, which only the caller knows. `Fixups.unused()` returns every exception that the caller did not add to the used rules, and the book build fails on an exception that waives nothing as it fails on any unused rule, so a row is removed when the departure it records is gone.

## Keys that spaCy splits

A word key that spaCy splits into several tokens, such as f.s. (f. and s.) or Ph. D., is merged into one token before the pieces are written, as the lexicon’s phrases are. A reading’s key is merged in the same way, but only inside an occurrence of one of its phrases ([readings.tsv](#readingstsv)). The key is tokenized as written and in its capitalized forms, because spaCy’s tokenizer exceptions are case-sensitive: it keeps Ph.D. as one token and splits ph.d. into three. A match is merged only when it is spaced as the key is spaced.

## Where fix-ups apply

For each token, the converter takes the first of these that applies:

1. A token inside an element kept in Latin letters is kept. No fix-up changes it.
2. A respelling or a reading that applies to the token ([readings.tsv](#readingstsv) says which one decides it).
3. An initials row whose initial the token is.
4. A letter of an [initialism written with periods](latin2qs.md#letters-and-initialisms), which is written as the letter’s name whatever its tag.
5. The §III contraction layer, the halves of a contraction written apart, the possessive, the forms before “to” and ordinals, as without fix-ups.
6. A standalone letter.
7. The lexicon, by the key as written.
8. The word fix-ups (pronunciations, aliases, spellings and clitics), by the key as written.
9. The lexicon and then the word fix-ups, by the key with its accents folded. So a fix-up for résumé is used before the lexicon’s resume is looked up by the folded key. A word that is looked up by its folded key is looked up by it in names.tsv, the `NP0` pronunciation rows and titles.tsv too, so the row that spells it also makes it a name.
10. The affix fallback, which builds a word from a root the lexicon or a word fix-up spells. A word built with a prefix or a suffix is constructed, whichever kind of root it has. A fix-up root with -s added is matched, because the letter the -s takes follows from the root’s last letter alone: with a pronunciation row for hittite, Hittites needs no row of its own. A lexicon root with -s added stays constructed. The -s form of a fix-up name is a name too.
11. Unmatched, for a token with a letter in it, and copied otherwise.

The namer dot of every word written in Quikscript is then decided by the rules in [The namer dot](latin2qs.md#the-namer-dot), which use names.tsv, titles.tsv, initials.tsv, the `NP0` pronunciation rows, the headwords of readings, and the dots rows of the words before it. Last, a dots row that applies to the word replaces that decision.

## What counts as used

Each piece lists the rules that decided it in `Piece.fixups`, and `Transliteration.used_fixups()` joins them for a whole conversion. `Fixups.unused(used)` returns the rules in effect that are not in `used`, each with its file and line. A rule is used when it changed or decided a piece:

| Kind          | Used when                                                                                                      |
| ------------- | -------------------------------------------------------------------------------------------------------------- |
| pronunciation | a piece is spelled from the word’s rows (every row of the word counts), or an `NP0` row is used as a name row is |
| alias         | a piece is spelled from it. The headword’s pronunciation rows count too, when they spell it                    |
| respelling    | its phrase matched and it chose the row, even when the tag would have chosen the same row                      |
| reading       | its phrase matched and it decided the word. The headword’s pronunciation rows count too, when they spell it    |
| spelling      | a piece is spelled from it                                                                                     |
| clitic        | a piece is spelled from it. The stem’s pronunciation rows count too, when they spell it                        |
| name          | one of the namer-dot decisions below uses it                                                                   |
| title         | one of the namer-dot decisions below uses it                                                                   |
| initial       | it writes the initial: the initial is not kept in Latin letters and no respelling or reading applies to it     |
| dot           | its phrase matched and it set the dot of a word written in Quikscript, even when the namer-dot rules would have set the same dot; for a `rules` row, its phrase matched and it gave a word written in Quikscript back to the namer-dot rules |

A pronunciation, alias, spelling or clitic row is also used when its word is the root of a word the affix fallback builds, such as the hittite of Hittites or of unhittite.

A name, title or initial row is used for a namer dot only when the word’s dot would be different without it. Here a *name row* is a names.tsv row or a word’s `NP0` pronunciation rows, and a *title row* is a titles.tsv row. The [namer-dot rules](latin2qs.md#the-namer-dot) first decide whether a word begins a name, and a word that does not begin a name takes no dot whatever rows there are, so no row is used for it. For a word that begins a name, the rows used are these:

- **The word takes the dot.** If it is marked (the first capitalized word of a named entity of a kind that takes the dot, or an initialism), no row is used. Otherwise the rows that make it begin a name are used: its own name row, when it begins a name as a fix-up name; or, when it begins a name as a title or as von before a name, its title row if it has one, and the next word’s name row if spaCy does not tag the next word as a proper noun.
- **The word takes no dot because it is the name after an initial.** The initial row is used. It is also used for writing the initial. A standalone letter after an initial is such a name too.
- **The word takes no dot because the word before it has a `yes` dots row.** That row is used, and it is also used for setting the dot of its own word.
- **The word takes no dot because it is a name after a title.** The title’s title row is used, if it has one, which for a compound title is the row of the compound. The word’s own name row is used too when the word is marked and spaCy does not tag it as a proper noun. When the word is not marked, its name row is not used: without the row it would take no dot either. A word of a compound title after its first takes no dot in the same way, and the compound’s row is used.
- **The word takes no dot because it follows von, or a hyphen that follows part of a name.** After a hyphen, the row that makes the word before the hyphen part of a name is used: its title row, or its name row. No row is used after von, or when the word before the hyphen is in a named entity of a kind that takes the dot or is in `TITLES`.
- **The word takes no dot because the word before it is part of a name.** This applies only to a word that is not marked. The row that makes the word before it part of a name is used, as after a hyphen. The word’s own name row is not used, because without it the word would take no dot either.
- **The word takes the dot because it is the first word of an [epithet](latin2qs.md#epithets).** The name row of the fix-up name that ends the epithet is used: without it the first word would take no dot.
- **The word takes no dot because it is a word of an epithet other than its first.** For the fix-up name that ends the epithet, its name row is used only when the name is marked, because a name that is not marked would take no dot without the row either. For any other word, which begins a name by another rule, the name row of the epithet’s name is used.

An initial that an initials row writes begins a name because of that row, which is used for writing it in any case. When the initial continues the name before it and takes no dot, the rows used are those of the rule that makes it continue the name, as for any word. When a dots row applies to a word, it is the only rule used for the word’s dot.

So in `<i xml:lang="x-martian">Kukan</i> Sid`, with names.tsv rows for kukan and sid, Sid takes no dot and the kukan row is used, while the sid row is not: without it, Sid would take no dot either. A name that spaCy already dots everywhere is never used, and a title before a hyphen and a lowercase word (Major-general) is not used, because the lowercase word does not begin a name.

An exception is used when it waives a finding of the check it names ([exceptions.tsv](#exceptionstsv)).

A collection-wide rule is normally unused by any one text, so unused rules are a failure only for the most specific tier.

## Strict mode

With `--fixups`, `--strict` lists each unused rule on stderr after the unresolved words, one line each, with its file and line:

```text
books/fixups/aliases.tsv:6: unused alias “vise”
books/omnilingual/fixups/respellings.tsv:4: unused respelling “bows” in “swords and bows”
```

It exits with status 1 if any word is unresolved, or if any unused rule is from the last `--fixups` directory given. An unused rule from an earlier directory is listed but does not change the exit status. The rows of exceptions.tsv are checked for their form and are not listed, because this command runs no check that one could waive. An error in a fix-up file, rules that disagree about one word, or a `yes` dots row on a word written in Latin letters, ends the run with status 2 and a message that names the file and line. `--fixups` with a path that is not a directory is a usage error.

## Errors

`FixupError` is a `ValueError`. Its message begins with the file and line of the row at fault, or with the file when the whole file is at fault.

`load_fixups()` raises it for a file that is not one of the eleven, a file that is not UTF-8, a bad header, a row with the wrong number of fields, a key repeated within a tier, an empty or malformed column, a compound title whose words are not separated by single spaces, a phrase that does not contain its word, a reading whose headword is its word, a dot that is not `yes`, `no` or `rules`, a respelling’s `pos` that is not empty and not a C5 tag, a word key that is not lowercase or has a curly apostrophe, a spelling with an unknown letter name or with `&`, `<` or `>`, an IPA string the segment mapping cannot tokenize or that spells no Quikscript letter, pronunciation rows for one word that the converter table cannot combine, an exception whose `check` is not an id (lowercase words joined with hyphens) or whose `reason` is empty, and, when the caller gives the checks, an exception that names none of them or has a phrase its check does not take. The message names the row at fault: for a key repeated within a tier, the later row, and the earlier row it repeats; for rows that cannot be combined, the row with a C5 tag that `c5-to-penn.tsv` lacks, or the row whose Junior or X-letter spelling differs from an earlier row’s with the same spelling. For a file that is not UTF-8 it names the line of the first byte that cannot be decoded.

`Transliterator.compile()` raises it for rows that do not fit the lexicon: a word row for a word the lexicon spells, an alias’s or reading’s headword or a clitic’s stem that nothing spells, a respelling whose IPA matches no row, a respelling with no `pos` whose IPA matches rows spelled differently, a respelling whose `pos` is the tag of no row with its IPA or is given where the IPA alone chooses the row, a title the converter already has, and a `rules` dots row that cancels nothing.

The conversion raises it for rules that disagree about one word: respellings and readings that the converter keeps and that choose differently, and dots rows that it keeps and that disagree. It also raises it for a `yes` dots row on a word written in Latin letters.
