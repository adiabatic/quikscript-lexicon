---
name: adapt-to-quikscript
description: Add a book or a story to the Quikscript editions under books/, and proofread one. Use when adding a Standard Ebooks book or story, writing fix-ups for unresolved words, setting namer dots, choosing pronunciations for names and words of other languages, or checking a book's Quikscript, pages and EPUB.
---

# Adapt a book to Quikscript

`make books` converts each story of a book with the transliterator and its fix-ups, and `make pages` writes the web edition and the EPUBs. Read these first, because this skill does not repeat them:

- [`books/README.md`](../../../books/README.md): how to add a book or a story, the layout of a book's directory, and the owner's conventions for namer dots, initials, abbreviations, foreign words and invented languages.
- [`docs/books.md`](../../../docs/books.md): the spec for the build, the manifest's keys, endnotes, illustrations, and the web and EPUB editions.
- [`docs/fixups.md`](../../../docs/fixups.md): the fix-up files, their tiers, and which rule decides a word.
- [`AGENTS.md`](../../../AGENTS.md): the rules for prose, including the `note` column of every fix-up row.

The rest of this skill records what went wrong or was not obvious when H. Beam Piper's "Omnilingual" was first adapted by hand, before the pipeline existed, and when it was added to the pipeline.

## Order of work

1. Add the submodule and `book.toml`, as `books/README.md` says.
2. Build a draft, which writes the text with proofreading marks and lists every unresolved word with its upstream line:

   ```sh
   uv run python -m qslex.books --draft <author_title>
   ```

