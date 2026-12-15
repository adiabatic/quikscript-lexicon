---
name: adapt-to-quikscript
description: Add a story or a book to the Quikscript editions under books/, or proofread one. Use when adding a Standard Ebooks book or story, building a draft, writing or changing fix-up rows for unresolved or doubtful words, setting namer dots, choosing pronunciations for names and words of other languages, reading a decisions file or the reach report, writing an exception, reviewing rows that another agent wrote, or checking a book's Quikscript, pages and EPUB.
---

# Adapt a story to Quikscript

`make books` converts each story of a book with the transliterator and the book's fix-up rows, and writes its text, a decisions file for each file of the text, and the EPUB's revision record. This skill is the order of work for adding a story and proofreading it. Its other files:

- [failures.md](failures.md): every kind of mistake found so far, each with its real example, what reports it, and the row that fixes it. Read its headings before you write the first row, and the entry for a kind of row before you write one of that kind.
- [review.md](review.md): the brief for the second agent that reviews the story (step 10), and the commands for reading Quikscript output and converting one sentence.
- [hepburn.md](hepburn.md): how Japanese names are written.

"The Call of Cthulhu" and "Omnilingual" were adapted before the decisions files, the doubtful-word check, the convention checks and the reach report existed. Audits then found 27 wrong words in their committed text that nothing had reported, and 23 rows in the collection and book tiers that would have written later stories wrongly. Each step below is there because one of those mistakes was committed.

## Read first

1. `AGENTS.md`. Its prose rules apply to every `note` and `reason` you write: American spelling, literal wording, pronunciations in IPA and never a respelling such as BRET-n.
2. `books/README.md`, all of it. Its conventions are the owner's rulings. Where they do not settle a case, you do not settle it either (step 9).
3. `docs/fixups.md`: the files, the tiers, how a phrase is matched, the `pos` of a respelling, the `yes`, `no` and `rules` values of a dots row, and exceptions.tsv.
4. In `docs/books.md`: the checks, the convention checks, the decisions files, doubtful words and the reach report.
5. In `docs/latin2qs.md`: the namer dot, titles, epithets, letters and initialisms, and the words before "to". They say what the converter does without a row, so that you do not write rows for it (the entries of failures.md marked "handled by the converter" list them).

## Rules for every row

- **The narrowest tier.** A row goes in the story tier, `books/<book>/fixups/<story>/`, unless it has to apply elsewhere. A row there decides nothing in another story. The book tier, `books/<book>/fixups/*.tsv`, is for a row that several files of the book need and that is right in every story of the author: the author's name and initials, which the front and back matter use, or a name the reach report shows to be the same person in each story. The collection tier, `books/fixups/`, is for a row that is true of any text of any book: the American spelling of one word, a word with one sense and one pronunciation, the words of the shared templates. A word row in either of these two wide tiers also takes the ✢ away in every story added later, so the build does not ask about the word there; only a `wide` row of that story's decisions file shows it. A row for the front or back matter of one book goes in that file's story tier, such as `fixups/colophon/`.
- **A wide-tier row is read against the reach report before it is kept.** Add the row, then run `uv run python -m qslex.books reach --rule <word> --excerpts 200 --no-doubt-check` and read every excerpt: each is a sentence of a story that is not built yet, with what the row wrote there. If one is wrong, or is another person, sense or language, the row goes in the story tier or gets a phrase. The report converts only the stories of the books' upstream repositories that are not built yet; a collection-tier row also decides every book not added yet, which nothing reads.
- **A phrase that matches only the place it is for.** A respelling, reading or dots row gets the words of its own sentence as its phrase, enough of them that the phrase occurs nowhere else in the story. Respellings and readings match in any case; a dots row matches in the case it is written in, except that a small first letter also matches a capital. To see every word a respelling or reading decided, search the decisions file for its file and line: `grep -F '<story>/respellings.tsv:12' books/<book>/decisions/<story>.tsv`. A dots row has no row in the decisions file, so search the story's text for its phrase.
- **An earlier decision is followed or questioned, not repeated another way.** Before you write a row, search every tier for its word: `rg -i '^<word>\t' books/fixups books/*/fixups`. If another story already decides it, write the same IPA, tag or dot and say so in the note ("as the fix-ups for Omnilingual chose"), or ask the owner why yours differs.
- **A note says what the row is based on, and a reviewer will check it.** Say what the word is in its sentence, which lexicon word the row follows, where a pronunciation comes from, and for a word or name of another language whether the row follows English usage or the language's own sounds. Cite the lexicon in a form the `note-lexicon` check reads, so the build tests the citation: "as the lexicon spells genetic dʒɪˈnetɪk", "the lexicon's audio", "end + notes as the lexicon has them". For any claim about other stories, say what was searched instead of writing "every".
- **An exception records a deliberate departure, with the real reason.** When a convention check fails, fix the text or the row. Write an exceptions.tsv row only when the departure is meant, and give the reason that is true, which a reviewer can check: f.s. is written fps because the owner modernized it. Never write one to make the build pass.
- **What the conventions do not settle goes to the owner** (step 9). Write the row that keeps the current practice, say in its note which practice it follows, and list the place for the owner.
- **Generated files are not edited.** Change a story only through `book.toml` and the fix-up files. `books/upstream/` is read-only, and `text/`, `decisions/`, `images/` and `revision.toml` are written by `make books`.

