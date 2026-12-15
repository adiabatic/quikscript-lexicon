# The transliterator

This is the spec for [`src/qslex/latin2qs.py`](../src/qslex/latin2qs.py), which converts running Latin-alphabet English to Quikscript text ([issue #6](https://github.com/adiabatic/quikscript-lexicon/issues/6)). It is a port of ReadLex’s `latin2shaw.py` that writes Quikscript instead of Shavian, and it uses the lexicon that the build produces.

The architecture is upstream’s:

- spaCy tokenizes and tags the text.
- A phrase matcher merges entries that the tokenizer would otherwise split ([Lexicon phrases](#lexicon-phrases)).
- Each word is looked up in the [converter table](pipeline.md#the-converter-table), and the part-of-speech tag chooses between the spellings of a heteronym.
- Affix fallbacks construct words that the lexicon lacks.

The lookup values, the letter-class logic and the handling of the input are new. Anything not described below works as it does in `latin2shaw.py`.

Upstream reads the converter table from a file. This module reads [`lexicon/quikscript-lexicon.json`](../lexicon/quikscript-lexicon.json) and rebuilds the table from it at startup. The lexicon JSON contains everything the table is built from, so a separate file would only repeat its data. The rebuild adds a fraction of a second to startup.

## Running it

spaCy and its dependencies are large, so they are an optional extra (`qslex[translit]`). The package’s core dependencies are empty. The transliterator needs nothing else: the transformer model and PyTorch in the dev dependency group are for a check of the [book build](books.md#doubtful-words), and this module imports neither.

```sh
uv sync                                       # the dev group brings in qslex[translit], and what the book build's checks need
uv run python -m qslex.latin2qs < input.txt   # senior: X-letters and the §III contractions
uv run python -m qslex.latin2qs --junior input.txt
uv run python -m qslex.latin2qs --no-contractions input.txt
uv run python -m qslex.latin2qs --junior --x-letters input.txt
uv run python -m qslex.latin2qs --strict input.txt   # exits 1 if any word is ambiguous, constructed or unmatched
uv run python -m qslex.latin2qs --markup part.html   # reads input with no XML declaration or doctype as markup
uv run python -m qslex.latin2qs --strict --fixups books/fixups --fixups books/omnilingual/fixups book.xhtml
```

`--lexicon DIR` names a directory that contains `quikscript-lexicon.json`, for use outside the repository layout.

`--strict` writes the output as usual, then lists every word a proofreader has to check on stderr ([Strict mode](#strict-mode)).

`--fixups DIR` reads a directory of fix-up files, which correct the output with data: pronunciations of words the lexicon lacks, respellings of heteronyms in context, names, titles and more. Repeat it for each tier, from the most general to the most specific. [`docs/fixups.md`](fixups.md) describes the files.

Input that begins with `<?xml`, `<!doctype` or `<html`, in any case and after any byte order mark and whitespace, is read as markup ([Markup](#markup)). Any other input is read as plain text and converted line by line. `--markup` reads the input as markup whatever it begins with, which is how to convert a fragment, and `--no-markup` reads it as plain text.

The CLI reads files and standard input as UTF-8 bytes and writes standard output as UTF-8 bytes, with no newline translation in either direction, so `\r\n`, `\r` and `\n` line endings are written as the input has them.

## The output is the input with its words replaced

The converter replaces each word with its spelling and copies everything else from the input as written: markup, whitespace of every kind, quotes, dashes, ellipses, digits and symbols. The exceptions are listed in [What is not copied](#what-is-not-copied). Joining the input text of every segment of the [structured result](#the-structured-result) gives back the input exactly.

The converter does not educate punctuation. It expects typographic input, with curly quotes, real dashes and ellipsis characters, as edited text such as Standard Ebooks’ has. Straight quotes, `--` and `...` are copied as they are, like any other character that is not part of a word.

### What is not copied

These are all the places where a character of the input that is not a letter of a word is not written out as it is:

1. **Characters inside a word written in Quikscript** are replaced by the word’s spelling: the apostrophe of don’t, the hyphen of a hyphenated lexicon entry, the period of an abbreviation such as Mr. or a fix-up’s f.s., and any format character inside the word, such as a soft hyphen. The spelling writes its own ’ where the Manual keeps one ([Apostrophes](#apostrophes)). An abbreviation that ends a sentence takes the sentence’s period with it, except in markup that marks it as the end of its clause ([Markup](#markup), [Known limitations](#known-limitations)).
2. **The apostrophe of a plural possessive** (the dogs’ dinner) is dropped, because the Manual writes the possessive with no apostrophe. A ’ that closes a ‘ earlier in the same run is a quotation mark and is copied ([Punctuation](#punctuation)).
3. **Parentheses** `(` and `)` become the Manual’s angled parentheses ([Punctuation](#punctuation)).
4. **Markup inside a word** written in Quikscript is moved to directly after the word ([A tag inside a word](#markup)). `Transliteration.moved_markup()` lists these places.
5. **The input between the words of a lexicon phrase** is replaced by the spelling when the spelling does not have a part for each word, such as uh huh, which the lexicon spells as one word ([A phrase of several words](#markup)). `Transliteration.rewritten()` lists these places and those of item 4.

The converter also adds characters that are not in the input: the namer dot, and in the marked output the marks ⚠️, ✢ and ⬌.

### The analysis copy

spaCy does not tokenize the input itself. It tokenizes an analysis copy of each line or block, in which only the characters that change how spaCy tokenizes or tags are replaced:

- ’ and ʼ become `'`, and “ ” become `"`. spaCy’s tokenizer exceptions (n't, 'll, o'clock) and the text its tagger was trained on use straight quotes. So don’t, written with a curly apostrophe, matches don't in the phrase list.
- ‘ becomes a backtick. In this project’s input ‘ is an opening quote and never an apostrophe. spaCy splits a backtick from the word after it and tags it as an opening quote, while as `'` it would be tokenized as the start of a clitic or an aphetic word: ‘s’ as 's, ‘em as 'em, ‘Twas as 'twas.
- Whitespace outside ASCII (the no-break space, the thin and hair spaces, and the rest) and the zero width space become a space. spaCy makes any whitespace other than one U+0020 a token of its own, which would separate Dr. from the name after a no-break space.
- The other format characters, Unicode category Cf, are dropped: the word joiner, the soft hyphen, the zero width no-break space and the direction marks. Standard Ebooks puts word joiners beside dashes and ellipses, and spaCy would keep them in the word’s token.
- In markup, character references are decoded, markup is dropped, a `<br>` start tag counts as a space, and whitespace is collapsed to single spaces with any leading whitespace dropped, as a browser displays it. A reference that stands for several code points, such as `&fjlig;` for f and j, gives all of them.

Each character of the analysis copy comes from one character or one character reference of the input, so every token maps back to a span of the input. spaCy splits a few references that stand for a symbol and a combining mark, such as `&nvlt;`, into two tokens, and the converter merges those tokens into one. A format character inside a word that is written in Quikscript is replaced along with the word. Anywhere else it is copied.

In plain text, spaCy makes a whitespace token of a second space or a tab. The rules that use the words before and after a word skip these tokens: the [namer dot](#the-namer-dot), the initials fix-ups, the forms before “to” and the halves of a contraction written apart. So `Mr.  Smith` with two spaces, or with a tab, is written as `Mr. Smith` is.

Upstream put spaces around square brackets before tokenizing, so that a bracket split from the punctuation beside it. The converter cannot change the text it writes, so it gets the same tokens from a tokenizer rule that splits a square bracket from any punctuation next to it. A second rule splits a single quote from a dash beside it, because spaCy strips quotes only from the ends of a whitespace-separated chunk, and in said—‘no’ the quote after the dash would otherwise stay on the word.

### Accent folding

The lexicon is looked up by a key: the token in lowercase, with ’ changed to `'`. When the key has no lexicon row, the converter folds its accents and looks the folded key up, so café is looked up as cafe and naïve as naive. Folding decomposes the key with Unicode NFKD and drops the combining marks, which also splits compatibility ligatures: ﬁnal is looked up as final. A short table covers the letters that have no decomposition, with the spelling English uses for each in borrowed words and names: æ ae, œ oe, ø o, ß ss, ł l, đ d, ð d, þ th. A word with a character outside ASCII that is not a letter or a combining mark is not folded, so ™ and ² never turn into letters.

A word that the lexicon has with its accent, such as façade or encyclopædia, is looked up as written. When the key is folded, the affix fallback uses the folded key too, and the piece records it as its key. The [namer-dot rules](#the-namer-dot) look the word up by the same folded key in the fix-up names and the titles, so a word that takes a row’s spelling through folding takes its name role too: with an `NP0` pronunciation row for celeste, “Céleste came in” has the dot that “Celeste came in” has.

## Markup

Markup is read by a scanner written for this module instead of a parser, so that everything except words is copied byte for byte and malformed input is converted instead of refused. Tags, attributes, comments, processing instructions, CDATA sections and the doctype are copied unchanged. A `<` that does not begin a tag or other markup is read as text. As in HTML, an attribute can follow a quoted value with no whitespace between them (`<p class="a"title="b">`). `MarkupRules` holds the four settings below, and `Transliterator.transliteration(text, rules=…)` takes it.

The scanner follows the tags as they are written. An element ends at its own end tag, or at the end tag of an element that contains it. HTML that relies on end tags being left out, such as a `<p>` that the next `<p>` closes or an `<li>` that the next `<li>` closes, is not supported: HTML’s rules for omitted end tags are not applied, so the language of such an element, and whether its text is kept in Latin letters, lasts until an explicit end tag closes it.

**Blocks.** The text of a block, including the text inside its inline elements, is tokenized as one spaCy Doc, so tagging, phrase matching, named entities and the lookahead of have to all work across inline tags. In `said <abbr>Mr.</abbr> Bennet`, Mr. gets its namer dot, and in `He has to <em>read</em> it`, has is spelled as in have to. The inline elements (`INLINE`) are the phrasing elements of HTML that hold running text, with the obsolete ones that old files still use: a abbr acronym b bdi bdo big br cite code data del dfn em font i img ins kbd mark q s samp small span strike strong sub sup time tt u var wbr. The start or end tag of any other element ends the block. A `<br>` does not end the block, and counts as a space between words. A comment inside a block does not end it either.

**Content that is not converted.** The content of `<script>` and `<style>` is copied unchanged and is not scanned for tags. `skip` names more elements whose content is copied unchanged. It is empty by default, so `<title>` is converted. A caller converting a whole XHTML file can add head.

**Text kept in Latin letters.** `keep_latin` is called with each element’s name and attributes, and decides whether the element’s text is kept in Latin letters. The default, `lang_is_not_english`, keeps an element whose `xml:lang`, or `lang` when it has no `xml:lang`, has a primary subtag other than en. The primary subtag ends at a hyphen or an underscore, so `en_US` is English. In input that does not begin with an XML declaration, attribute names are matched in any case, as HTML matches them, so `LANG="fr"` is a `lang` attribute. XML matches them by case. Standard Ebooks marks foreign and invented words this way, as in `<i xml:lang="x-chthonic">Cthulhu fhtagn</i>`. An element with neither attribute takes the decision of the element that contains it, so an English span inside a French passage is converted. Kept text is still part of its block’s Doc, so the words around it are tagged in context. Each of its tokens is copied as written, with status `KEPT`, no namer dot and no mark, and strict mode does not report it. A token with any character inside a kept element is kept whole.

**An abbreviation that ends a clause.** spaCy makes an abbreviation and its period one token, and the spelling of Mr. or of a fix-up’s p.m. has no period. Where the abbreviation ends a sentence, its period is also the sentence’s, and the spelling would replace it. `ends_clause` is called with each element’s name and attributes, as `keep_latin` is, and says whether the element holds such an abbreviation. The default, `class_is_eoc`, is true for an element whose `class` has eoc, “end of clause”, which is how Standard Ebooks marks one: `<abbr class="eoc">p.m.</abbr>`. A word written in Quikscript whose token ends with a period inside such an element, and whose spelling does not, is written with a period after its spelling, in every alternative. The period is part of the piece’s spelling. A token whose period is a token of its own, such as etc., and a spelling that ends with a period, such as a spellings.tsv row for an initialism, are written as they are anywhere else. An element inside such an element is one too.

**A tag inside a word.** The Quikscript replaces all of a word’s letters, so a tag between them, as in `<b>T</b>he`, cannot stay where it was. The converter writes such markup directly after the word and its mark, in its original order: `<b>T</b>he` becomes `<b>·They</b>`. The word takes the formatting of its first letter. No tag changes its order, so the output is well-formed whenever the input is. The piece records the moved markup in `markup`, and `Transliteration.moved_markup()` lists every such piece, so a caller can fail on them. A word written in Latin letters (unmatched, kept or copied) is copied with its markup in place.

**A phrase of several words.** The lexicon’s phrases, such as a little, are merged into one token ([Lexicon phrases](#lexicon-phrases)). When the phrase’s spelling has one space-separated part for each word, the parts are written one by one in place of the words, and the input between the words is copied, whatever it is: `a&#160;little`, a line break and indentation, or `a <b>little</b>`. So no whitespace is replaced and no markup is moved, and the piece lists the words in `words`. Otherwise, as for uh huh, which the lexicon spells as one word, the spelling replaces the whole phrase: the markup between the words is moved after it, and the whitespace, character references and format characters between them are replaced. The piece records those in `replaced`. The same happens when a word of the phrase other than the last has markup inside it, or when an ambiguous phrase has markup between its words. `Transliteration.rewritten()` lists every piece whose `markup` or `replaced` is not empty.

The output of well-formed XHTML is well-formed XHTML with the same elements and attributes.

## Lexicon phrases

The lexicon’s [phrase list](pipeline.md#qs_converter_phrasestxt) names the entries that a tokenizer has to match whole: a contraction such as don't, a hyphenated word such as Cro-Magnon, and a phrase of several words such as a little or lead singer. The converter merges each match into one token and writes it with the entry’s spelling. [A phrase of several words](#markup) says how the input between the words is kept.

The lexicon spells a phrase of several words from the phrase’s own IPA. That IPA decides a word whose rows differ in pronunciation: the lead of lead singer is /liːd/, where the noun lead alone is ambiguous, so the phrase is written with one spelling. Two things do not follow from the phrase’s IPA, and the converter decides those for the words of a phrase as it does for a word that stands alone.

- **The §III contraction.** A phrase’s spelling never has a contraction, because the build writes none into a spelling column. With the [contraction layer](#the-grade-and-the-two-facilities-it-defaults) on, each part of a merged phrase whose word the layer contracts is replaced by the contraction. So a little is ·Utter ·Low·It·Low, as the Manual’s Parental Advice passage writes it, where the lexicon’s phrase has ·Low·It·Tea·Low, and the little of a little more is the same ·Low·It·Low, where the lexicon’s phrase has ·Low·It·Tea·Utter·Low. Three conditions limit this:
  - The spelling has one space-separated part for each word of the phrase.
  - spaCy does not tag the merged phrase as a proper noun or put it in a named entity of a kind that takes the namer dot, which is the layer’s condition for a single word. The on of Radcliffe on Trent stays ·Ox·No.
  - The word’s row in `contractions.tsv` has no tag. The rows with a tag are those of that, and a word inside a merged token has no tag of its own.

  A hyphenated entry is one word, not a phrase of several, and keeps the lexicon’s spelling.
- **A choice between rows with one IPA.** The two spellings of that both have the IPA /ðæt/, and the word’s tag chooses between them. A phrase’s IPA does not, so the lexicon gives every phrase that contains that the demonstrative’s spelling, ·They·At·Tea. A phrase is therefore left as separate words when nothing but such a choice distinguishes it from its words written apart. All of these must hold:
  - The phrase has one converter row, whose spelling has one part for each word, in each of the three spelling columns.
  - Each word has lexicon rows of its own, and one of them is spelled as the word’s part of the phrase is.
  - Every row of each word has the IPA of a row that is spelled as that part is.
  - At least one word has two spellings for one IPA.

  Six phrases meet them: except that, given that, now that, save that, so that and that is. `Transliterator.phrases` is the lexicon’s list, and `Transliterator.merged_phrases` is the list without these six. Their words are separate tokens, so each is written as it is anywhere else: so is the contraction ·See, and that is written by its own tag, as the conjunction’s ·They·Tea in “so that the ends met” and in “an item that is in the public domain”, and as the demonstrative’s ·They·At·Tea in “That is why”. A [respelling](fixups.md#respellingstsv) reaches such a that, as it reaches any word, where the tagger is wrong.

  The build lists these six because it compares a phrase’s spelling with its words’ fallback spellings joined, and the fallback of a word with two spellings is both of them, so a phrase with such a word never composes ([the phrase list](pipeline.md#qs_converter_phrasestxt)). The same is true of lead singer, at present and a bit. Those stay merged, because a row of lead, present or a has another IPA, and the phrase’s IPA is that of one row only.

A fix-up can also leave a phrase unmerged. A merged phrase is one token, so a [respelling](fixups.md#respellingstsv) or a [reading](fixups.md#readingstsv) for one of its words would never find that word. Where such a rule with a phrase applies to a word of a lexicon phrase, as a whole word, the phrase is not merged there: its words are separate tokens, each written as it is anywhere else, and the rule decides its word. With a respelling for lead in “lead singer bowed”, “the lead singer bowed” has the tokens lead and singer, and “the lead singer sang” has the phrase. A rule with an empty phrase applies to its word where it stands as a token of its own, and leaves every phrase merged, because it was not written for any one place. A rule keyed by the phrase itself, such as a respelling for re-read, decides the merged token.

## The grade, and the two facilities it defaults

The output is controlled by a grade and two independent switches:

- The grade is `--senior` (the default) or `--junior`.
- The switches are `--x-letters` / `--no-x-letters` and `--contractions` / `--no-contractions`.

A switch that is not given takes its value from the grade:

| Given      | `qs_junior` | `qs_x` | §III contractions |
| ---------- | ----------- | ------ | ----------------- |
| nothing    | —           | ✓      | ✓                 |
| `--senior` | —           | ✓      | ✓                 |
| `--junior` | ✓           | —      | —                 |

Senior is how a fluent writer writes, so by default it uses the X-letters and the contractions. Junior is the first stage, so by default it uses neither.

The grade sets defaults and does not forbid either facility. The Manual’s Note on p.25 says that the Sections II and III facilities “are of course impossible as a first stage in children’s writing”. That is advice about teaching children, and it does not limit what a converter may write. So `--junior --x-letters` and `--junior --contractions` are both accepted. The only combination the CLI rejects is `--senior --junior`, which argparse rejects because the two flags are mutually exclusive.

Each of the two sparse columns falls back to `qs` where it is empty, as the [column model](pipeline.md#the-converter-table) specifies:

- `qs_x` is used when the X-letters are on.
- `qs_junior` is used when the grade is Junior.

`--junior --x-letters` therefore uses both columns. No converter row has both columns, so no row needs a rule for choosing between them. An X-letter needs an x in the word, and none of the Junior differences has one.

The §III contraction layer uses the word list in `contractions.tsv`. The build does not write that list into any spelling column. The layer works on whole words:

- It replaces a listed word with its contraction.
- It attaches clitics to a contracted stem: she's = ·She·Zoo, we'll = ·Way’·Low.
- It applies `n't` to a listed stem whose `n't` form is not itself listed: shouldn't = ·She·Day·No·Tea.
- It replaces a listed word inside a merged phrase of several words: the little of a little ([Lexicon phrases](#lexicon-phrases)).

It never contracts a proper noun or a token inside a named entity of a kind that takes a namer dot, so Will Smith keeps his name.

The three `that` rows in `contractions.tsv` have C5 tags, which `c5-to-penn.tsv` maps to Penn tags. So only the non-demonstrative `that` contracts, and the senior column already spells that one ·They·Tea.

One row is accepted but never written. done = ·Day·No comes from a specimen passage rather than a rule: the No-how passage spells done out in full and then writes ·Day·No at its second occurrence. The checker accepts ·Day·No, but this layer leaves done as ·Day·Utter·No.

Words that the affix fallback constructs use the same column choice, because the root’s row is looked up with the same column preference.

Letter names do not. The standalone-letter reading and the initialism test both read the `qs` column. So a standalone *x* is always ·Et·Key·See, and the ·Excite X-letter appears only inside words.

## Letter classes, and no epenthetic vowel

Upstream has three Shavian letter classes. They decide whether a suffix is voiced and whether an epenthetic 𐑩 is inserted before it. The Manual has no epenthetic vowel: [§ Terminal -es, -ed](https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#terminal-es-ed) omits the separating vowel between its seven pairs. So this port uses two classes:

- **Sibilants** ·See ·Zoo ·She ·J’ai ·Cheer ·Jay: a following possessive or plural is a bare ·Zoo with nothing before it. Mr Jones's = ·May·Roe ·Jay·Owe·No·Zoo·Zoo, “with one name-dot, no apostrophe”.
  - ·J’ai is not in the Manual’s seven pairs. The corpus writes garages with a bare ·Zoo after ·J’ai, so it is treated as a sibilant too.
- **Voiceless finals** ·Pea ·Tea ·Key ·Fee ·Thaw ·See ·She ·Cheer ·Loch: a constructed -s devoices to ·See (cups, mates, racks). This matches upstream’s `s_follows` wherever the corpus was checked.
- Everything else, vowels included, takes a voiced ·Zoo.

The classes apply only where the transliterator builds a form itself, such as a possessive clitic or a constructed plural. Inside the lexicon, ReadLex’s IPA already gives the voicing.

## Apostrophes

The transliterator follows the rule that [`docs/word-signs.md`](word-signs.md#contractions-possessives-and-the-apostrophe) derives from the Manual’s own practice. The rule is not phonological. The apostrophe is kept where the clitic’s letters could be misread as a continuation of the word.

| Class                       | Written                                      | Example                                                      |
| --------------------------- | -------------------------------------------- | ------------------------------------------------------------ |
| possessive `'s`, `s'`       | solid, apostrophe dropped, class-conditioned | Jack's = ·Jay·At·Key·See                                     |
| verbal `'s`                 | solid                                        | it's = ·It·Tea·See                                           |
| `n't`                       | solid                                        | wasn't, can't                                                |
| `'d` `'ll` `'m` `'re` `'ve` | apostrophe kept                              | they'll = ·They·Eight’·Low                                   |
| aphetic `'t...`             | leading apostrophe kept                      | 'twas = ’·Tea·Way·Utter·Zoo, ’·Tea·Way·Ox·Zoo in junior      |

A ’ that closes a ‘ earlier in its run is a quotation mark, not the apostrophe of a possessive, and is copied ([Punctuation](#punctuation)).

The corpus’s spellings have no apostrophes. For the classes that keep one, the transliterator reinserts it: when a dictionary spelling ends in the clitic’s own letters, ’ is placed before those letters. This turns the lexicon’s ·They·Eight·Low into the Manual’s ·They·Eight’·Low. It does this at both grades. The Bo-peep specimen, which keeps the apostrophe, is Junior text.

## The namer dot

The namer dot is U+00B7, per [quikscript.net/namer-dot-usage](https://www.quikscript.net/namer-dot-usage/) and the Manual’s “Three name-dots suffice”. A name gets one dot before its first word and none on the words after it.

The entity logic is ported from upstream:

- spaCy’s named entities of the kinds that name things get a dot.
- A PERSON entity is extended to include a title before it.
- A leading “the” is left outside the entity.

This reproduces the Manual’s specimen: At ·Rome, ·Jack met ·Mr Harold Jones.

spaCy misses names, and it marks some lowercase words as names (magenta, plaza and bison in Piper’s *Omnilingual*, [issue #51](https://github.com/adiabatic/quikscript-lexicon/issues/51)). The rules below were first written for the Quikscript edition of *Omnilingual*, and are now part of the converter. A *title* is a word in `TITLES` or in a [titles.tsv](fixups.md#titlestsv) fix-up, written with a capital, or the words of a compound title in either ([Titles](#titles)). A *name* is a word spaCy tags as a proper noun (NNP or NNPS), an initial that an [initials.tsv](fixups.md#initialstsv) row writes, or a capitalized word in a [names.tsv](fixups.md#namestsv) fix-up or with an `NP0` [pronunciation](fixups.md#pronunciationstsv). A word is *part of a name* when it is in a named entity of a kind that takes the dot, is a title, or is a fix-up name. A word that a [reading](fixups.md#readingstsv) writes is looked up by its headword in `TITLES`, the titles, the names and the `NP0` rows, so St. read as Street is not a title. A word that is spelled by its [folded](#accent-folding) key is looked up there by that key. A proper-noun tag alone does not make a word part of a name, because spaCy tags many capitalized words NNP at the start of a sentence, such as the Old of “Old Selim”.

A word written in Quikscript takes the dot when it begins a name and does not continue the name before it. A word *begins a name* when either of these holds:

- It is capitalized, and it is the first capitalized word of a named entity of a kind that takes the dot, or it is an initialism. A lowercase word never begins a name this way, even at the start of an entity. When spaCy marks “no Rosetta Stone” as an entity, the dot goes on Rosetta. Such a word is *marked*.
- It is not marked, and it is a title before a name, von before a name, an initial that an initials.tsv row writes, or a fix-up name.
- It is not marked, and it is the first word of an [epithet](#epithets).

A word that begins a name continues the name before it, and takes no dot, in these cases, which are checked in this order:

1. It is the name after an [initial](fixups.md#initialstsv) that a fix-up writes.
2. The word before it has a `yes` [dots.tsv](fixups.md#dotstsv) row, which makes that word begin a name.
3. It is the name after a title that is [before a name](#titles), or a word of such a title after its first. The title has the dot, on its first word: Dr. Dane is ·Dr. Dane, where spaCy marks no entity, and Second Mate Johansen is ·Second Mate Johansen.
4. It follows von, or a hyphen that follows part of a name: Selim von Ohlmhorst, Crò-Magnon.
5. It is not marked, and the word before it is part of a name. The first word of a title before a name is an exception when the word before it [ends the name before](#titles).
6. It is a word of an [epithet](#epithets) other than its first word. The epithet’s first word has the dot.

A word that does not begin a name takes no dot. The words before and after a word are found without counting whitespace tokens ([The analysis copy](#the-analysis-copy)). [Fix-ups: What counts as used](fixups.md#what-counts-as-used) says which fix-up rules each of these decisions credits.

An initial that a fix-up writes follows these rules as any word that begins a name does, because one name takes one dot. So it takes the dot only when it does not continue the name before it: in “H. A. Wilcox”, with rows for both initials, the dot is on the H, and the A is the name after the initial H; in “Inspector John R. Legrasse” the dot is on the title, and the R continues the name that John is part of.

A [dots.tsv](fixups.md#dotstsv) row that applies to a word sets its dot after these rules, whatever they decided. A word with a `no` row is not part of a name and not a title for the word after it, and a word with a `yes` row begins a name for the word after it, as rule 2 says. A word that a `rules` row gives back to these rules is decided by them as a word with no row is.

### Titles

A title is one word (Dr., Captain, and with a titles.tsv row Inspector) or a *compound title* of several words (second mate, lieutenant colonel, police inspector). `TITLES` has both kinds, and so can titles.tsv. A compound title is found where its words stand capitalized, each directly after the one before, with no hyphen between them. A word is taken as a word of the longest compound title it fits, and of two of one length the one that begins first, and it is then not a title on its own.

A title is *before a name* when the word after its last word is a name, with one exception, for a title of one word that the lexicon also has as an adjective, as it has major: a word after it that is in a named entity spaCy labels GPE or LOC, that the lexicon has, and that is not a fix-up name, is a place, and the title is the adjective. So the Major of “Major London banks failed” takes no dot, and London keeps its own. spaCy also gives those labels to surnames, with the title outside the entity, as in “Colonel Wyndham” and “Lord Koreff”, which is why the exception is no wider: the label counts only after such a title and for a word the lexicon has, and a names.tsv row makes a surname such as London a name whatever its label.

- **One dot, on the first word.** A title before a name begins a name, and the dot goes on the title’s first word: ·Police Inspector Cassidy, ·Flight Lieutenant Brown, ·Second Mate Johansen. This is the owner’s ruling that a name has one dot, on its first word ([`books/README.md`](../books/README.md#conventions)).
- **No name, no dot.** A title that is not before a name begins no name, and neither does any word of it. The Colonel of “the Lieutenant Colonel was absent” is tagged as a proper noun, and the title Lieutenant alone would take the dot from that tag. Lieutenant colonel is a compound title with no name after it, so neither word takes one. The same holds for “the Inspector General”, “the Major General inspected”, “the Lieutenant Governor presided” and “the Colonel Commanding”. spaCy’s entities can still mark such a title.
- **A title after a title.** A title of one word directly after another title is the name after it, by case 3: the Sir of “Colonel Sir Percy Wyndham” takes no dot. A surname that is also a title word, such as the King of “Mr. King”, is a name after its title in the same way.
- **A title after a name.** The first word of a title before a name begins a name of its own when the word before it *ends the name before*: it is a punctuation mark, or a capitalized word that the lexicon does not have as a common word. spaCy marks “Princeton Dr. Tobey” as one organization in “At Princeton Dr. Tobey lectured”, and both Princeton and Dr. take the dot. A capitalized word that the lexicon also has as a common word can be the first word of the title’s own name, as in “Ranger Captain Nelson” and “the Great Lord Safar”, which spaCy marks whole, so the title continues that name and the dot stays on Ranger and on Great. After a lowercase word inside a name, such as the “the” of “the Northwest Continent of the Major Land Mass”, the title continues the name too. A name that holds a titled name after a word that is only a proper noun, such as “Alfred Lord Tennyson” written with no comma, gets two dots by this rule, and a dots.tsv row decides it.

The compound titles in `TITLES` are ranks of two words that are in general use. A titles.tsv row adds one that a book has.

### Epithets

A capitalized God inside the capitalized epithet of a being does not take the dot, and the epithet’s first word does: “Dagon, the ·Fish-God”, “the ·Unknown God of the Dead”, “Fasif, ·Great God of Khift”, “Mogga, ·Fire-God of Dool”. This is the owner’s ruling ([`books/README.md`](../books/README.md#conventions)), and it follows from one name taking one dot, on its first word.

An *epithet* is a fix-up name and the run of *epithet words* directly before it, when all of these hold:

- The fix-up name is a word the lexicon also has as a common word: one of its lexicon rows has a part of speech other than `NP0`. God is one, with a noun row, and it is a name because of its names.tsv row. Abdul, Selim and Cthulhu are not: the lexicon has such a word only as a proper noun, or does not have it. A capitalized word before a name of that kind is treated as another word of the sentence and not as part of the name, so in “the mad Arab ·Abdul Alhazred” the dot stays on Abdul. A word with an `NP0` pronunciation row is one the lexicon lacks, so in practice the name is a names.tsv word.
- An *epithet word* is a token of two letters or more, all of them letters, that begins with a capital, is not kept in Latin letters, and has no dots.tsv row that applies to it. One-letter words are left out because O and I are capitalized wherever they stand (“hear us, O ·God”).
- Each epithet word is followed by the next word of the epithet directly, or with one hyphen between them. The run is taken back from the name for as long as the word before is an epithet word, so the epithet of “the Dark Silent God” begins at Dark.
- No dots.tsv row applies to the name. A row on the name or on a word before it turns the rule off there, and the rows then decide.
- The token before the epithet’s first word is a word, a comma or a semicolon. A token is a word here when it has a letter or a digit. At the start of a run, and after any other punctuation mark, such as a period, a dash or an opening quotation mark, the capital of the first word can be the capital that starts a sentence or a quotation, and then it says nothing about the word. So in “Oh God, what a night!”, “Thank God he came.” and “‘Good God!’ he cried.” there is no epithet, and God takes the dot.

The first word of an epithet begins a name, and takes the dot unless one of the cases above makes it continue the name before it. No other word of the epithet takes a dot, by case 6: the fix-up name takes none, and neither does a word between the two that would begin a name by another rule, such as the Lord of “the ·Almighty Lord God”. The rule uses the capitals and the tokens named here, and not spaCy’s tags or entities. It decides the dots of the epithet’s own words only: in “the Unknown God of the Dead”, spaCy marks Dead as an entity, and a dots.tsv row has to take that dot away.

A fix-up name with no capitalized word before it is not in an epithet and takes the dot by the rules above, at the start of a sentence too: “·God knows”, and “·God of the sea, hear us”, where the capital of God may only start the sentence. The converter cannot tell that case from the name, and a dots.tsv row decides it. The same holds for an epithet that begins a sentence or a quotation (“Great God of Khift, hear us”), where the dot stays on God.

### Letters and initialisms

Two rules are new, because Shavian marks these cases differently or not at all:

- **A standalone letter is dotted.** “To refer to a letter in Quickscript, it is written with a name-dot” ([§ Punctuation etc.](https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#punctuation-etc)). A single-letter token gets the dot and is spelled as the letter’s name, from the SYM row where the converter has one. The pronoun I, the article a and the vocative O are words and are not dotted. A letter that continues a name takes no dot, because the name already has one: the X of Mr. X and of Malcolm X is written as the letter’s name with no dot of its own. A letter continues a name when the word before it is part of a name, or is a title and the letter is tagged as a proper noun, which is the condition under which the title takes the dot.
- **An initialism gets one dot.** The Manual and quikscript.net say nothing about initialisms like BBC, and Shavian’s ⸰ marker has no Quikscript equivalent. This project’s decision is to treat an initialism as a name: a token in capitals whose spelling is a run of letter names gets one namer dot. The test splits the token into single letters and compares the letters’ spellings with the token’s spelling. So a word in capitals that is not an initialism is not dotted, and an acronym pronounced as a word, like NASA, is dotted only when spaCy marks it as an entity.
- **An initialism written with periods gets one dot too.** It is two or more single capital letters, each joined to the next by a period with no space on either side: U.N., A.A.S., H.P. spaCy makes a token of each letter and of each period. Each letter is written as the letter’s name, whatever its tag, so the A of U.S.A. is not the article and the I of I.Q. is not the pronoun. The periods are copied. The first letter takes the dot, and the others take none. The first letter follows the rules of a standalone letter, with one difference: it takes the dot after a word that is part of another name, as the H of “Army H.Q.” does, because an initialism is a name of its own. The initials of a person’s name are written with a space after each period (H. P. Lovecraft), so they are not an initialism: each is a standalone letter, or is written by an [initials.tsv](fixups.md#initialstsv) row.
- **A token in capitals with a period after each letter is an initialism whatever its spelling.** A fix-up key merges such a token (A.A.S. with a spellings.tsv row for a.a.s.), and spaCy keeps a few whole (N.Y.). It is marked, as a word in capitals whose spelling is its letters’ names is, so it takes one dot unless it continues a name by cases 1 to 4. The period after the last letter can be missing. A token that a [reading](fixups.md#readingstsv) writes is tested by its headword’s spelling alone, because the reading says it is another word.

The converter cannot know the words an initialism stands for, so it writes the names of the letters. The book build’s [convention](../books/README.md#conventions) writes an initialism that Standard Ebooks marks as the first letters of those words, which only a fix-up row can give, and its check [`initialism`](books.md#the-convention-checks) fails until there is one.

## Punctuation

- **Brackets are angled.** `(` becomes U+E66E and `)` becomes U+E66F, the two non-letter codepoints the Manual itself uses ([§ Punctuation etc.](https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#punctuation-etc)). Square brackets are copied unchanged.
- **Quotation marks are copied as written.** Double quotes stay double and single quotes stay single, straight or curly, although the Manual’s Quikscript text uses only ‘…’. Changing them would rewrite text that the converter does not convert. Upstream educates quotes and then converts them to guillemets.
  - ‘ is always an opening quote, never an apostrophe. The letters after it are a word of their own: in He typed ‘s’ twice, the s is the dotted letter name, and ‘em is copied as ‘ followed by em, which is unmatched. An aphetic word written with ‘ in place of ’, such as ‘Twas, is therefore unmatched, and strict mode reports it.
  - A ’ that closes a ‘ earlier in the same run is a closing quote and is copied, even after a word that ends in s, where spaCy tags it as a possessive: He said ‘the boys’ and left keeps its ’. Any other ’ that spaCy tags as a possessive is the apostrophe of a plural possessive and is dropped ([Apostrophes](#apostrophes)). Each ’ closes the latest ‘ that is still open, so in ‘the boys’ toys are here’ the ’ after boys closes the quotation and is copied, and the possessive keeps its apostrophe ([Known limitations](#known-limitations)). Straight quotes are not paired this way.
- **etc.** becomes ·No·No·No through the dictionary, because ReadLex already writes it `NNN`.
- **Underlining numerals and foreign words** is not implemented. The Manual prescribes it but never shows it, and plain text has no underline.
- **Ordinals** are handled as upstream handles them: the digits are kept and the suffix is spelled. 21st = 21·See·Tea, 2nd = 2·No·Day, 3rd = 3·Roe·Day, 4th = 4·Thaw, 1960s = 1960·Zoo. The Manual never puts a digit inside Quikscript text, so there was no convention to follow.

## The affix fallback

Upstream constructs words the dictionary lacks from about 40 affixes and marks them ⚠️ for proofreading. Words it cannot match or construct are marked ✢. This port keeps both markers, because they do not depend on the script.

The affix spellings were written from the Manual’s affix conventions and this lexicon’s data, not transliterated from upstream’s Shavian strings. `tests/test_latin2qs.py` checks most of the suffixes and some of the prefixes against the spellings the lexicon uses inside real words (antifreeze, childhood, goodness, and others). Three affixes differ from a direct transliteration:

- **-ness and -less take ·Et.** The Manual distinguishes them from the -us, -ous terminal. A direct transliteration of upstream’s 𐑯𐑩𐑕/𐑤𐑩𐑕 would get these wrong.
- **-ful depends on the part of speech.** mouthful, a noun, keeps ·Foot, and careful, an adjective, reduces to ·Utter, per [§ Terminal -ful](https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#terminal-ful).
- **The productive de-, pre-, pro- and re- take the full stressed vowel** (·Day·Eat, ·Pea·Roe·Eat, ·Pea·Roe·Owe, ·Roe·Eat). The prefix rules’ reduced vowels describe lexicalized Latinate stems. Those words are in the dictionary and never reach the fallback. A new coinage says the vowel in full, and the corpus’s de-escalate, reissue, prejudge and proconsul agree.

## The words before to

Five words have a second pronunciation directly before “to”, which the lexicon has no row for (`BEFORE_TO`): have /hæf/ and has /hæs/ in “have to”, meaning must; used /juːst/ and unused /ʌnˈjuːst/, meaning accustomed (“I am used to it”) or saying what was once usual (“he used to walk”); and supposed /səˈpəʊst/ in “be supposed to”. The same words before “to” are also the verbs have, use and suppose, with their usual spellings: “all the horrors the universe has to hold”, “it can be used to describe”, “what I had supposed to be a rock”. `Transliterator.before_to(token)` decides between the two from the tags and the words around the word, and returns what it decided with its reason. Where they do not settle it, the piece is [ambiguous](#the-structured-result) and has both spellings, the form first, so strict mode and the book build report it until a [respelling](fixups.md#respellingstsv) decides. Upstream writes the form wherever the word after “to” is a verb, for have and has, and wherever the word is tagged as a past tense or a past participle, for the others.

Adverbs between the word and the words the rules read are passed over, so “was not particularly used to” is read as “was used to”. A *form of be* is be, been, being, am, is, are, was, were and their contractions (I’m, it’s, wasn’t). The *subject* of the word is read from the tags of the tokens directly before it: a relative or interrogative pronoun (tagged WP or WDT), a personal pronoun, with all, both or each after it, or a noun with the adjectives, numbers and determiner before it, which is a proper noun’s when the noun is tagged NNP or NNPS. A pronoun before the noun is the subject too: we boys. An *object before the subject* is a token directly before the subject that can stand for the object of its clause, which is then not after the verb: a noun (“the books he used to read”), a relative or interrogative pronoun with no preposition before it (“what he has to say”, and not “in which nobody has to work”), that where it does not follow a verb (“all that the universe has to hold”, and not “he said that he used to walk”), as or than.

**have and has.**

1. When the word after “to” is not a verb (tagged VB or VBP), the word has its usual spelling: “she has to her credit”.
2. When its subject is a noun or a personal pronoun and there is an object before the subject, both spellings are written. The verb after “to” can have that object, and then has means possesses: “what he has to say”. It can also be have to: “a question every paratimer has to answer”.
3. Otherwise it is the form: “he has to go”, “anybody who has to work”.

At the Senior grade the §III layer writes have before these rules are reached, so they decide has there, and both words where the contractions are off.

**used and unused.**

1. When the word after “to” is not a verb, “to” is the preposition, and the word is the form, accustomed: “I am used to it”, “got used to walking”, “more used to obloquy than praise”.
2. Before be it is the form: “it used to be”, “what used to be called”.
3. After a form of be and before a verb that has an object after it (a determiner, a pronoun, an adjective, a number or a noun), it is the passive of use, with the usual spelling: “can be used to describe the entire business”, “being used to kindle a fire”. After a form of be and before a verb with no object after it, both spellings are written: spaCy tags the noun of “I am not used to combat” as a verb.
4. After a form of get, become or grow, or after a form of be and its subject, as in a question, and before a verb, both are written.
5. When its subject is a relative or interrogative pronoun, it is the form: “the tunnels that used to undermine the hill”.
6. When there is an object before its subject, both are written. Used can be what was once usual (“the books he used to read”) or the verb use (“the shifts these people used to keep a civilization going”).
7. When its subject is a personal pronoun or a proper noun, it is the form: “I used to think”, “Edward used to call”.
8. Otherwise, after a common noun or with no subject directly before it, both are written. The used of “the room used to store grain was damp” is the participle of use, and that of “the women of the village, too, used to employ him” is not, and spaCy tags the first as a past tense and the second as a participle, so the tag does not say which it is.

**supposed.**

1. After a form of be, or after a form of be and its subject, it is the form: “it was supposed to slide”, “which side are you supposed to be on”.
2. After a form of have, or with a personal pronoun as its subject, it is the verb suppose, with the usual spelling: “what I had supposed to be a rock”.
3. After a noun with an object before it, both are written: “the man the police supposed to be guilty”.
4. Otherwise it is the form, with be left out: “a message supposed to be from me”.

## Ambiguity the tags cannot settle

Where a converter row is a `⬌`-joined pair, the transliterator writes it out as is, as `latin2shaw.py` does with its own joined rows. The artifact [does not choose between the alternatives](pipeline.md#the-converter-table), and the transliterator does not pick one either. A proofreader resolves ⬌ in the same way as ⚠️.

Because of the [row policy](pipeline.md#row-policy-the-rrp-family-only), again and against are always joined here. Upstream drops their second RRP pronunciations.

## The structured result

`transliterate()` returns one string, with the proofreading marks inside it. `Transliterator.transliteration(text, options)` returns a `Transliteration`, which divides the input into segments and says how each segment is written:

- A `Verbatim` segment is input that belongs to no run and is written unchanged: markup between blocks, the content of script, style and skipped elements, blocks with no text but whitespace, and the line separators of plain text.
- A `Run` is a part of the input that was tokenized as one spaCy Doc: one line of plain text, empty or not, or one block of markup. It records the offset and line where it begins, the input before its first token (`before`), its pieces, the analysis copy that spaCy tokenized, and the Doc itself (`doc`, [What a decision rests on](#what-a-decision-rests-on)).
- A `Piece` is one token. It records:
  - the token as written (`text`), the offset and line where it begins, the span of the input it covers, including any markup inside it (`source`), and the input between it and the next piece (`after`)
  - the lowercase key the lexicon was looked up by, and the spaCy tag that chose the row
  - a status
  - the namer dot, separate from the spelling
  - the spelling the marked output writes in place of the token, and the alternatives a proofreader can choose from
  - the markup moved out of the token, if any ([A tag inside a word](#markup))
  - for a phrase that is not written word by word, the input between its words that its spelling replaces (`replaced`, [A phrase of several words](#markup))
  - for a phrase that is written word by word, each word’s text, spelling and the input after it (`words`, [A phrase of several words](#markup))
  - the [fix-up rules](fixups.md) that decided it, if any (`fixups`)

Every character of the input is in exactly one segment, so joining the segments’ `source` gives back the input. A run’s `source` is its `before` followed by each piece’s `source` and `after`. Offsets and line numbers count in the input itself, for plain text and markup alike, with lines divided as `str.splitlines()` divides them.

Each piece has one of six statuses:

| Status        | Token                                                           | Mark in the output      |
| ------------- | --------------------------------------------------------------- | ----------------------- |
| `MATCHED`     | spelled from the lexicon or from one of the module’s tables     | none                    |
| `AMBIGUOUS`   | a dictionary word with more than one spelling for its tag, or a [word before “to”](#the-words-before-to) that the words around it do not settle | ⬌ between the spellings |
| `CONSTRUCTED` | built by the [affix fallback](#the-affix-fallback)              | ⚠️ after the word       |
| `UNMATCHED`   | a token with a letter in it, copied in Latin letters            | ✢ after the word        |
| `KEPT`        | text inside an element [kept in Latin letters](#markup)        | none                    |
| `COPIED`      | any other token, with no letter: punctuation, numbers, symbols  | none                    |

Some tokens could go in more than one class. They are classified this way:

- **Ordinals are matched.** 21st keeps its digits and has its suffix spelled from a fixed table. A number with no suffix is copied.
- **Standalone letters are matched**, with a namer dot. Their spelling is the letter’s name from the lexicon.
- **The -s form of a fix-up word is matched.** With [fix-ups](fixups.md), a word the affix fallback builds from a fix-up root and -s is matched, not constructed. Every other word the fallback builds is constructed.
- **The possessive is matched.** A split-off 's is spelled ·Zoo or ·See. The apostrophe after a plural (the dogs' dinner) is matched with an empty spelling, because the Manual writes the possessive with no apostrophe. A ’ that closes a ‘ earlier in its run is a quotation mark and is copied, whatever spaCy tagged it ([Punctuation](#punctuation)).
- **Both halves of a contraction written apart are matched.** In do n't, do is spelled as the stem of don't and n't as the clitic, and the space between them is copied. The phrase list merges a contraction into one token only when it is written solid, as the list writes it.
- **A token that mixes letters with other characters is unmatched** when the lexicon and the fix-ups have no row for it. AT&T, Ph.D., R’lyeh, D’Iberville and level’ll get a ✢, and strict mode reports them, so no word in Latin letters passes strict mode unnoticed. A fix-up keyed by the token in lowercase, with a straight apostrophe, resolves it.

A piece written in Latin letters (unmatched, kept or copied) has the input as its spelling: its `source`, with any character references and markup inside it as written, except that a copied piece’s parentheses are angled.

`Piece.marked()` writes a piece as the marked output does: the dot, the spelling, the mark, the moved markup and `after`. `render(pieces)` joins the marked pieces, and `convert()` returns `render(self.pieces(doc, options))`. `Piece.unmarked(choice)` writes the piece with one of its alternatives and no mark. `Transliteration.render(marks=False, choice=…)` writes the whole output without marks, and calls `choice` with each piece to choose its alternative. `unresolved(pieces)` and `Transliteration.unresolved()` return the ambiguous, constructed and unmatched pieces, in order. `Transliteration.moved_markup()` returns the pieces with moved markup, and `Transliteration.rewritten()` returns those and the pieces whose spelling replaced the input between the words of a phrase. `Transliteration.used_fixups()` returns the fix-up rules that decided at least one piece.

A caller can write its own output from the segments. To put each Quikscript word in a `<span title="…">`, it writes each `Verbatim` as its source, and each run as its `before` followed by, for each piece, the span around the dot and the chosen alternative, then the piece’s `markup` and `after`. A phrase written word by word lists its words in `Piece.words`, one `PhraseWord` each: the word’s text, its spelling in each alternative, and the input between it and the next word. So a caller can put a span around each word of the phrase and copy the input between them, with the piece’s dot before the first word and its mark after the last.

Two behaviors of the marked output are kept as they were:

- **A split-off 's is voiced by the last character written before it.** After a constructed or unmatched word, that character is the mark, so the 's is ·Zoo even when the word ends in a voiceless letter. Markup is not counted, so the ’s of `<i>Alert</i>’s` is voiced after the ·Tea of Alert. Changing a piece after `pieces()` returns does not change the 's after it.
- **A word constructed from an ambiguous root attaches its affix to one alternative.** The marked output writes reagainst as ·Roe·Eat followed by both spellings of against joined with ⬌, so the prefix is attached only to the first spelling. The piece’s alternatives are the two complete words.

`Transliterator.tokenize(text)` and `Transliterator.pieces(doc, options)` work on a string as given, with no analysis copy and no markup. Their offsets count in `doc.text`, and each piece’s `after` is its token’s trailing whitespace. Both take `fixups`, and a caller passes the same fix-ups to both, because `tokenize()` merges the fix-up keys that spaCy splits.

### Strict mode

`--strict` writes the output to stdout as usual. Then it writes one line to stderr for each ambiguous, constructed or unmatched word, and exits with status 1 if there was any:

```text
line 2: ambiguous “against” in “They fought against the xyzzy.”
line 2: unmatched “xyzzy” in “They fought against the xyzzy.”
```

The excerpt is up to 30 characters on each side of the word, taken from the word’s run: its line in plain text, or its block in markup, with the markup left out and character references decoded. Whitespace is collapsed to single spaces, and … marks where the excerpt was shortened. When several files are given, the CLI joins them with a newline between each pair, and the line numbers count through the joined text.

`strict_report(result, run, piece)` returns the line for one piece, as the CLI writes it. `excerpt(before, word, after, markup=…)` returns the excerpt of a word between two pieces of text, with the tags left out and the character references decoded when `markup` is true, so a caller can show a word in the same form.

With `--fixups`, strict mode also lists each fix-up rule that decided nothing, and fails on those from the last `--fixups` directory only ([Fix-ups: strict mode](fixups.md#strict-mode)).

### What a decision rests on

A piece records what was written, and not why: which tag chose the row, or which entity gave the dot. These public names let a caller say why, and see what another tag or entity would have written. The book build writes its [decisions files](books.md#the-decisions-files) and finds [doubtful words](books.md#doubtful-words) with them, and they change nothing in what the converter writes.

- `Run.doc` is the spaCy Doc the run’s pieces were written from, with one token for each piece, in order: the lexicon’s phrases merged, the tags as the converter read them, and the named entities as it adjusted them. Its text is `Run.analysis`. Two runs are compared without their Docs.
- `Transliterator.pieces(doc, options, fixups, kept=…)` writes a Doc again. `kept` gives the indices of the tokens to keep in Latin letters, which `doc.text` has no markup to say. With the indices of a run’s kept pieces, a copy of `Run.doc` gives every token the status, spelling, dot and fix-ups of the run’s own piece. So a caller changes the copy first, a token’s `tag_` or the Doc’s entities, and compares the pieces: a dot that a copy without entities lacks rests on the entity recognizer alone.
- `Transliterator.adjusted(doc, fixups)` merges the phrases and adjusts the entities of a Doc in place, as `tokenize()` does. A caller that gives a copy the entities of another model with `Doc.set_ents()` calls it before `pieces()`.
- `pipeline(model, parser=False)` loads a spaCy model as the converter loads `MODEL`, which is en_core_web_sm: without the lemmatizer, without the parser unless `parser` is true, and with the converter’s tokenizer rules. `Transliterator` converts with `pipeline()`. A second pipeline divides the same text into the tokens the converter has before it merges phrases, so a converter token is found in the other Doc by its character offset. A model that is not installed raises what `spacy.load()` raises.
- `Transliterator.rows(key, fixups)` returns the converter rows a lookup key is spelled from: the lexicon’s, or else a word fix-up’s. `Transliterator.row_for(rows, tag)` returns the row a Penn tag selects and the tag of that row, which is the token’s tag, the tag it falls back to (`TAG_FALLBACKS`: NNP to NN, NNPS to NNS, WDT to IN), or `0` for the fallback row, which no tag chose. `Transliterator.row_spelling(row, options)` is the row’s spelling at a grade, with ⬌ between the spellings of a row that has several.
- `Transliterator.pronunciations(key, spelling, options, fixups)` returns the C5 tag and IPA of each lexicon entry and pronunciation row that spells the word that way under `options`. The two spellings of that have one IPA and different tags, which is what a respelling’s `pos` names.
- `Transliterator.before_to(token)` returns what the converter decides for have, has, used, unused or supposed directly before “to”, as a `BeforeTo`: whether the form before “to” is written, the usual spelling, or both, and the reason in words. It is None for any other token. `BEFORE_TO` has the spelling of each form, and `BEFORE_TO_IPA` its IPA.
- `neighbor(token, steps)` is the token a number of tokens before or after another, without counting whitespace tokens, as the namer-dot rules find the words around a word. `Transliterator.starts_entity(token)` says whether a token is the first capitalized word of an entity of a kind that takes the dot. `Transliterator.title(token, fixups)` returns the first and the last word of the [title](#titles) a token is a word of, or None. `Transliterator.common_words` has the words the lexicon lists with a part of speech other than proper noun. `LETTER_WORDS` gives the Penn tag with which a, I and O are words and not letters.

## Differences from upstream

Apart from the points above, the code is a direct port. It differs from `latin2shaw.py` in these places:

1. **Constructed words use the `0` row, not the first row.** Upstream takes `rows[0]` for affix and plural fallbacks. That worked when `NN` came first, but this artifact [writes `NNP` first](pipeline.md#the-converter-table). The fallbacks here read the last row, which the converter always writes as the `0` row.
2. **`esque` is a suffix.** Upstream lists it under prefixes, where `startswith` can never match an English word.
3. **At most one affix construction per token.** Upstream’s loop keeps matching after a hit and can write a word twice. Here the first successful construction is returned.
4. **The words before “to” are read from the words around them.** Upstream writes have and has as the forms of have to wherever a verb follows “to”, and used, unused and supposed as their forms wherever they are tagged as a past tense or a past participle, and writes nothing for a word that fails its test, so “she has to her credit” loses the has. This port writes such a word with its usual spelling, tells the passive of use and the verbs have and suppose from the forms, and writes both spellings where it cannot ([The words before to](#the-words-before-to)).
5. **`WDT` falls back to the `IN` row.** Relative that is C5’s `CJT`, the conjunction, spelled ·They·Tea. spaCy tags it `WDT`, and no converter row has that tag.
6. **Long lines are converted.** Upstream silently skips any line of 10,000 characters or more. Here a line or block longer than spaCy’s limit of 1,000,000 characters is converted too, because the converter raises `nlp.max_length` to the length of the text. The limit is there for the memory that spaCy’s parser and entity recognizer use on one long Doc. The parser is excluded from this pipeline, but the entity recognizer is not: with en_core_web_sm 3.8, a block of 1.2 million characters used about 4.5 GB of memory at its peak.
7. **No guillemets, no epenthetic vowel, no ⸰.** Quotation marks are copied as written. The other two are replaced by the Manual’s -es/-ed rule and the namer-dot treatment of initialisms, all described above.
8. **`all` is spelled from the dictionary, not the contraction table.** Upstream lists *all* among the contraction halves. Those are checked before the dictionary lookup, so upstream spells every *all* from that table. This has two effects in upstream:
   - *do all*, *does all* and *did all* are written solid, with the verb spelled as the stem of *don't*, *doesn't* or *didn't* (·Day·Owe, ·Day·Utter·Zoo, ·Day·It·Day). The opening half treats the verb as the front of a contraction and leaves out the space.
   - *All Souls Day* loses its namer dot, which only the dictionary path adds.

   This port drops that row, and *all* is looked up in the dictionary like any other word. The dot is written wherever spaCy’s entity recognizer marks the name. It does not mark the bare phrase with no sentence around it.

   `y'all` was the only word whose halves that row joined, so the `y'` half is dropped too. Lowercase *y'all* is split by the tokenizer. It comes out as a Latin `y’✢`, followed by the dictionary’s ·Awe·Low. Capitalized *Y'all* stays one token and is copied through as Latin with a ✢, with its apostrophe as written. A [fix-up](fixups.md) for `y'all` resolves either form.
9. **The input is not rewritten before it is converted, and the output is not rewritten after.** Upstream runs unidecode over the whole plain-text input, which turns curly quotes, dashes, ellipses and accented letters into ASCII, and it puts spaces around square brackets. After converting, it runs smartypants over the output to educate the quotes, dashes and ellipses again, and passes plain text through BeautifulSoup, which escapes markup characters (`1 < 2` comes back as `1 &lt; 2`) and adds a closing tag to anything it can read as a tag. This port copies everything but words from the input and tokenizes an [analysis copy](#the-analysis-copy) instead. It folds accents only in the lookup key of a word the lexicon lacks as written ([Accent folding](#accent-folding)), and it does not educate punctuation. Neither unidecode nor smartypants is a dependency.
10. **Six phrases are not merged, and a merged phrase takes the §III contractions of its words.** Upstream merges every phrase on its list and writes it as its converter row spells it. This port leaves the phrases that only choose between the two spellings of that as separate words, so the tag chooses, leaves a phrase as separate words where a fix-up with a phrase names one of them, and writes the contraction of a word inside a merged phrase ([Lexicon phrases](#lexicon-phrases)).
11. **Markup is read in blocks and copied byte for byte.** Upstream reads input as HTML only when it begins with `<!doctype html`, splits it at every tag with a regular expression, and converts each text run between two tags as a Doc of its own, so tagging, phrase matching and names stop at every inline tag. This port also reads XHTML that begins with an XML declaration, tokenizes each block as one Doc across its inline tags, keeps text in other languages in Latin letters, and decodes character references for reading while copying them for writing ([Markup](#markup)).

## Known limitations

- **An abbreviation that ends a sentence takes the sentence’s period.** spaCy makes the abbreviation and its period one token, so in He lived on Baker St. Then he moved., the spelling of St. replaces the only period, and the sentence is written without one. Markup can say that an abbreviation ends its clause, as Standard Ebooks’ class eoc does, and the period is then kept ([Markup](#markup)). Plain text has nothing to say so.
- **A plural possessive inside single quotes can keep its apostrophe.** The first ’ after a ‘ closes it ([Punctuation](#punctuation)), so in ‘the boys’ toys are here’ the apostrophe of boys’ is copied as a closing quote. The converter does not parse the sentence, so it cannot tell which ’ closes the quotation, and copying the apostrophe keeps every quotation mark of the input.
- **Straight single quotes are not paired.** A straight `'` after a word that ends in s, which spaCy tags as a possessive, is dropped even when it closes a quotation. The converter expects typographic quotes.
- **HTML that leaves out end tags** is read by its explicit tags only ([Markup](#markup)).
- **Letter-like symbols are copied.** A symbol such as Ⅻ, Ⓐ or ™ is not a letter, so its token is copied without a mark, and strict mode does not report it, although its compatibility decomposition (XII, A, TM) is made of letters.

## Verification

`tests/test_latin2qs.py` tests the port against the acceptance criteria:

- **Heteronyms**: read/read by tense; lead and live by part of speech; use as noun or verb; that as demonstrative, conjunction or relative. It also tests that against, which no tag can decide, is written as its ⬌-joined alternatives.
- **The words before “to”**: have and has before a verb, before a word that is no verb, and with an object before the subject; used as accustomed, as what was once usual, as the passive of use, and in the places the words around it do not settle; supposed after be, as the verb suppose, and with be left out.
- **Lexicon phrases**: the six phrases that are not merged, so that and that is written by the tag of that at both grades, and lead singer still decided by the phrase.
- **Clitics**: devoiced, sibilant and voiced possessives; dropped and kept apostrophes; solid n't; the voicing of a constructed plural; and the contraction layer’s stems, clitics, the words of a merged phrase, and the cases where it does not contract.
- **The Manual’s specimen passages**, all 674 words. The test runs the transliterator over each passage’s Latin and compares the output with the Manual’s spelling. Senior passages use the defaults (X-letters and contractions on) and Junior passages use `--junior`.
  - Each word is compared according to its `outcome` column in `manual-passages.tsv`. `absent` rows are skipped. A `differs` row accepts either the Manual’s spelling or the row’s `ours` spelling. Every other row must match the Manual’s spelling.
  - `PASSAGE_EXPECTED_OUTPUTS` gives the expected output for four words that the transliterator cannot write as the Manual does:
    - 'twas: `manual-passages.tsv` cannot record the leading apostrophe.
    - whatever: the passage writes the what-sign followed by ever, a contraction that is not on Read’s own list.
    - done: the checker accepts the contraction, but the transliterator does not write it.
    - against: the row policy keeps both RRPVar pronunciations, so the output joins them with ⬌.
- **The structured result**: the status of each kind of token, the words of a phrase written word by word, `strict_report()` and `excerpt()`, the offsets and lookup keys, rendering with and without marks and with a chosen alternative, the alternatives of an ambiguous and of a constructed word, the runs of plain text and markup, and `--strict`’s report and exit status.
- **Letters and initialisms**: a standalone letter and a letter that continues a name, an initialism in capitals, an initialism written with periods with its one dot and its letters read as letters, and the initials of a name, which are not one.
- **The source is copied**: quotes, dashes, ellipses, word joiners and no-break spaces come through unchanged, a ‘ is never read as an apostrophe, a ’ that closes a ‘ is copied after a word ending in s, a format character inside a word goes with the word, a phrase is written word by word with the input between its words, accents are folded only for a word the lexicon lacks as written, a word spelled through folding takes the name role of its row, whitespace tokens are skipped by the rules that use the next or last word, a block over spaCy’s length limit is converted, the CLI keeps `\r\n` and `\r` line endings from a file and from standard input, and joining the segments’ input text gives back the input, for plain text and for markup.
- **What a decision rests on**: a second pipeline tokenizes as the converter does, a run’s Doc has its pieces’ tokens, tags and entities, a copy of it is written again as the run was with its kept tokens, a copy with another tag or without entities shows what each decided, `adjusted()` gives other entities the converter’s adjustments, and `rows()`, `row_for()` and `pronunciations()` give the rows, the row a tag selects and how, and the IPA and C5 tags of a spelling, for lexicon words and fix-up words.
- **Fix-ups** (`tests/test_fixups.py`): each kind of rule, a compound title’s one dot on its first word, a compound title with no name after it, a compound title from a titles.tsv row, a title before a place, a title that begins a new name after a name, tier precedence, a reading inside and outside its phrase, a reading’s key that spaCy splits merged only inside its phrase, a reading’s namer dot decided by its headword, the choice between a reading and a respelling, a dots row setting the dot and deciding whether the next word continues a name, the longest phrase of a dots row deciding, a dots row’s phrase matched in the case the row writes, a `rules` row giving a word back to the namer-dot rules and one that cancels nothing, a `yes` dots row on a word in Latin letters, an initial inside a name taking no second dot, the letter after an initial taking none, a letter of an initialism that no initials row writes, an initialism in capitals with periods taking the dot whatever its row, a reading of one dotted by its headword, the errors for a repeated key, a bad row, a file that is not UTF-8 and rows that cannot be combined, with their file and line, a respelling inside and outside its phrase, across an inline tag and a hyphen and in overlapping occurrences of its phrase, a respelling and a reading with a phrase reaching a word inside a lexicon phrase, the options a respelling follows, a respelling deciding a word before “to” by either IPA, a respelling’s `pos` choosing between lexicon rows and between pronunciation rows with one IPA, and the errors for a `pos` that is not a tag, that no row has, or that is not needed, the report of unused rules and `--strict`’s exit status, the rows of exceptions.tsv, which are read and checked and change no output, that the transliterator’s output without fix-ups is the same after a call with them, that kept text is not changed, each namer-dot rule and when it counts as used, the epithet rule for the owner’s four examples, the cases where the name keeps its dot, a name that is not a common word, and a dots row that turns the rule off, that a token with a letter and no row is unmatched, and that the output is the same on repeated calls, for two transliterators, and for two `PYTHONHASHSEED` values.
- **Markup**: an XHTML file with an XML declaration, a doctype and namespaced attributes comes out well-formed, and parsing it with `xml.etree` gives the same elements and attributes. Other tests cover context across inline tags, character references, including one that stands for several code points, comments and CDATA, script, style and skipped elements, kept text and a caller’s own `keep_latin`, an abbreviation that ends a clause and a caller’s own `ends_clause`, attribute names in any case and attributes with no space after a quoted value, a tag inside a word, `<br/>` inside a paragraph, the whitespace between blocks, and a `<span title>` written around each word from the segments.
- **Match rate compared with `latin2shaw.py`**: on *Alice’s Adventures in Wonderland* (27,336 word tokens), both converters fail to match the same 49 tokens (Roman numerals and Carroll’s nonce words) and construct the same 2. This comparison is not a committed test, because it needs upstream’s converter artifacts. To repeat it, put ReadLex’s `latin2shaw.py` and its `static/` converter JSON files next to a Gutenberg *Alice* with the boilerplate removed. Run it and `qslex.latin2qs` over the same text, and compare the tokens each one marks ✢ and ⚠️.