3. Resolve the unresolved words with fix-ups ([below](#resolving-unresolved-words)), building again after each batch.
4. Audit the namer dots and the heteronyms that the tagger chose without a mark ([namer dots](#namer-dots), [heteronyms](#heteronyms)). The build does not report these.
5. Compare the text with any earlier edition of it ([checking](#checking)).
6. When the book passes, adapt `local.css`, set `revised`, run `make books`, then `make pages validate-epub`, and look at the pages.

## Resolving unresolved words

The report gives each word's status: unmatched (✢, left in Latin letters), constructed (⚠️, built from affixes, which can be wrong: Standish came out as stand + -ish) and ambiguous (⬌, two spellings for one part of speech). Each needs a row.

- An American spelling, or the source's misspelling of a word the lexicon has, is an alias (odor → odour, dessicated → desiccated).
- A word the lexicon lacks is a pronunciation row. Write its IPA in ReadLex's conventions, British, with `R` for an r that is not before a vowel, and let the build spell it; don't type Quikscript. Find a comparable lexicon word first, and name it in the note.
- An abbreviation is a spellings row in letter names. An initialism follows the convention in `books/README.md`: the first letter of each word it stands for, with the source's periods (C.O. is ·Key.·Ox.).
- An initial in a name is an initials row. Find out what the initial stands for: H. Beam Piper's H is Henry, ·He; H. P. Lovecraft's are Howard Phillips, ·He ·Fee.
- A heteronym is a respelling scoped to a phrase ([heteronyms](#heteronyms)).
- A word of another language that the book converts gets a row written as English speakers say it, or by the sounds of its own language when English speakers have no settled way of saying it, by the convention in `books/README.md`. A word of a language the book keeps in Latin letters, or of an invented language whose spellings the owner has not decided, needs no row. If Standard Ebooks forgot to tag such a word with `xml:lang`, it comes out unmatched: mark it with a `[[language]]` table rather than spelling it (Kukan, the Martian name of the city in "Omnilingual").
- Every note says what the row is based on. If you are not sure of a pronunciation, say so in the note, and list the word for the owner. Don't guess silently.
- Put each row in the right tier: the story tier by default, the book tier when several files of the book use it (the author's name, which the front and back matter use), and the collection tier only when the row is true of any book (an ordinary English word, an American spelling, a real-world name that is said one way). The build fails on a book or story row that decides nothing, and on a collection row that no book uses, so remove rows the build reports as unused.
- Standard Ebooks' text differs from other editions of the same work. Where Project Gutenberg has jack-hammer, planet-wide and re-light, Standard Ebooks has jackhammer, planetwide and relight, each a word the lexicon lacks. Fix-ups written for another edition need checking against the Standard Ebooks text.
- Standard Ebooks writes some abbreviations with a hair space ("Ph. D."). A fix-up key that merges the two parts replaces the hair space, and the build fails on replaced input, so give each part a row of its own.

## Pronunciation precedents

- German ch is ·Loch, as the lexicon spells Koch kɒx (ach, Friedrich). German W is ·Vie, as in the lexicon's Wagner and Wilhelm (Wincklemann). German J is ·Ye (Johannes). German th is t (Klaproth).
- A French nasal vowel is `ɒn`, as the lexicon spells restaurant ˈrestərɒnt and Rouen ˈruːɒn (Laurent).
- -men in a compound is said as in workmen and foremen (pickmen, spademen, basketmen).
- A compound the lexicon has only with a hyphen or a space is spelled from its parts (jackhammer from jack and hammer, spraygun from the lexicon's spray-gun).
- Japanese names follow [hepburn.md](hepburn.md): every vowel written in full, and ts as ·Tea·See.
- A word of another language is written as English speakers say it: the Greenlandic angekok with the ·Gay that English says after its ng. When English speakers have no settled way of saying it, it is written by its own language’s sounds, with the vowels of [hepburn.md](hepburn.md): the Spanish soroche is ·See·Owe·Roe·Owe·Cheer·Et, and the Italian La Rivolta is ·Low·Ah ·Roe·Eat·Vie·Ox·Low·Tea·Ah.
- An obsolete abbreviation is worth telling the owner about, with the modern form the note chooses: f.s., feet per second, is written as fps. That row is the owner's deliberate departure from the ruling for initialisms above, which would give ·Fee.·See. with one namer dot, because feet per second is written fps today. Don't take it as a model for another initialism.
- In "sounds like -ng or -ch or -sh", each letter pair stands for one sound, so each is written as the one Quikscript letter for that sound (·-ing, ·Cheer, ·She), after the hyphen. The lexicon has sh; ng and ch need rows.
- Don't take two spellings of a word to be variants without checking. "again" is one word said two ways, but the two spellings of "reprocessing" had different vowels, and the first had the vowel of procession.

## Namer dots

The converter dots what spaCy marks as a named entity, which is often wrong. `books/README.md` gives the conventions; these are the cases that came up.

- spaCy misses names: "Sometimes Sachiko dropped in" put the dot on Sometimes, "Nuts, Sid" on Nuts, and "the Space Force officers" had none.
- spaCy finds names that are not there: a capitalized word at the start of a sentence ("Braziers, made of", "Photographs, and"), an interjection ("Ach"), and an element's name ("Helium's", "Carbon-14").
- A title before a name is the first word of the name, and takes the dot: Major in "Major Lindemann". The converter's list of titles lacks military ranks, which are titles.tsv rows. A title after a name takes no dot: Ph. D. after "Anthony Lattimer", as "Professor Emeritus" after a name in the Lovecraft collection.
- von before a surname takes the dot when it begins the name ("von Ohlmhorst said"), and not after a given name ("Selim von Ohlmhorst").
- A nationality or a people's name takes no dot (Cretan, Hittites, Turco-German), but it does as the first word of a name (the Hittite Empire). A discipline named after a people takes none (Egyptology, Hittitology).
- A title of a work takes no dot for being a title. Its words are dotted as they would be in running text, so a title has dots only where it has names: "The Wizard of Oz" has one, on Oz; "Atlantis and the Lost Lemuria" has one on Atlantis and one on Lemuria; "Golden Bough", "Man Sawing Wood", and the titles "Short Fiction" and "Omnilingual" have none, in a sentence, a heading or the front and back matter. spaCy often marks a title as a named entity, which puts a dot on its first word, and a `no` dots row takes it away. The Necronomicon is a book and takes no dot. A periodical's name is a title too: "Astounding Science Fiction", "Sexy Stories" and "Quarterly Archaeological Review" take none, and "Sydney Bulletin" has one, on Sydney, a place.
- An organization's name is a name, with one dot on its first word: Brown University, the Royal Society, Space Force, Standard Ebooks, Project Gutenberg.
- A period of time takes no dot: "the Fifties", "the Stone Age", "the Dark Ages", "Seventeenth Century".
- A common noun capitalized for one building takes no dot: "the University" in "Omnilingual", and "the Museum" in "The Call of Cthulhu".
- "Miss Mars, 1996" keeps its dot on Miss, as on Mr. or Dr.
- Capitalized God takes the dot, but inside a capitalized epithet the epithet's first word takes it ("the Fish-God", "Great God of Khift"). The converter does this where the epithet begins inside a sentence; check the ones that begin a sentence or a quotation.
- Correct each with a dots row scoped to a phrase, so it cannot apply elsewhere.

To audit, list every word written with the dot, and every capitalized word that is not at the start of a sentence and has none, and read each list. A word dotted in some places and not in others is worth a look. The dot is U+00B7 at the start of a gloss span's text:

```python
import collections, html, re

text = open("books/<book>/text/<story>.xhtml", encoding="utf-8").read()
spans = re.findall(r'<span title="([^"]*)">([^<]*)</span>', text)
dotted = collections.Counter(html.unescape(t) for t, s in spans if s.startswith("·"))
```

## Heteronyms

An ambiguous word (⬌) needs a decision, but so does a word the tagger chose with no mark. "Reading Room" came out as the town, "minute" (tiny) as the unit of time, and every "used to" as the habitual one. List each word the lexicon spells more than one way, with its context and the IPA chosen, and read every occurrence. Scope each respelling to a phrase, so another meaning of the word elsewhere is not respelled. Both spellings of "that" have the IPA ðæt, so a list by IPA shows no difference between them: read every "that" by its letters, and give a row for it the C5 tag of the row it means in `pos`, DT0 for the demonstrative (·They·At·Tea) and CJT for the conjunction and the relative (·They·Tea).

## Checking

- The build fails on a Latin letter outside an element kept in Latin letters. Also list what is kept, to be sure each run is meant: in "Omnilingual", the Martian words, one Roman numeral, and the names and URLs of the front and back matter.
- After a change, rebuild and read `git diff` of the book's `text/`: only the words you meant to change should differ.
- If there is an earlier edition of the text with glosses, align the two by the gloss titles and compare each word's letters and namer dot. The differences are the best evidence of a lost fix-up; the comparison for "Omnilingual" found missing dots, a missing initialism row and contractions that the converter now writes by the Manual's §III.
- Quikscript is in the Private Use Area, which terminals and many editors show as nothing. In code, write the letters as escapes or build them from `qslex.letters`; in prose and notes, write letter names. `qslex.letters.CODEPOINT_OF` maps each letter name to its code point, so its inverse prints a spelling as letter names.
- Headless Chrome will not make a window narrower than about 500px. For a phone-width screenshot, load the page in a 390px iframe of a page served from the same origin. Its color scheme follows the system's unless `--blink-settings=preferredColorScheme=0` (dark) or `=1` (light) is given. A URL fragment may not scroll the page before the screenshot is taken; scroll from the frame's page after `document.fonts.ready`.
- To read the pages on a phone, run `make serve-locally` and open the `http://` address, because Safari may try HTTPS first.