## The steps

### 1. Add the source

Add the story's `[[source]]` table, or the submodule and `book.toml` of a new book, as `books/README.md` says.

### 2. Build a draft

```sh
uv run python -m qslex.books --draft --no-doubt-check <book>
```

This writes the book's `text/` with the proofreading marks ⬌, ⚠️ and ✢ on the unresolved words, and its `decisions/`, and exits with status 1 while anything fails. `--no-doubt-check` leaves out the doubtful-word check (step 5) and takes about a third of the time. The report under `FAILED: <book>` has these parts:

- "unresolved words": each word with its status, its first lines in the upstream file and an excerpt (step 3).
- "failure of the check": a convention check (step 4).
- "fix-up rules decided nothing": an unused row, with its file and line. Remove it, or fix its key or phrase.
- Moved markup, replaced input, or a Latin letter left in the text: [docs/books.md](../../../docs/books.md#the-checks) says what each means. A key that merges the two parts of “Ph. D.” replaces Standard Ebooks' hair space between them (failures.md 4.5).

Status 2 means the book cannot be built at all, and the message names the file at fault.

### 3. Resolve the unresolved words

Write rows in the story tier and build again after each batch. Groups 1, 4 and 5 of failures.md have the details and the mistakes for each kind of row.

- ✢ **A word the lexicon lacks** gets a pronunciation row: its IPA in ReadLex's conventions (British, with `R` for an r that is not before a vowel), a C5 tag, and a note that names the lexicon word it is built from. Don't type Quikscript; the build spells the IPA. `NP0` makes the word a name wherever it is capitalized, so a word that is also a common word, or a word of a title, gets its common tag (failures.md 2.6).
- ✢ **An American spelling or a misspelling** of a lexicon word gets an alias.
- ✢ **An abbreviation** gets a spellings row, or a reading with a phrase when it can stand for more than one word (failures.md 2.11). An initialism follows the convention in `books/README.md` (failures.md 4.1).
- ✢ **A word of another language** that the book converts gets a row in the story tier, whose note says its basis (failures.md 5.3). A word that Standard Ebooks did not tag with `xml:lang` is first marked with a `[[language]]` table, and is then kept in Latin letters or converted, as its language is.
- ⚠️ **A constructed word** is built from affixes and can be wrong (Standish came out as stand + -ish). Read its letters, and give it a row when they are wrong.
- ⬌ **An ambiguous word** gets a respelling with a phrase. For have, has, used and supposed before "to" the IPA is that of the form (failures.md 1.6).

Before going on: the draft reports no unresolved word.

### 4. Answer the convention checks

Each check fails on a departure from a convention, and the report gives the place and what was written:

- `initialism`: write a story-tier spellings row with the first letter of each word the initialism stands for and the source's periods.
- `foreign`: give the word a row in the story tier, with its basis in the note.
- `folded`: give the accented word a row keyed with its accent.
- `wide-respelling`: give the row a phrase, or move it to the story tier.
- `note-lexicon`: correct the note, or the IPA it cites.
- `homophone`: alias the word to the lexicon word with the same sounds, or use the lexicon's IPA for the part they share.

Only when the departure is the owner's decision does it get an exceptions.tsv row, in the tier the report names. An exception that waives nothing fails the build as an unused row.

Before going on: the draft reports no check failure.

### 5. Decide the doubtful words

```sh
uv run python -m qslex.books --draft <book>
```

Without `--no-doubt-check` the build also reports each word whose spelling a tag chose and a second reading would write another way, with what the tag chose and what each reading says:

```text
“that”, written ðæt ·They·Tea (AJ0, AV0, CJT): tag IN; trf tag DT writes ·They·At·Tea; parse dem: dobj writes ·They·At·Tea
  line 39: ““Yes. We always find [that]—except, of course, at places like”
```

Decide each one by reading its sentence, in the upstream file when the excerpt is too short, and not by taking either reading. On two stories nobody had proofread, the transformer model's disagreement covered 91% of the tagger's errors, and 82% of the words it flagged were wrong, so about one flagged word in five is right as the tag wrote it. Write a story-tier respelling with the sentence's phrase and the row it needs, whether or not that is the row the tag chose; a row that confirms the tag counts as used. Its note says what the word is there, which a reviewer checks against the phrase.

For that, both rows have the IPA ðæt, so the row needs `pos`: `DT0` for the demonstrative, ·They·At·Tea, and `CJT` for the conjunction and the relative, ·They·Tea. Entry 1.1 of failures.md says how to tell them apart. A that of degree ("wait that long") gets `AV0`, which keeps the lexicon's ·They·Tea, and goes to the owner.

Before going on: the build reports no doubtful word.

### 6. Read the decisions file

`books/<book>/decisions/<story>.tsv` has a row for each decision the converter made without a mark: about 700 rows for "The Call of Cthulhu" and 950 for "Omnilingual". For a new story, read every row: the census that found the 27 committed errors read these same decisions, and in a sample of 200 words that no second reading flagged, 1 was still wrong.

```sh
F=books/<book>/decisions/<story>.tsv
cut -f4,8 "$F" | sort | uniq -c | sort -rn                  # the rows by kind
awk -F'\t' '$4 == "tag"' "$F" | sort -f -t$'\t' -k2,2 -s    # the tag rows, word by word
```

Columns: the upstream line, the word, an excerpt, the kind, what was written, the alternatives, the evidence, and `wide` for a rule of the collection or book tier with no phrase. Spellings are given as IPA, letter names and C5 tags. What to check in each kind:

- `tag`: is the spelling right for the word's sense? Read every that by its letter names, opening the upstream line (`sed -n '<line>p' books/upstream/<repository>/src/epub/text/<story>.xhtml`) when six words do not settle it; read and other verb tenses; a capitalized common word tagged NNP, which gets the proper noun's row (Reading); a dialect word written as another word (Col’ as colonel).
- `respelling`, `reading`: is each word the row decided the place it was written for?
- `pronunciation`, `alias`, `spelling`, `clitic`, `name`, `title`, `dot` (all `wide`): a row written for another text decided this word. Read it as if the word were unmatched: the right person, sense, language and dot?
- `dot-entity`: is the word a name by the conventions? Not a title of a work, a period of time, a capitalized common noun, a nationality word, an interjection, or a capital that only begins a sentence.
- `dot-title`: is the word after the title a name?
- `no-dot-nnp`, `no-dot-mid`, `no-dot-inside`: is the word a name, or a word for a being, that needs a dot? `no-dot-norp`: is the nationality word the first word of a name (the Hittite Empire)?
- `before-to`: the right form of have, has, used or supposed?
- `letter`, `apostrophe`, `full-form`, `folded`: a, I or O written as a letter's name; a ’ written as nothing; a contracted word written in full; an accented word looked up as another word. Is each right?

Write a row for every wrong decision, build again, and read the rows that changed: `git diff books/<book>/decisions/`.

Before going on: every row has been read, and every wrong one has a row.

### 7. Read for what no signal reports

Some mistakes leave no row in the decisions file and fail no check. Group 8 of failures.md lists them with the search for each. At least:

- Initials in names: an initial with no row is written as the letter's name, with a dot of its own and no mark. Search the story with `rg -n 'z3998:given-name'`, which finds the ones Standard Ebooks marks, and with `rg -n -o '\b[A-Z]\. [A-Z][a-z]+'` for the others, and give each initial an initials row.
- Capitalized words for a being at the start of a sentence (They, His, It, Thing), which have no row.
- Every story-tier row with an empty phrase, and every dots row: read each occurrence of its word or phrase in the story.
- The text kept in Latin letters, to be sure each piece is meant to be: `sed -n '/<body/,$p' books/<book>/text/<story>.xhtml | rg -o '>[^<>]*[A-Za-z][^<>]*<' | sort | uniq -c`. In Omnilingual that is the Martian words; elsewhere it can be a Roman numeral, a name or URL of the front and back matter, or a word a `[[language]]` table keeps where it is English.
- An earlier Quikscript edition of the story, if there is one: align it with the new text by the gloss titles and compare each word's letters and namer dot. For Omnilingual this found missing dots, a missing initialism row and contractions that the converter now writes by the Manual's §III.

### 8. Read every wide-tier row against the reach report

For each row you added to or changed in `books/fixups/` or `books/<book>/fixups/*.tsv`, run the reach report for it, as "Rules for every row" says, and read every excerpt. Then build every book (`uv run python -m qslex.books --draft`), because a wide row also changes the books already built, and read every changed row of their decisions files.

### 9. Put the open questions to the owner

List each case the conventions do not settle in your report to the owner, with the file and upstream line, the sentence quoted, what is written in letter names and IPA, the choices, and the row that follows the current practice meanwhile. These are open:

- How far a foreign name follows its own language's sounds. No check enforces either way, and each row's note says which basis it follows (failures.md 5.3).
- Capitalized pronouns and words for beings (They, Them, Thing). They are dotted today by an earlier decision; write `yes` dots rows as "The Call of Cthulhu" does, and list them.
- Named events, such as the Thirty Days' War, which is dotted today.
- The that of degree ("that long"), which the lexicon writes ·They·Tea; the Manual says only that that is "spelt in full only when demonstrative".

The entries of failures.md that end in a question for the owner add to these.

### 10. Have the story reviewed

Start a second agent that has not seen your work, with the brief in [review.md](review.md) and its placeholders filled in. Do not tell it which rows you doubt. When it reports, correct each row it shows wrong, narrow each row it shows reaching too far, and add its questions to yours. Build again, and repeat steps 4 to 6 for the rows that changed.

### 11. Finish the book

Set `revised` in `book.toml` to the time of this revision in UTC, later than the one in `revision.toml`, and run `make books`. Run `git diff --stat books/`: the story's text, decisions file and fix-ups, `book.toml` and `revision.toml` change, and `text/endnotes.xhtml` when the story refers to a note. A changed decisions file of another story means a shared row reached it: read every changed row. Run `make check`, then `make pages validate-epub`, and read the story's page with `make serve-locally`. Commit only when the owner asks; `books/README.md` lists the files that belong in the commit.

For the pages:

- Open the `http://` address that `make serve-locally` prints; Safari on a phone may try HTTPS first.
- Headless Chrome does not make a window narrower than about 500px. For a phone-width screenshot, load the page in a 390px iframe of a page served from the same origin. The color scheme follows the system's unless `--blink-settings=preferredColorScheme=0` (dark) or `=1` (light) is given. A URL fragment may not scroll the page before the screenshot is taken, so scroll from the frame's page after `document.fonts.ready`.

## Changing a built story or a shared row

After a change to a fix-up row, the lexicon or the converter, run `make books` and read every changed row of every decisions file (`git diff books/*/decisions/`). Each changed row is a word whose spelling or dot changed. The text files show the same change only as Private Use Area characters.

## Reading Quikscript

Quikscript is in the Private Use Area, which terminals and many editors show as nothing. In code, write the letters as escapes or build them from `qslex.letters`; in notes and reports, write letter names. The CLI has no option to print letter names; review.md, under "Tools", has the command that prints them and the command that converts one sentence with a story's tiers.
