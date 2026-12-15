# Books

This is the spec for [`src/qslex/books/`](../src/qslex/books), which builds the Quikscript text of the books under [`books/`](../books). Each book is made from a [Standard Ebooks](https://standardebooks.org/) source repository: either the whole of a collection, whose stories are added to the book one at a time, or one story taken out of a collection. Each story is converted by the [transliterator](latin2qs.md) with [fix-ups](fixups.md). The build lists the decisions the converter made without a proofreading mark ([the decisions files](#the-decisions-files)), fails on the ones a second model reads another way ([doubtful words](#doubtful-words)), and fails on a departure from a convention that no exception records ([the convention checks](#the-convention-checks)). A report that is run on demand shows what the fix-ups shared by a book’s stories decide in the stories the book does not have yet ([the reach report](#the-reach-report)). It also writes the book's front and back matter from shared templates ([The front and back matter](#the-front-and-back-matter)), writes the notes its stories refer to ([Endnotes](#endnotes)), puts in the illustrations its manifest declares ([Illustrations](#illustrations)), and copies Standard Ebooks' cover ([The cover](#the-cover)). A second command, `site`, makes web pages from those files ([the web edition](#the-web-edition)), and a third, `epub`, makes an EPUB of each book from the same files ([the EPUB edition](#the-epub-edition)). The build records a digest of each book's EPUB with the book's revision, so the EPUB cannot change without a new revision ([the revision record](#the-revision-record)).

The package calls only the public API of `qslex.latin2qs` and `qslex.fixups`: for example, it takes the words of a phrase from `Piece.words`, its excerpts of unresolved words from `excerpt()`, which strict mode uses too, and the Doc of each run from `Run.doc` ([What a decision rests on](latin2qs.md#what-a-decision-rests-on)). `tests/test_books.py` fails when it imports a name that begins with an underscore from either module, or reads such an attribute.

## Layout

```text
books/
  README.md
  fixups/*.tsv                  the collection tier of fix-ups, shared by every book
  upstream/<se-repository>/     a Standard Ebooks source repository, as a git submodule
  templates/                    the web edition’s page templates, shared stylesheets and script
  templates/matter/*.xhtml      the templates of the front and back matter, shared by every book
  templates/epub/               the templates of the EPUB’s package and navigation documents, and its stylesheet
  <author_title>/               one book, named with Standard Ebooks’ author_title slug
    book.toml                   the manifest
    fixups/*.tsv                the book tier of fix-ups, for every file of the book
    fixups/<name>/*.tsv         a story tier of fix-ups, for the file <name>.xhtml only
    fixups/endnotes/*.tsv       the story tier of the endnotes, for text/endnotes.xhtml only
    local.css                   the book’s stylesheet for the web edition and the EPUB, if it needs one
    illustrations/<picture>     the picture of each illustration the manifest declares, kept by hand
    text/<name>.xhtml           the generated Quikscript text, committed
    text/endnotes.xhtml         the notes the stories refer to, generated and committed, for a book that has any
    decisions/<name>.tsv        the decisions file of text/<name>.xhtml, generated and committed
    images/cover.svg            the cover, copied from the upstream repository, committed
    images/<picture>            each picture of illustrations/, copied by the build, committed
    revision.toml               the record of the EPUB’s revision, generated and committed
```

The upstream repositories are read and never edited. Git’s submodule pin records which commit of each one a book is built from, so the manifest does not record it. [`books/README.md`](../books/README.md) says how to add a book and how to move a submodule to a newer commit.

## Running it

The build needs the `books` extra, which installs what the `translit` extra does, and for the check of [doubtful words](#doubtful-words) the spaCy model en_core_web_trf and PyTorch, which are in the dev dependency group and in no extra. `uv sync` installs all of them.

```sh
make books                                                     # build every book and write its text and cover
uv run python -m qslex.books h-p-lovecraft_short-fiction       # build one book
uv run python -m qslex.books --check                           # what `make check` runs
uv run python -m qslex.books --draft h-p-lovecraft_short-fiction
uv run python -m qslex.books --draft --no-doubt-check h-p-lovecraft_short-fiction
uv run python -m qslex.books --check --second-readings        # also list what the second readings disagree about
uv run python -m qslex.books reach --rule mate                # the reach report, for one rule
```

- `BOOK …` names books by their directory under `books/`. With none, every directory there that has a `book.toml` is built, in name order.
- `--check` builds in memory and writes nothing. It fails when a book fails one of [the checks](#the-checks), when a file in a book’s `text/`, `decisions/` or `images/` directory is missing, differs from a fresh build, or is not produced by the build, such as an endnotes file for a book whose stories no longer refer to a note, or when the book’s `revision.toml` is missing or does not hold the book’s `revised` and the digest of the EPUB made from the fresh build ([the revision record](#the-revision-record)). Hidden files, whose names begin with a dot, are not checked.
- `--draft` writes each book’s text, decisions files, cover and pictures even when the book fails a check, with the proofreading marks ⬌, ⚠️ and ✢ left on the unresolved words, and still exits with status 1. A doubtful word has no mark in the text or in the decisions file: the report lists it. It also writes them when the book’s EPUB has changed and `revised` is not later than the recorded revision, but it does not write the record then. A book that passes every check is written as without `--draft`. This is the way to write fix-ups: build a draft, search it for the marks, add rows, and build again.
- `--no-doubt-check` builds without the second readings of the check of [doubtful words](#doubtful-words), so it needs neither en_core_web_trf nor PyTorch and takes about a third of the time. No doubtful word is reported. The text and the decisions files are the same either way, and both are written and compared. `make books` and `make check` do not pass it.
- `--second-readings` lists, under each book, every place where a second reading disagrees with a decision and nothing fails ([the other disagreements](#the-other-disagreements)). Without it the build prints one line that counts them.
- `--out DIR` writes each book’s text, decisions files, cover, pictures and revision record to `DIR/<book>/text/`, `DIR/<book>/decisions/`, `DIR/<book>/images/` and `DIR/<book>/revision.toml` instead of the book’s own directory, and `--check` compares them there.
- `--books-dir DIR` reads the books, `upstream/`, `fixups/` and `templates/matter/` from `DIR` instead of `books/`.
- `--lexicon DIR` names the directory with `quikscript-lexicon.json`, as for the transliterator.

Without `--check`, a book that passes every check has its text, decisions files, cover and pictures written, and any other file in its `text/`, `decisions/` and `images/` directories is removed, except hidden files. Its revision record is checked and written as [the revision record](#the-revision-record) describes. A book that fails a check, or whose EPUB has changed without a later revision, has nothing written, unless `--draft` is given.

The exit status is 0 when every book passes, 1 when a book fails a check, its EPUB has changed without a later revision, or a file differs from a fresh build, and 2 when a book cannot be built at all: its `book.toml` is not valid; its `edition-url` is not the upstream edition’s; its upstream repository is not checked out; a source file, a template, the upstream `content.opf`, colophon, endnotes file or cover, or a picture of an illustration, is missing or cannot be used; a file in the book’s `illustrations/` is not named by an illustration; an edit the manifest asks for cannot be made ([the manifest’s edits](#the-manifests-edits)); the stories’ note references cannot be numbered ([Endnotes](#endnotes)); a fix-up file has an error; a fix-up directory is where no tier can be ([The fix-up tiers](#the-fix-up-tiers)); its EPUB cannot be made; or its `revision.toml` is not a record as the build writes it. The messages name the file at fault. The status is also 2, before any book is built, when en_core_web_trf or PyTorch is not installed and `--no-doubt-check` is not given ([doubtful words](#doubtful-words)). An upstream repository that is not checked out is reported with the command that checks it out, before spaCy is loaded:

```text
h-p-lovecraft_short-fiction cannot be built: books/upstream/h-p-lovecraft_short-fiction is not checked out. Check it out with:
    git submodule update --init books/upstream/h-p-lovecraft_short-fiction
```

## The manifest

Each book’s `book.toml` says where its text comes from:

```toml
title = "Short Fiction"
author = "H. P. Lovecraft"
upstream = "h-p-lovecraft_short-fiction"
edition-url = "https://standardebooks.org/ebooks/h-p-lovecraft/short-fiction"
description = "a collection of short stories and novellas"
released = 2026-12-14
revised = 2026-12-14T20:00:00Z
convert-languages = ["x-chthonic", "kl"]

[[source]]
file = "src/epub/text/the-call-of-cthulhu.xhtml"
```

| Key                 | Required | Meaning                                                                                                   |
| ------------------- | -------- | --------------------------------------------------------------------------------------------------------- |
| `title`             | yes      | the book’s title, in Latin letters                                                                         |
| `author`            | yes      | the author’s name, in Latin letters                                                                        |
| `upstream`          | yes      | the name of the upstream repository’s directory under `books/upstream/`                                    |
| `edition-url`       | yes      | the URL of the Standard Ebooks edition; the build checks that it is the `<dc:identifier>` of the upstream `content.opf`, and the imprint and colophon link to it |
| `description`       | yes      | what the book is, as the colophon’s first sentence says it: “*title* is *description* by *author*.”         |
| `released`          | yes      | the date the book’s EPUB was first released, a TOML date without a time, such as `2026-12-14`; the EPUB’s `dc:date` |
| `revised`           | yes      | the date and time of the EPUB’s current revision, a TOML date-time in UTC to the second, such as `2026-12-14T20:00:00Z`; the EPUB’s `dcterms:modified` and the timestamp of every file in it ([the revision record](#the-revision-record)) |
| `convert-languages` | no       | the `xml:lang` tags whose text is converted to Quikscript instead of being kept in Latin letters; empty by default |
| `[[language]]`      | no       | one table for each set of words of an upstream file that Standard Ebooks does not mark with their language ([words in another language](#words-in-another-language)) |
| `language.file`     | yes      | the upstream file’s path inside the repository: a source’s `file`, or the endnotes file the sources refer to |
| `language.lang`     | yes      | the language tag the words are marked with, such as `x-martian`                                             |
| `language.words`    | yes      | the words, each matched as a whole word, with its case                                                     |
| `[additions]`       | no       | markup that this book adds to a file of the matter ([additions to the matter](#additions-to-the-matter))     |
| `additions.colophon` | no      | paragraphs added to the colophon after the cover’s credit                                                  |
| `additions.uncopyright` | no   | paragraphs added to the Uncopyright after its paragraph about other countries                              |
| `[[source]]`        | yes      | one table for each upstream file the book is built from, in reading order                                  |
| `source.file`       | yes      | the file’s path inside the upstream repository, with forward slashes                                       |
| `source.extract`    | no       | the `id` of the element that holds the story, for a book of one story taken out of a collection file       |
| `[[source.illustration]]` | no | one table for each picture the build puts into the source’s text ([illustrations](#illustrations))         |
| `illustration.file` | yes      | the picture’s file name in the book’s `illustrations/` directory, ending in `.png`, `.jpg` or `.jpeg`       |
| `illustration.alt`  | yes      | the picture’s alt text, in English                                                                         |
| `illustration.after` or `illustration.before` | one of them | text of the paragraph or heading the picture goes after or before |

Each source is written to the book’s `text/` directory under the source file’s own name, beside the four files of the front and back matter. Both dates are set by hand, and nothing reads them from git or the clock. The build checks the manifest and fails, naming the file, on an unknown or missing key, on an empty or mistyped value, on a `title` or `author` without an ASCII letter or digit, from which the book’s URL is made, on a `released` with a time, on a `revised` without a time or in another time zone than UTC or with a fraction of a second, on a `revised` earlier than `released`, on an `upstream` that is not a single directory name, on an `edition-url` that does not begin with `https://standardebooks.org/ebooks/`, on a `file` that is not a relative `.xhtml` path without `.` or `..` parts, on an `extract` with whitespace, on a `convert-languages` entry that is English (an English element is always converted), has whitespace or is repeated, on two sources whose files have the same name, on a source with the name of a file of the front or back matter (`titlepage.xhtml`, `imprint.xhtml`, `colophon.xhtml`, `uncopyright.xhtml`) or of the endnotes (`endnotes.xhtml`), on an illustration whose `file` is not a file name of ASCII letters, digits, dots, hyphens and underscores with one of the suffixes, whose `alt` is empty, or that gives both or neither of `after` and `before`, on two illustrations of the same picture, on a `[[language]]` table without one of its keys or whose words are not distinct words without whitespace or markup, and on an `[additions]` key that is not `colophon` or `uncopyright`. Language tags are compared without regard to case.

When the build runs, it reads the `<dc:identifier>` that the `unique-identifier` of the `<package>` in the upstream `src/epub/content.opf` names, and stops with status 2 when `edition-url` is not that URL:

```text
h-p-lovecraft_short-fiction cannot be built: books/h-p-lovecraft_short-fiction/book.toml: edition-url https://standardebooks.org/ebooks/h-p-lovecraft/short-fiction is not the URL of the upstream edition, …, which is the <dc:identifier> in books/upstream/h-p-lovecraft_short-fiction/src/epub/content.opf
```

## The transformation

Each source file is changed before its words are converted. The edits are made on the text of the tags: a tag is found with a regular expression, and only the characters the edit changes are replaced, so everything else in Standard Ebooks’ file, such as indentation, attribute order and the spelling of character references, stays as written. No parser is used beyond the standard library’s `re`.

A source without `extract`, which is how a collection’s stories are built, keeps Standard Ebooks’ structure: the story stays in its `<article>`, its title stays an `<h2>`, and its chapter headings stay `<h3>`. Only the language tags change (step 5 below). So replacing each gloss span of the output by its title gives back the upstream file, except for the two language attributes and the parentheses, which the converter writes as the Manual’s angled ones ([What is not copied](latin2qs.md#what-is-not-copied)).

A source with `extract`, which makes a book of one story out of a collection file, is changed in these ways:

1. **The story is extracted.** With `extract`, the element with that `id` is found in `<body>`, and its content replaces the content of `<body>`. The other stories of the collection are left out.
2. **The `<article>` is removed.** The element named by `extract`, such as `<article id="the-call-of-cthulhu" epub:type="se:short-story">`, is not kept around its content. In Standard Ebooks’ books of a single work, `<body>` holds the work’s sections directly, with no element around the whole work: *The Turn of the Screw* has `<body epub:type="bodymatter z3998:fiction"><section id="chapter-1" epub:type="chapter">`. A story extracted from a collection is now the whole book, so its `<header>` and `<section>` elements are put directly in `<body>`, whose `epub:type` already says the work is fiction. The element’s `id` and `epub:type` are dropped with it.
3. **The indentation the element added is removed.** Each line of the content loses the whitespace by which the element’s start tag was indented more than `<body>`’s, one tab for a story in an SE collection, so the file is indented as a single-work file is.
4. **Headings are promoted.** Every heading in the content is raised by the same number of levels, so that the highest becomes `<h1>`. In an SE collection the story’s title is an `<h2>` and its chapter headings are `<h3>`, so the title becomes `<h1>` and the chapter headings `<h2>`.
5. **Language tags.** The root element’s `xml:lang` becomes `en-Qaas`, the [tag for Quikscript text](conformance.md#the-language-tag). The `<title>` in `<head>` stays in Latin letters, so it is given the root’s original `xml:lang`, which is `en-US` for Standard Ebooks’ American books. An element kept in Latin letters keeps its own `xml:lang`. An element in a language listed in `convert-languages` also keeps its `xml:lang`, such as `x-chthonic`, although its text is now in Quikscript: a private-use tag cannot take a script subtag.

Step 5 is made with or without `extract`. A file’s lines are not added or removed inside the parts that are kept, so every report gives the line in the upstream file.

The converter then reads the file as markup, with these [markup rules](latin2qs.md#markup):

- `<head>` is skipped: its content is copied unchanged.
- An element is kept in Latin letters when it has the attribute `translate="no"`, which the [front and back matter](#the-front-and-back-matter) put on names, URLs and license identifiers; when its `epub:type` includes `z3998:roman`, so a Roman numeral such as the I of a chapter heading is written as it is; or when its `xml:lang` is not English and is not in `convert-languages`. An element whose language is in `convert-languages` is converted, so the invented language of `<i xml:lang="x-chthonic">` gets the Quikscript spellings that its fix-ups give it, while `<i xml:lang="kl">` stays in Latin letters. Everything else is converted.
- The grade is Senior, the default `Options()`. A Junior edition would be built by the same code with `Options(junior=True)` and written to a directory of its own (`qslex.books.build.Edition`).

## The manifest’s edits

After the structural edits, the build makes the edits the manifest asks for, in this order: it marks words with their language, puts in the illustrations, and numbers the note references ([Endnotes](#endnotes)). Like the structural edits, they are made on the text of the tags, so the rest of the file stays as written, and every report still gives the line in the upstream file: a marked word stays on its line, and each line of an illustration is reported at the line of the paragraph or heading it is next to.

### Words in another language

Standard Ebooks marks a word of another language with `xml:lang`, as in `<i xml:lang="x-martian">Doma</i>`, but some of its texts leave a word unmarked in one place, or a note quotes a word in plain text. A `[[language]]` table marks such words:

```toml
[[language]]
file = "src/epub/text/omnilingual.xhtml"
lang = "x-martian"
words = ["Kukan", "Mastharnorvod"]
```

Each whole-word occurrence of a word in the text of the file’s `<body>` is put in `<span xml:lang="x-martian">`, which adds no line and changes nothing a reader sees. A word is matched with its case, and not where a letter, digit, underscore or apostrophe is directly before or after it, so Sar is not matched inside Sarfalddavas. An occurrence inside an element already in that language is left as it is. The span is then kept in Latin letters, or converted when its language is in `convert-languages`, as any element in that language is ([the transformation](#the-transformation)).

`file` is a source’s `file`, or the endnotes file the sources refer to, as a path inside the upstream repository. The build stops with status 2 when the book is not built from the file, and when a word has no occurrence to mark, because the table would decide nothing.

### Illustrations

A Standard Ebooks edition can lack pictures that another edition of the work has, such as the illustrations of a story’s first publication. A `[[source.illustration]]` table puts one into the text of the source it follows:

```toml
[[source.illustration]]
file = "omnilingual-3.png"
alt = "A bald old man looks through a magnifying glass at a dark sheet of paper in his other hand. …"
after = "leafing quickly through the stack of photostats."
```

- `file` is the picture’s file name in the book’s `illustrations/` directory, which is kept by hand. The build copies each picture to the book’s `images/` directory, beside the cover, and stops with status 2 when a picture is missing and when `illustrations/` has a file that no illustration names. Hidden files are not checked.
- `after` or `before` gives the picture’s place: text of the paragraph or heading the picture goes after or before. It is matched against the text of each `<p>` and `<h1>` to `<h6>` in `<body>`, with tags removed, `<br/>` read as a space, character references decoded, word joiners and soft hyphens removed, and each run of whitespace made one space, so it can be copied from the text as a reader sees it. The text must be in exactly one paragraph or heading, and the build stops with status 2 when it is in none or in more than one, and says how many. The paragraph or heading must stand on lines of its own and must not be in an `<hgroup>`, which can hold only headings and paragraphs.
- `alt` is the alt text, in English. It is an attribute, which the converter does not change, so it stays in Latin letters: it is for a reader who cannot see the picture, and a screen reader cannot read Quikscript ([limitations](#limitations)).

Each picture is a `<figure>` in Standard Ebooks’ markup, on lines of its own next to its paragraph or heading and indented as it is:

```xml
<figure id="illustration-3">
	<img alt="A bald old man looks through …" src="../images/omnilingual-3.png" xml:lang="en-US" epub:type="z3998:illustration"/>
</figure>
```

The figures of a file are numbered `illustration-1`, `illustration-2` and on in reading order, whatever the order of their tables, and the build stops with status 2 when the file already has an element with one of those ids. The `<img>` has the `xml:lang` of the text kept in Latin letters, which the build gives the `<title>`, because the alt text is in that language and the document is `en-Qaas`. The picture’s path, `../images/<file>`, is its place in the EPUB, where `images/` is beside `text/` as in the book’s directory ([the web edition](#the-web-edition) gives it the same path).

No List of Illustrations is written yet. Standard Ebooks gives a book with illustrations a `loi.xhtml` that lists them; a book here could have one made from its manifest’s tables.

## Endnotes

A Standard Ebooks collection has one `endnotes.xhtml` for all its stories, with the notes numbered through the collection, and a story refers to a note with a note reference:

```xml
<a href="endnotes.xhtml#note-1" id="noteref-1" epub:type="noteref">1</a>
```

A book here can hold some of a collection’s stories, so it has only the notes they refer to. When a source refers to a note, the build writes `text/endnotes.xhtml` from the upstream endnotes file:

1. The note references are the `<a>` elements whose `epub:type` includes `noteref`, in the sources in reading order. They are numbered from 1 in that order.
2. Each reference links to `endnotes.xhtml#note-N`, and gets the `id` `noteref-N` and the text `N`, where N is its number.
3. The endnotes file is the upstream one with the structural edits of a source without `extract` ([the transformation](#the-transformation)), whose list of notes, the `<ol>` in the element whose `epub:type` includes `endnotes`, holds only the notes the references link to, in the order of their numbers. Each note’s `<li>` gets the `id` `note-N` and the `epub:type` `endnote`, the EPUB Structural Semantics term for one note of a list of endnotes, which Standard Ebooks’ source files leave off. Its backlink, the `<a>` whose `epub:type` includes `backlink`, links to `noteref-N` in the file of the book’s text that refers to the note.

So the reference and the note have Standard Ebooks’ markup for notes, `noteref` on the reference and `endnotes` and `endnote` around the note, which a reading system that shows a note as a pop-up reads. A book whose stories refer to no note has no endnotes file. The file is converted like a story, with a story tier of its own, `fixups/endnotes/`, and its words are reported at their lines in the upstream endnotes file. It comes after the stories and before the colophon, where Standard Ebooks puts it.

The build stops with status 2 when a reference’s `href` is not a file with a fragment, when the references link to notes in more than one file, when a note is referred to twice, when a reference has no `id` or its text is not a number, when the endnotes file has no list of notes or a note in it has no `id` or does not stand on lines of its own, and when a reference links to a note the file does not have.

## The fix-up tiers

Each file of a book’s text is converted with three tiers of fix-ups, from the most general to the most specific:

1. **The collection tier**, `books/fixups/*.tsv`, for every file of every book: words that more than one book uses, and the words of the front and back matter, whose templates every book shares.
2. **The book tier**, `books/<book>/fixups/*.tsv`, for every file of the book, the front and back matter included.
3. **The story tier**, `books/<book>/fixups/<name>/*.tsv`, for the file `text/<name>.xhtml` only, where `<name>` is the source file’s name without `.xhtml`. A collection of forty stories keeps the rows that are written for one story, such as a dots row for one of its sentences, in that story’s tier, so they cannot apply to another story. The front and back matter can have story tiers too, named `titlepage`, `imprint`, `colophon` and `uncopyright`, and so can the endnotes of a book that has them, named `endnotes`.

A row in a later tier replaces a row of an earlier tier with the same key ([Fix-ups: tiers](fixups.md#tiers)), so the story tier takes precedence over the book tier, and the book tier over the collection tier. Each tier can also have an `exceptions.tsv`, whose rows record the deliberate departures from [the convention checks](#the-convention-checks). Each file is converted with its own `load_fixups()` of the three directories; a file without a story tier is converted with the first two.

`load_fixups()` reads only the `.tsv` files directly in a directory, so the story tiers inside the book tier are not read as part of it. The build fails with status 2 on a directory in the book tier that is not named after a file of the book’s text, on a directory inside a story tier, and on a directory inside the collection tier, because their rows would never be read. Hidden directories, whose names begin with a dot, are not checked.

## The front and back matter

Every book has four files of front and back matter, written to its `text/` directory beside the stories: `titlepage.xhtml` and `imprint.xhtml` before them, and `colophon.xhtml` and `uncopyright.xhtml` after them, in the order of a Standard Ebooks book. Each is made from a template in `books/templates/matter/`, a standalone XHTML file in Standard Ebooks’ markup and in English. The build fills in the template’s placeholders, removes each comment that stands on lines of its own, and then converts the file as it converts a source without `extract`: the same fix-up tiers, the same checks, and the same gloss spans. A report about a file of the matter names its template, with the template’s line.

| Placeholder           | Text                                                                                      |
| --------------------- | ----------------------------------------------------------------------------------------- |
| `__QS_TITLE__`        | the manifest’s `title`                                                                    |
| `__QS_AUTHOR__`       | the manifest’s `author`                                                                   |
| `__QS_DESCRIPTION__`  | the manifest’s `description`                                                              |
| `__QS_EDITION_URL__`  | the manifest’s `edition-url`                                                              |
| `__QS_WEB_PATH__`     | the book’s path on the site under `books/`, such as `h-p-lovecraft/short-fiction` ([the web edition](#the-web-edition)) |
| `__QS_PRODUCERS__`    | the producers of the Standard Ebooks edition, from its colophon                           |
| `__QS_SOURCES__`      | what the Standard Ebooks edition is based on, from its colophon                           |
| `__QS_PAINTING__`     | the title of the painting the cover is adapted from, from its colophon                    |
| `__QS_YEAR__`         | the year the painting was completed, from its colophon                                    |
| `__QS_ARTIST__`       | the painter, from its colophon                                                            |
| `__QS_COLOPHON_ADDITION__` | the manifest’s `additions.colophon`, or nothing ([additions to the matter](#additions-to-the-matter)) |
| `__QS_UNCOPYRIGHT_ADDITION__` | the manifest’s `additions.uncopyright`, or nothing                                 |

The manifest’s values are escaped for XML, but for the additions, which are markup. Each value is put on one line, so each line of the filled template is a line of the template. A placeholder that stands on a line of its own and is given nothing is removed with its line. A placeholder the build does not know is an error with status 2.

- **The titlepage** has the title as its title heading and the author’s name in `<b epub:type="z3998:author z3998:personal-name">`, as Standard Ebooks’ titlepages mark it. The web edition takes the book’s title and author in Quikscript from it.
- **The imprint** says, in a paragraph kept in Latin letters, what a Quikscript edition is and how to see a word in ordinary spelling, which is different for each edition ([sentences for one edition](#sentences-for-one-edition)); then that the edition is published by Quikscript Library and is the Standard Ebooks edition written in Quikscript; then Standard Ebooks’ public-domain paragraph, adapted.
- **The colophon** says what the book is, which Standard Ebooks edition it was made from, who produced that edition and what it is based on, where its cover comes from, and how it was put into Quikscript, and asks readers to report wrong spellings.
- **The Uncopyright** is Standard Ebooks’ Uncopyright, which is the same in every Standard Ebooks book, with “this ebook” written as “this edition” and the Quikscript spellings added to the work its contributors dedicate to the public domain. The template’s comment lists the changes.

### Additions to the matter

A book can add paragraphs to its colophon and its Uncopyright, for something only it has, such as the illustrations that the Piper collection takes from another edition. The manifest’s `[additions]` table gives them as markup in Standard Ebooks’ style:

```toml
[additions]
colophon = '''<p>The illustrations of “Omnilingual” are by<br/>
<b epub:type="z3998:personal-name" translate="no" xml:lang="en-US">Kelly Freas</b>, …</p>'''
```

The colophon’s template has the placeholder `__QS_COLOPHON_ADDITION__` on a line of its own after the cover’s credit, and the Uncopyright’s has `__QS_UNCOPYRIGHT_ADDITION__` after its paragraph about other countries. The markup is put on the placeholder’s line, as every value is, and converted with the rest of the file, so a word in it is reported at that line of the template. For a book that adds nothing, the line is removed, so its file is as the template has it. A person named in an addition is marked with `translate="no"` and `xml:lang`, as the templates mark names ([text kept in Latin letters](#text-kept-in-latin-letters)). The build stops with status 2 when an addition is not well formed on its own: a start tag without its end tag, an end tag without its start tag, or a < or & that begins no tag or character reference.

### Sentences for one edition

A sentence that is true of only one edition is written in the template once for each edition, each in an element with the attribute `data-edition`, whose value is `web` or `epub`. The book build converts both, and the committed file has both. The web edition removes each element whose `data-edition` is `epub`, with its content, and replaces each whose `data-edition` is `web` by its content; the EPUB does the opposite (`qslex.books.markup.for_edition`). The attribute on a self-closing tag, or with another value, fails the site and `epub` commands. Each element holds the space before its sentence, so the sentences around it are spaced the same in both editions.

The imprint’s paragraph in Latin letters is the only place that has such sentences. The web edition’s sentence tells the reader to hover over or tap a word to see it in ordinary spelling. The EPUB has no glosses, so its sentence gives the address of the book’s page in the web edition and tells the reader to hover over or tap a word there:

```xml
<p translate="no" xml:lang="en-US">This is a Quikscript edition. Quikscript is Kingsley Read’s phonetic alphabet for English.<span data-edition="web"> Hover over or tap a word to see it in ordinary spelling.</span><span data-edition="epub"> In the web edition of this book, at <a href="https://library.quikscript.net/books/__QS_WEB_PATH__/">library.quikscript.net/books/__QS_WEB_PATH__</a>, hover over or tap a word to see it in ordinary spelling.</span> More at <a href="https://library.quikscript.net/">library.quikscript.net</a>.</p>
```

The rest of the front and back matter is true of both editions: “this edition” in the colophon and the Uncopyright is the Quikscript edition in either form, and the cover and typeface they credit are in both.

### Text kept in Latin letters

An element with the HTML attribute `translate="no"` is kept in Latin letters, with whatever `xml:lang` it has. The templates put it, with `xml:lang="en-US"`, on the names of real people credited for the edition or its artwork, on URLs written as text, on license identifiers such as CC0, and on the imprint’s first paragraph. A person’s name is not given a pronunciation: it is written as the person writes it.

### The credits

The producers, the sources and the cover’s credit are read from the upstream repository’s `src/epub/text/colophon.xhtml` each time the book is built, so they are never typed into this repository. Standard Ebooks writes them in a fixed form. The build reads each `<p>` of the colophon with its `<br/>` tags removed and its whitespace collapsed, and matches these two paragraphs in full:

```text
This ebook was produced for <a href="https://standardebooks.org/">Standard Ebooks</a> by NAMES, and is based on SOURCES.
The cover page is adapted from <i epub:type="se:name.visual-art.painting">TITLE</i>, a painting completed in <time>YEAR</time> by ARTIST. The cover and title pages feature the … typefaces created in … by ….
```

- NAMES is a list of one name (“A”), two (“A and B”) or more (“A, B, and C”), and each name, like ARTIST, is a link, `<a href="…">Name</a>`, or `<b epub:type="z3998:personal-name">Name</b>`, which can hold an `<abbr>` of initials, as in `<b epub:type="z3998:personal-name"><abbr epub:type="z3998:given-name">L. N.</abbr> Yaddanapudi</b>`. Each is given `translate="no"` and the colophon’s `xml:lang`, so it is kept in Latin letters, and the list is written again with the same separators.
- SOURCES is copied as written and converted, with its links. A `<b epub:type="z3998:personal-name">` in it, such as the transcriber of a Project Gutenberg text, is kept in Latin letters.
- The sentence about the cover’s typefaces is left out.

When either paragraph is missing, or is not in that form, the book cannot be built, and the message quotes the paragraph and the form:

```text
h-p-lovecraft_short-fiction cannot be built: books/upstream/h-p-lovecraft_short-fiction/src/epub/text/colophon.xhtml: the paragraph “…” is not in the form “The cover page is adapted from TITLE, a painting completed in YEAR by ARTIST. The cover and title pages feature the … typefaces created in … by ….”
```

## The cover

The build copies the upstream repository’s `src/epub/images/cover.svg` to the book’s `images/cover.svg`, byte for byte. That file is Standard Ebooks’ finished cover: the painting as an embedded JPEG and the lettering as paths, so it needs no other file. The build checks that every `href` and `xlink:href` in it is a `data:` URL or a place in the file, and stops with status 2 when one is not. The repository’s `images/cover.svg` refers to `cover.jpg` and to a font, so it is not used. The copy is committed, so the site can be built without the submodule, and `--check` compares it as it compares the text.

The cover’s lettering is in Latin letters. A cover lettered in Quikscript will replace it; until then each book’s `book.toml` says so.

## Gloss spans

Every word written in Quikscript is wrapped in a span whose `title` is the word in Latin letters, so that the web edition can show the English word when a word is tapped. The EPUB has the Quikscript without the spans ([the EPUB edition](#the-text-of-the-epub)).

```xml
<p><span title="The"></span> <span title="most"></span> <span title="merciful"></span> …
```

- The title is the word as the source writes it, with character references decoded (`caf&#233;` gives `café`), escaped for a double-quoted attribute (`AT&amp;T` gives `title="AT&amp;T"`).
- The namer dot is inside the span, before the word.
- Punctuation, whitespace, markup and text kept in Latin letters are not wrapped. A word inside an inline element, such as `<abbr>Mr.</abbr>`, is wrapped inside it.
- A word is a run of tokens written in Quikscript with nothing between them. So a word and its clitic, which spaCy splits, are one span: `<span title="granduncle’s">`. A clitic after the end tag of an inline element, as in `<i>Emma</i>’s`, gets a span of its own, because one span cannot hold both the word inside the element and the clitic outside it.
- A hyphenated compound is one span, with the hyphen inside it. The lexicon spells some compounds whole (`bas-relief`), and the tokenizer splits the rest at the hyphen (`nautical`, `-`, `looking`), but both are one word between spaces, so both get one span: `<span title="nautical-looking">`.
- A phrase the lexicon spells as one entry, such as *a little*, gets one span for each of its words, and the input between them, such as `&#160;` or a line break, is copied between the spans. The words come from `Piece.words`. A phrase the converter cannot write word by word gets one span, but the build fails on it anyway ([the checks](#the-checks)).
- A token whose spelling is empty, which is the apostrophe of a plural possessive, is part of the span before it, or gets no span when there is none.

## The checks

A book fails, and its text is not written, when any of these is true. Each failure is reported with enough to fix the data without reading the code:

- **A word is unresolved**: ambiguous, constructed or unmatched. The words are grouped by status and lookup key, so 15 occurrences of one name are one entry. Each entry gives the status, the word, the number of occurrences, the first five lines on which it occurs in the upstream file, the number of other lines, and an excerpt around the first occurrence. A fix-up resolves the word.

  ```text
  141 unresolved words (327 occurrences); resolve them with fix-ups:
    books/upstream/h-p-lovecraft_short-fiction/src/epub/text/the-call-of-cthulhu.xhtml
      unmatched “Angell” ×15, lines 24, 28, 30, 33, 35 and 8 more: “…my granduncle, George Gammell Angell, Professor Emeritus of Semiti…”
  ```

- **A word is doubtful**: the tag decided between its spellings, and the transformer model’s tag or the dependency parse would write it another way ([doubtful words](#doubtful-words)). A respelling in the story tier decides the word.
- **A convention check fails**: an initialism is not written by the convention, a word of another language is written from English data, an accented word is written or made a name by a row without the accent, a respelling of a shared tier has no phrase, a note cites the lexicon wrongly, or a pronunciation row spells the sounds of a lexicon word another way ([the convention checks](#the-convention-checks)). The data is fixed, or an exceptions.tsv row records the departure and its reason.
- **A book-tier fix-up rule decided nothing in any file of the book, or a story-tier rule decided nothing in its file.** It is reported with its file and line, as strict mode reports it ([Fix-ups: strict mode](fixups.md#strict-mode)). Rules are compared by file and line, because each file of the text loads its own copy of the tiers. A collection-tier rule is normally unused by any one book, so it is not reported for one book. An exceptions.tsv row is a rule here: it decided nothing when it waived no finding.
- **The converter moved markup or replaced input** (`Transliteration.rewritten()`): a tag inside a word, which is moved after the word, or the whitespace between the words of a phrase that is spelled as one word. Each place is reported with its upstream line.
- **A Latin letter is in the text of `<body>`** outside an element kept in Latin letters. Attribute values, such as the gloss titles, are not text. An unmatched word is reported as unresolved and is not reported again here. This check finds text that the converter copies unchanged, such as the content of a `<style>` element.

When every book is built, which is what running with no book names does, the build also reports each collection-tier rule that no book used, with its file and line, and fails on it. The check is skipped when a book could not be built, because that book’s rules are not known.

Each book that is built prints one line with the number of words written in Quikscript, which is the number of gloss spans in all its files, the front and back matter included, and the number of fix-up rules used in each tier, in this form. The rules of a tier are its rows, the rows a later tier replaces included, and the story tiers are counted together:

```text
<book>: <words> words in Quikscript; fix-up rules used: <used> of <rules> in the collection tier, <used> of <rules> in the book tier, <used> of <rules> in the story tiers
```

When every book is built, a last line gives the number of collection-tier rules that at least one book used.

## The convention checks

The conventions of [`books/README.md`](../books/README.md#conventions) are the owner’s rulings, and a fix-up row is written while one story is read. Two things go wrong without a check. A row that was right for its story is written where it reaches other text: a respelling with no phrase in a tier that every story shares, or an English row that matches a word of an Italian phrase. And a row departs from a convention on purpose, as f.s. is written ·Fee·Pea·See after the modern fps, with nothing to say that it was on purpose, so a later reader takes it for a mistake. Each check below has an id, fails the build with status 1 like any other check, and is reported under a heading that says what it fails on, one line for each finding, with the file and line of the upstream text or of the fix-up row:

```text
FAILED: h-beam-piper_short-fiction
  1 failure of the check “initialism”: an initialism that Standard Ebooks marks z3998:initialism is not written by the convention of books/README.md: from a fix-up row, with one Quikscript letter for each of its letters, the source's periods, and one namer dot, before its first letter. Fix each, or record a deliberate departure with an exceptions.tsv row and its reason:
    books/upstream/h-beam-piper_short-fiction/src/epub/text/omnilingual.xhtml:134: “f.s.” in “Somebody tried a rifle; the 4000-[f.s.] bullet had cracked the glasslike pane” is written ·Fee·Pea·See: it has 3 Quikscript letters where the source has 2 letters and “..”; it has no namer dot
```

A finding is removed by fixing the data, or by an [exceptions.tsv](fixups.md#exceptionstsv) row with the check’s id, the finding’s word and a reason. The build passes `qslex.books.checks.CHECKS` to `load_fixups()`, so a row that names another check stops the build with status 2. An exception that waives nothing fails the build as an unused rule ([the checks](#the-checks)).

Three checks are about a place in the text. They read the pieces of each converted file and the markup around each piece, which the build scans as its edits do (`qslex.books.checks.places()`). Their exceptions can have a phrase, and an exception is read from the tiers of the file the place is in: the collection tier, the book tier, and that file’s story tier.

| Id | Fails on | The word an exception names |
| -- | -------- | --------------------------- |
| `initialism` | The pieces of an element whose `epub:type` includes `z3998:initialism`, unless all of these hold: every piece with a letter is spelled by a fix-up rule; what was written has one Quikscript letter where the source has a letter, and the source’s own character everywhere else, so A.A.S. is three letters with a period after each and TV is two letters; and the first piece with a letter has the namer dot and no other has. This is the form the convention gives. The check cannot know which words an initialism stands for, so it requires a row, because the converter itself writes a letter as its name: spaCy splits U.N. into letters, and without a row it is written ·Ye·Ooze.·Et·No., with one namer dot and no proofreading mark ([Letters and initialisms](latin2qs.md#letters-and-initialisms)). The dot and the periods are then as the convention has them, and the letters are not, so the row is still needed. An element with a piece that is unresolved or kept in Latin letters is not checked: the build reports the first, and the second was not converted. | the element’s text, as a key: `f.s.` |
| `foreign` | A matched piece inside an element whose `xml:lang` is not English, which is written in Quikscript only when the book’s `convert-languages` lists the language, unless a rule of the file’s story tier that decides a spelling (a pronunciation, alias, spelling, clitic, respelling or reading) is among the piece’s rules. So it fails on a word written from the English lexicon, such as the Latin in or the French non, and on a word written from a row of the collection tier or the book tier, which was written for another text: the row for the ship Marie Celeste would write the Celeste of “Celeste Aïda”. The convention is that each word of a converted language has a row; this check requires the row to be in the story’s tier, or an exception that says why a shared row or the English spelling is right. | the word, as a key: `non` |
| `folded` | A matched piece whose key as written has an accent, which was looked up by its [folded](latin2qs.md#accent-folding) key, when a pronunciation, alias, spelling or clitic rule, or a names.tsv or titles.tsv rule that decided its namer dot, is among its rules. Such a rule’s key has no accent, so it was written for another word: the alias that writes the American vise as vice would write visé, a passport’s endorsement, the same way, and the `NP0` row for the ship Marie Celeste would spell Céleste and make it a name. A word folded to a lexicon word fails nothing, and is listed in the decisions file ([the kinds of row](#the-kinds-of-row)). A row keyed with the accent is found before folding. | the word, as a key: `visé` |

Three checks are about a fix-up rule. They read the rules in effect of the collection tier and the book tier once for the book, and the rules of each story tier with its story, so a rule of the collection tier is reported for every book that is built. Their exceptions have no phrase, and an exception waives the rules of its own tier only ([Fix-ups: exceptions.tsv](fixups.md#exceptionstsv)).

| Id | Fails on | The word an exception names |
| -- | -------- | --------------------------- |
| `wide-respelling` | A respelling or a reading of the collection tier or the book tier with an empty phrase. It decides every occurrence of its word in every story added later, and its word is one the lexicon spells more than one way or as another word. The exception’s reason says why one choice is right everywhere: again and against are one word said two ways; mate, in an author’s tier, is the English word in each of that author’s stories, which the [reach report](#the-reach-report) shows. | the rule’s word |
| `note-lexicon` | A rule whose note cites the lexicon for a word the lexicon lacks, or with an IPA that no lexicon entry of that word has. A note cites the lexicon in the forms `qslex.books.checks.cited()` lists: “the lexicon’s X”, “as the lexicon spells X”, “as it writes X”, “X as the lexicon has it”, each with an IPA string after the word or not, and “as X is”. X is the longest run of words there that is a lexicon entry, such as “de facto”, and otherwise one word. | the rule’s word |
| `homophone` | A pronunciation rule whose IPA, without its stress marks, is the IPA of a lexicon word, when no lexicon word with that IPA has the rule’s spelling in the `qs` column. The same sounds are then written two ways. The build spells some endings by the word’s Latin spelling, which the row’s word does not share: angell with the IPA of angel is written ·Eight·No·Jay·Utter·Low, and the lexicon’s angel ·Eight·No·Jay·Low, because the rule that drops the vowel of a final -el reads the spelling. An alias to the lexicon word writes it as the lexicon does. | the rule’s word |

The checks were measured on the two built stories and on the 66 stories of the two upstream collections that are not built, converted with the collection tier and the book tiers. `initialism` found f.s. in the built stories, which is the owner’s deliberate modernization, and 152 elements in the unbuilt ones, every one an initialism that the converter wrote as letter names with no mark. All 152 have one namer dot, before the first letter, and the source’s periods; none is written by the convention, because none has a row. `foreign` found the 21 words of the x-chthonic chant, which six collection-tier rows spell and six exceptions record, two words of the unbuilt stories in the languages the books convert now (the Spanish de of “Instituto Argentino de Ciencia Fisica” and an Eh of the x-chthonic cries in “The Dunwich Horror”), and with every tagged language converted, 33 words in 14 of the unbuilt stories, all written from the English lexicon. `folded` found nothing in a fix-up row and 44 words folded to lexicon words, among them chargé written as charge. `note-lexicon` found three notes in 513 rows, and `homophone` one of the ten pronunciation rows that have a lexicon homophone.

One comparison is not a check, because most of what it finds is right: a pronunciation row that spells a part of its word another way than the lexicon spells that part. It found 50 places in the 249 pronunciation rows of the two books, and two of them were wrong and are corrected (gamogenetic against genetic, and angell against angel, which `homophone` also finds). The rest differ for a reason: another stress, one of Read’s terminal rules (caption ends ·She·No and captioned has ·She·Utter·No·Day, as the lexicon’s mentioned has), or a name that only begins with the letters of a word (castro and cast). The [reach report](#the-reach-report) prints it as advice.

`qslex.books.checks.text_findings()` returns the findings of the first three checks for one converted file, `rule_findings()` those of the other three for a list of rules, and `waived()` takes out the findings an exception waives and returns the exceptions that waived one. `BookBuild.findings` has the findings that are left.

## The decisions files

The converter decides many words without a proofreading mark: the tag chooses one spelling of read, an entity gives a word its namer dot, and a fix-up row written for one story spells a word in another. A census of the first two stories found 27 wrong words among such decisions. The build therefore writes a decisions file for each file of a book’s text, `decisions/<name>.tsv` for `text/<name>.xhtml`, the front and back matter and the endnotes included. A file with no decision has only the header. The files are committed and compared by `--check` as the text is ([Freshness](#freshness)), so a proofreader reads each decision of a new story once, and a later change to a fix-up tier, the lexicon, the converter or the converter’s spaCy model shows as changed rows in the files of the stories it reaches.

A decisions file rests only on what the text itself rests on: the upstream file, the fix-ups, the lexicon, and the tags and named entities of en_core_web_sm, the one model the converter reads. Nothing in it comes from the second readings of the check of [doubtful words](#doubtful-words), which are two more statistical models, so the file is the same bytes with and without that check, and on any machine on which the text is.

Each file is UTF-8 with line feeds, and has a header row and one row for each decision, in the order of the text. Its fields are separated by tabs and are not quoted, and each run of whitespace inside a field is written as one space, so no field has a tab or a line break. A piece with several decisions has a row for each.

| Column         | Content                                                                                             |
| -------------- | --------------------------------------------------------------------------------------------------- |
| `line`         | the line of the upstream file, or of the template, that the word is on                               |
| `word`         | the word as the input writes it                                                                      |
| `excerpt`      | the word in square brackets, with up to six words of its run on each side, as the input writes them  |
| `kind`         | what decided, from the table below                                                                   |
| `chosen`       | what was written                                                                                     |
| `alternatives` | what else could have been written, joined with ` \| `                                                |
| `evidence`     | what the decision rests on, joined with `; `: the Penn tag, the named entity with its label and text, and the file and line of each rule |
| `flags`        | `wide`, or nothing                                                                                   |

A spelling is written as its IPA, its letter names and, in parentheses, the C5 tags of the rows that spell the word that way, as in `ðæt ·They·Tea (AJ0, AV0, CJT)`. The letter names are there because the Private Use Area letters do not display in a diff, and because the two spellings of that have one IPA. The IPA and the C5 tag are what a [respelling](fixups.md#respellingstsv) row names. A spelling that no row has, such as one from spellings.tsv, is its letter names alone. A namer dot is written `dot` or `no dot`.

### The kinds of row

A row is written only for a piece written in Quikscript. An ambiguous, constructed or unmatched word has a proofreading mark and fails the build, so it has no row for its spelling.

| Kind | Decision |
| ---- | -------- |
| `tag` | The Penn tag chose between a word’s spellings: the piece is matched, no respelling or reading decides it, the rows it is spelled from ([`Transliterator.rows()`](latin2qs.md#what-a-decision-rests-on), by the piece’s key) have two or more distinct spellings under the edition’s options, the tag selects a tagged row and not the fallback row, that row has one spelling, and it is the spelling written. The evidence is the tag, and the tag whose row it was read as when it has none of its own (`tag WDT (read as IN)`). that is listed although the §III layer writes it, because that layer chooses by the same tags and writes the same spellings. |
| `respelling`, `reading` | A respelling or a reading decided the piece, in any tier. The evidence names each rule’s file and line. |
| `pronunciation`, `alias`, `spelling`, `clitic`, `name`, `title`, `dot` | A rule of the collection tier or the book tier with no phrase decided the piece: a row of a word-keyed file, or a dots row with an empty phrase. The kind is the rule’s kind, and the piece has one row for each kind, which names every such rule of it. `name`, `title` and `dot` rows give the namer dot as what was chosen. A story-tier rule and a rule with a phrase have no row, because they were written for the place they apply to. An initials row has none, because it applies only before its name. |
| `dot-entity` | The word has the namer dot, no dots row applies to it, and it has no dot when its run is written again from a copy of its Doc without named entities. So no name row, title, initial, initialism or letter rule gives the dot: it rests on spaCy’s entity recognizer. |
| `dot-title` | The word has the namer dot, no dots row applies to it, it is not a `dot-entity`, it is a title of more than one letter or the first word of a compound title (in `TITLES` or titles.tsv, [`Transliterator.title()`](latin2qs.md#what-a-decision-rests-on)), and the word after the title is tagged NNP or NNPS, is not a fix-up name, and is in no entity of a kind that takes the dot. So the dot rests on that word’s tag. The evidence names the word, and for a compound title the whole title. |
| `no-dot-norp` | A capitalized word of more than one letter with no dot, which no dots row applies to and which is not a fix-up name or the -s form of one, in an entity that spaCy labels NORP or LANGUAGE and in none of a kind that takes the dot. Nationality words take no dot, so this is the convention applied, and it rests on the label. |
| `no-dot-nnp` | The same, in no NORP or LANGUAGE entity, tagged NNP or NNPS. It is listed wherever it stands, the start of a sentence included, because the tag says it is a name and nothing dots it: “Chamberlain shrugged.” was the census’s one wrong dot. |
| `no-dot-mid` | The same with any other tag, where the word is not the first of its sentence and is not the pronoun I with a clitic. The first word of a sentence with such a tag has no row, because its capital says nothing. |
| `no-dot-inside` | A capitalized word of more than one letter with no dot, which no dots row applies to and which is not a fix-up name or the -s form of one, inside an entity of a kind that takes the dot, where it is not the entity’s first capitalized word and a token before it in the entity is not capitalized and is not a hyphen. The entity may be two names, as “Intelligence School and Criminal Investigation School” is. |
| `before-to` | have, has, used, unused or supposed directly before “to”, with no respelling or reading: whether the form before “to” was written (“has to go”, “used to be”) or the word’s usual spelling (“can be used to describe”). The evidence is the reason [`Transliterator.before_to()`](latin2qs.md#the-words-before-to) gives, which names the words and tags it read. A word written neither way has no row, as have has none at Senior, where the §III layer writes it. A word that the words around it do not settle is ambiguous, so it fails the build as an unresolved word, and has a `respelling` row once a row decides it. |
| `letter` | a, I or O written as the letter’s name, because its tag is not the tag of the word (`LETTER_WORDS`). |
| `apostrophe` | A ’ written as nothing, because spaCy tagged it as a possessive and no ‘ is open in its run. |
| `full-form` | A word that contractions.tsv contracts, written in full because spaCy tagged it NNP or NNPS or put it in an entity of a kind that takes the dot. |
| `folded` | A matched word whose key as written has an accent and was looked up by its [folded](latin2qs.md#accent-folding) key, because neither the lexicon nor a word fix-up spells it as written and no respelling or reading decides it. The evidence gives the two keys, as in `“chargé” looked up as “charge”`, and then `the lexicon`, or the file and line of each pronunciation, alias, spelling or clitic rule it was spelled from. The lexicon’s charge is the English word, so this row is where a proofreader sees that chargé was written as it. A match to a fix-up rule also fails the check [`folded`](#the-convention-checks). |

A word is *first in its sentence* when it is the first word of its run, or follows a period, an exclamation mark, a question mark, an ellipsis or an opening quotation mark, with only quotation marks, brackets, dashes and spaces between; or when it directly follows a closing quotation mark that follows one of those marks or a dash. A *fix-up name* is a word with a names.tsv row or an `NP0` pronunciation row in the file’s tiers. A dots row that *applies* to a word is a `yes` or `no` row: a `rules` row gives the word back to the namer-dot rules, so the word has the row of a dot kind that those rules’ decision has, and a `dot` row too when the `rules` row is of the collection tier or the book tier and has no phrase. The evidence of a dot row also says `first in its sentence`, and for a `dot-entity` `also a common word` when the lexicon has the word with a part of speech other than proper noun.

These are left out:

- **The article a**, and any other word of one letter whose only other spelling is the letter’s name. The census read all 641 occurrences of the article in the two stories and found none wrong. An a written as the letter has a `letter` row.
- **A decision that is the same for every occurrence of its word**, whatever the tag or the entity: a §III contraction of a word that also has lexicon rows of its own (do), a merged lexicon phrase, an ordinal, an abbreviation the lexicon spells, an initialism, and the -s form of a fix-up word. A row for each occurrence would say what the first one says.

### The flag

A row has one flag, `wide`, or none. `wide` means that the rule is of the collection tier or the book tier and has no phrase. Every row of a kind in the third row of the table above has it, and so has a `respelling` or `reading` row whose rule is such a rule. It shows where a rule that was written for one story decided a word of another, and it fails nothing here: the check [`wide-respelling`](#the-convention-checks) fails on such a respelling or reading until an exception records why it is safe.

A `respelling` row whose word the tag alone would have decided also says in its evidence what the tag alone writes, as in `tag IN alone writes ·They·Tea`.

`qslex.books.decisions.decide()` returns the rows of one converted file, with the disagreements of the second readings beside them and not in them, and `BookBuild.decisions` has each file’s text.

## Doubtful words

The census read every word of the first two stories that a tag had decided. 17 were wrong, 15 of them the word that, whose two spellings have one IPA: the demonstrative is written in full, ·They·At·Tea, and the conjunction and the relative with the §III contraction, ·They·Tea. Two signals were then measured on two more stories that nobody had proofread: disagreement between the converter’s model, en_core_web_sm, and the transformer model, en_core_web_trf, flagged 39 words, of which 32 were wrong, and they were 32 of the 35 wrong words found; disagreement between the small model’s tag and its own dependency parse found 21 of the 35, among them 2 that the transformer model missed. The build uses both. The converter itself still tags with en_core_web_sm alone, so the second readings change no text.

A word is *doubtful* when its row in the decisions file has the kind `tag` and one of these two signals disagrees with it. The signals are computed when the book is built and are reported by the build. They are not written to the decisions file, because the two models that give them can compute another answer on another machine ([Freshness](#freshness)).

- **`trf`.** en_core_web_trf’s tag for the same token is not the converter’s tag, and the row it selects for the word (`Transliterator.row_for()`) does not have the one spelling that was written. That row can have another spelling, or be the fallback row, which has all of the word’s spellings: the transformer model tags the that of “It was then that he began” WRB, which no row has.
- **`parse`.** The dependency parse of en_core_web_sm implies a spelling for the token, and it is not the spelling written. The parse is made by a second pipeline of the same model with its parser, which the converter’s pipeline leaves out.

Both readings are of the run’s analysis copy, tokenized with the converter’s rules (`qslex.latin2qs.pipeline()`), and a token is found in them by its character offset and length. A merged lexicon phrase is one token for the converter and several in the readings, so it has no second reading.

### What the parse implies

`qslex.books.second.implied()` reads the token’s dependency label, its head and its children:

- **that** (`that_form()`):

  | Label | Form |
  | ----- | ---- |
  | `det` | the demonstrative, the spelling of the word’s `DT` row |
  | `mark` | the contraction, the spelling of its `IN` row |
  | `advmod`, `amod` | the contraction, because contractions.tsv gives the adverb and the adjective rows the contraction |
  | `nsubj`, `nsubjpass`, `dobj`, `pobj`, `attr`, `dative`, `oprd`, `appos`, `conj`, `ROOT`, `npadvmod`, `intj` | the contraction when the token is the first word of a relative clause: its head, or its head’s head when its head is a preposition, has the label `relcl` or `acl`, and that clause’s left edge is the token. Otherwise the demonstrative, which includes the subject or object of a `ccomp` or `advcl` (“thinking that would be enough”) |
  | any other | nothing |

- **A word whose `VB` row and `VBD` row have one spelling each, and different ones**, such as read (`tense()`): the past form after an auxiliary that is a form of have or be, and the base form after any other auxiliary (a modal, to, do). With no auxiliary: the past form when its subject is a singular noun or he, she or it, because the present would end in -s; otherwise, for a conjunct, the tense of the verb it is joined to, and for any other verb the tense of the nearest verb above it (`VBD` is past, `VBZ` and `VBP` are base), or for the root of a sentence the tense its clauses agree on. This is read only when the labels are evidence of a verb, or of no class and the token’s tag is a verb’s.
- **Any other word** (`word_class()`): the spelling that all of its verb rows have (`VB`, `VBP`, `VBD`, `VBN`, `VBZ`, `VBG`, `MD`), all of its noun rows (`NN`, `NNS`), or all of its adjective rows (`JJ`, `JJR`, `JJS`), when the labels are evidence of exactly one of the three classes and those rows have exactly one spelling. Evidence of a verb is the token’s label in `aux`, `auxpass`, `relcl`, `advcl`, `ccomp`, `xcomp`, `pcomp`, `acl`, `csubj`, `csubjpass`, or a child with the label `nsubj`, `nsubjpass`, `dobj`, `aux`, `auxpass`, `neg`, `prt`, `expl`, `csubj`, `agent` or `dative`. Evidence of a noun is its label in `nsubj`, `nsubjpass`, `dobj`, `pobj`, `dative`, `attr`, `appos`, `compound`, `poss`, `npadvmod`, or a child with the label `det`, `poss`, `amod`, `nummod`, `case` or `compound`. Evidence of an adjective is its label `amod` or `acomp`.
- **A word with a pronoun row** (`PRP` or `WP`): evidence of a noun implies nothing, because a pronoun has the labels of a noun. Without this, the parse would imply the initialism US for every us that is an object, as it did for 14 of the 16 words it flagged in the first two stories besides that.

The mapping was written before the signals were measured, and only the rule for pronouns was added afterward. It has one known false alarm: the that of “that is,” meaning “in other words” is labeled `advmod`, which the mapping reads as the contraction, where the demonstrative is right.

### Deciding a doubtful word

A [respelling](fixups.md#respellingstsv) or a reading that decides the occurrence clears it, because its row then has another kind, and the row names the rule. The respelling counts as used when it chooses the spelling the tag chose, so a word that was right gets a row that confirms it, and a word that was wrong gets a row that corrects it. The row has a phrase and goes in the story tier of its file, so it decides that occurrence and no other, and its note says what the word is there, which a reviewer can check against the phrase. For that, the row’s `pos` names the form: `DT0` for the demonstrative, and `CJT` for the conjunction and the relative.

The build reports the doubtful words of each file after its unresolved words. Occurrences of one word that were written the same way and have the same evidence are one entry, which gives what was written, the tag that chose it, and what each signal says, and under it the upstream line and the excerpt of each occurrence:

```text
FAILED: h-beam-piper_short-fiction
  2 doubtful words (3 occurrences); decide each occurrence with a respelling that has a phrase, in the story tier:
    books/upstream/h-beam-piper_short-fiction/src/epub/text/omnilingual.xhtml
      “that” ×2, written ðæt ·They·Tea (AJ0, AV0, CJT): tag IN; trf tag DT writes ·They·At·Tea
        line 39: ““Yes. We always find [that]—except, of course, at places like”
        line 40: “the thought into words. “We’ll find [that], sometime, Selim,” she said, then”
      “grave”, written ɡreɪv ·Gay·Roe·Eight·Vie (AJ0, NN1, VVB, VVI): tag JJ; trf tag NN selects no one spelling
        line 238: “field archaeologist—a highly skilled and specialized [grave]-robber and junk-picker—and there’s more pick-and-shovel”
    The second readings come from statistical models (en_core_web_trf on PyTorch, and the parser of en_core_web_sm), whose output can differ between machines, such as a Mac and the Linux runner of CI, so they are reported here and are in no committed file. A word that is doubtful on one machine and not on another still needs its respelling.
```

A book with a doubtful word fails as for any other check: the exit status is 1, nothing is written, and `--draft` writes the text and the decisions files anyway. The text of a doubtful word has no mark, so the draft’s text is what the finished build writes unless a row changes the word.

### The other disagreements

The second readings also disagree with decisions that are not doubtful words. These fail nothing, and are not in the decisions files:

- **A word that a respelling decided**, where the transformer model’s tag or the parse would write another spelling than the converter’s tag alone. The rule has decided the word, so this only records that the two readings disagreed about it.
- **A letter** (a `letter` row) whose tag from the transformer model is the tag of the word. No respelling could clear it without taking the letter’s namer dot.
- **A namer dot** (a row of one of the six dot kinds) that is different when the run is written again with the transformer model’s named entities in place of the converter’s. The line gives that model’s entity for the word, or says it has none. In the first two stories most of these are the transformer model’s mistakes, because the stories’ dots rows already correct the converter’s.

The build prints one line for each book that has any, with the three counts, and `--second-readings` prints every one under its file, with its upstream line, the word, its excerpt, the kind of its row, what was written and the evidence:

```text
h-beam-piper_short-fiction: second readings that fail nothing: 14 namer dots that en_core_web_trf’s entities would change, 21 words that a respelling decided, 0 letters that could be words; --second-readings lists them
```

```text
  35 places where a second reading disagrees with a decision and nothing fails:
    books/upstream/h-beam-piper_short-fiction/src/epub/text/omnilingual.xhtml
      line 313: “Review” in “that. “Something like ‘Journal,’ or ‘[Review],’ or maybe ‘Quarterly.’ ””: no-dot-nnp, no dot; tag NNP; first in its sentence; trf entity WORK_OF_ART “Review”
```

`BookBuild.disagreements` has them, and `BookBuild.doubtful` the doubtful words.

The check does not find a reading that both models and the parse share. In the four stories measured, the two signals together missed 1 of the 17 and 1 of the 35 wrong words that a tag had decided, and it sees nothing that no tag decides. The [words before “to”](latin2qs.md#the-words-before-to) are decided by the converter’s own rules, which write both spellings where they cannot tell a has that means possesses from the has of has to.

### The second readings

`qslex.books.second.SecondOpinion` loads the two pipelines once for all the books, and `build_book()` takes it as `second`. Without it, which is what `--no-doubt-check` does, no word is doubtful and no disagreement is reported, and the text and the decisions files are the same. Tests that are not about the check build without it.

en_core_web_trf 3.8.0 and the packages it needs (spacy-curated-transformers, curated-transformers, curated-tokenizers and PyTorch) are in the dev dependency group of `pyproject.toml`, and in no extra of the package: `qslex.latin2qs` imports none of them, and converts without them. On Linux, `pyproject.toml` takes PyTorch from PyTorch’s CPU-only index, because the wheel on PyPI depends on several gigabytes of CUDA packages. When the model cannot be loaded, the build stops with status 2 before it builds a book:

```text
the books cannot be built: the check of doubtful words needs the spaCy model en_core_web_trf and PyTorch, which could not be loaded (…). They are in the dev dependency group. Install them with:
    uv sync
--no-doubt-check runs without the check.
```

The transformer model reads the runs of a file in order of their length, because it pads every text of a batch to the longest. The order is the same on every run, so the batches are too. With the check, `make books` takes about 20 seconds for the first two books, of 29,000 words, on a laptop, and about 7 seconds with `--no-doubt-check`.

## Freshness

The text, the decisions files, the cover and the revision record are committed, and `make check` runs `python -m qslex.books --check`, which fails when a committed file differs from a fresh build, as `make check` does for the [other generated files](../HACKING.md#checks). The output is the same bytes from the same commit on one machine: it depends only on the upstream files, the manifests, the templates, the fix-ups, the lexicon and the converter’s spaCy model, en_core_web_sm, and the files are written as UTF-8 bytes, the text with the upstream file’s line endings. `tests/test_books.py` builds a book twice in one process, and once each under two `PYTHONHASHSEED` values with the second readings, and compares the bytes of the text and of the decisions file.

The text has also been the same bytes on a Mac and on the Linux runner of CI, although the converter’s tags and entities come from a statistical model. A decisions file reads the same tags and entities and nothing else from a model, so it differs between two machines only where the text could: a row is the tag, the entity or the rule behind a word that was written, and what would be written from the same Doc with its entities taken out. The second readings are different. They come from en_core_web_trf, which runs on PyTorch, whose arithmetic differs between processors and builds, and from the dependency parser of en_core_web_sm, a component the converter does not load and whose output has not been compared between machines. So nothing they say is in a committed file: the doubtful words fail the build and are printed, the other disagreements are printed, and `tests/test_books_decisions.py` tests that a build with second readings that disagree about a tag, a letter and every entity writes the same decisions files as a build without them. A doubtful word that only one machine reports is decided with a respelling like any other, and the respelling changes the same row on every machine.

When a decisions file is stale, `--check` prints its first rows that differ, the committed ones with `-` and the fresh ones with `+`, so the log shows which decision changed.

CI checks out the submodules before it runs `make check`, and installs the dev group with `uv sync --locked`, which on Linux takes PyTorch’s CPU-only build. Its `setup-uv` step saves uv’s cache with the pre-built wheels in it, because `prune-cache` is false by default in the pinned version of that action, so a run with an unchanged `uv.lock` does not download the model and PyTorch again.

## The reach report

A rule of the collection tier or of a book’s tier is written while one story is read, and it then decides words in every story the book gains. `python -m qslex.books reach` shows what those rules decide in the stories that are not built yet, so that a rule can be read against the author’s other stories before it is committed, and an exception to [`wide-respelling`](#the-convention-checks) can cite what was found. It is run on demand. It writes nothing, and `make check` does not run it.

```sh
uv run python -m qslex.books reach                              # every book
uv run python -m qslex.books reach h-p-lovecraft_short-fiction --rule mate --excerpts 20
uv run python -m qslex.books reach --no-doubt-check --story dagon --story the-temple
```

For each book it converts every *unbuilt story*: each `.xhtml` file in a directory of the upstream repository that holds one of the book’s sources, but for the sources, the four files of the front and back matter, which the build writes from its own templates, and the endnotes file. A story is converted as the build would convert it with no story tier: the structural edits of a source without `extract`, the book’s `convert-languages`, the Senior grade, and the collection tier and the book tier.

- `BOOK …` names books as the build command does. With none, every book is read.
- `--rule RULE` limits the rules to one: a rule’s word (`mate`), or the end of its file and line (`respellings.tsv:2`). It can be repeated.
- `--story STORY` limits the stories to one, by its file name without `.xhtml`. It can be repeated.
- `--excerpts N` sets the number of excerpts shown for each rule, 3 by default.
- `--no-doubt-check` converts without the second readings, so no doubtful word is counted.
- `--jobs N` sets the number of worker processes. The stories are converted in parallel, each worker with its own models: by default as many workers as processors, at most 8, and at most 6 with the second readings, which take about a gigabyte of memory for each worker.
- `--books-dir DIR` and `--lexicon DIR` are the build command’s.

The report of a book has a heading line, then one entry for each rule of the two tiers that decided a word in an unbuilt story, in the order of the tiers and their files, then one line for each story:

```text
h-p-lovecraft_short-fiction: 40 unbuilt stories, converted with the collection tier and the book tier; 62 of 232 rules decide a word in one
  books/h-p-lovecraft_short-fiction/fixups/respellings.tsv:2: respelling “mate”: 3 words in 2 stories: the-shadow-over-innsmouth ×2, the-terrible-old-man ×1
    the-shadow-over-innsmouth:90: ““Matt Eliot, his fust [mate], talked a lot, too, only” written no dot ·May·Eight·Tea
    the-terrible-old-man:12: “Long Tom, Spanish Joe, Peters and [Mate] Ellis, and that whenever he speaks” written dot ·May·Eight·Tea
    the-shadow-over-innsmouth:166: “connecting door, as well as its [mate] on the opposite side—pushing a bedstead” written no dot ·May·Eight·Tea
  story: words, unresolved words (occurrences), doubtful words, initialism, foreign, folded
    dagon: 2231, 17 (19), 3, 0, 0, 0
    total: 204238, 2374 (4802), 282, 5, 1, 0
```

- **A rule’s entry** gives the rule as the build’s reports name it, the number of words it decided and of stories it decided them in, and each story with its count, the largest first. A rule decides a word when it is among the piece’s rules (`Piece.fixups`), so a name, title or dots row is counted where it changed or set a dot, as [Fix-ups: what counts as used](fixups.md#what-counts-as-used) says. The excerpts under it are taken one from each story before a second from any. Each has the story, the line of the upstream file, the word in square brackets in its excerpt, as a decisions file writes it, and what was written: `dot` or `no dot`, and the letter names.
- **A story’s line** gives the number of its words, the number of unresolved words, counted by status and lookup key as the build counts them, with their occurrences in parentheses, the occurrences of doubtful words, and the findings of each convention check about a place in the text that no exception of the two tiers waives. These are the work the story will take: each unresolved word needs a row, each doubtful word a respelling, and each finding a row or an exception.

After the books, the report prints its advice about pronunciation rows, for the collection tier and every tier of the books it read, each row once: the rows that spell a part of their word another way than the lexicon spells that part (`qslex.books.checks.root_spellings()`). A row’s word is compared at its start, and in the same way at its end, with the lexicon words in its note that share their first four letters or more with it, or when the note names none, with the longest lexicon word of four letters or more that it begins with. With n the number of letters of the lexicon word after the letters the two share, the row is listed when its spelling and each spelling of the lexicon word share fewer Quikscript letters at their start than that spelling has, less n. This is advice and not a check ([the convention checks](#the-convention-checks) give the numbers): most rows it lists are right, and it is the way gamogenetic, said with another vowel than the lexicon’s genetic, was found.

The exit status is 0 when the report is printed, and 2 when it cannot be made: a manifest is not valid, an upstream repository is not checked out, a fix-up file has an error, or the second readings cannot be loaded. On a laptop with 18 processors, the 66 unbuilt stories of the first two books, of 580,000 words, take about 12 seconds with `--no-doubt-check` and a little over 2 minutes with the second readings.

## The web edition

`python -m qslex.books site --out DIR` writes the books as web pages, which GitHub Pages serves at `/books/`:

```text
DIR/books/
  index.html                          the index of the books
  <author>/<title>/index.html         a book’s contents page, with its cover and its front and back matter
  <author>/<title>/<file>/index.html  one page for each story, named after its file without .xhtml
  <author>/<title>/cover.svg          the book’s cover
  <author>/<title>/images/<picture>   the picture of each of the book’s illustrations
  <author>/<title>/local.css          the book’s local.css, when it has one
  <author>/<title>/<author>_<title>.epub  the book’s EPUB (the EPUB edition, below)
  assets/core.css                     the stylesheets and script that every page uses
  assets/web.css
  assets/gloss.js
  assets/fonts/                       Abbots Morton Spaceport Sans Senior Regular and Bold, Mono Regular, and their license
```

- `<author>` and `<title>` are the manifest’s `author` and `title` written as Standard Ebooks writes them in its URLs: lowercase ASCII letters and digits, a hyphen for each run of other characters, accents removed and apostrophes dropped. “H. G. Wells” gives `h-g-wells`. `https://library.quikscript.net/books/<author>/<title>/` is the book’s URL, which is also its EPUB’s identifier.
- `--books-dir DIR` reads the books and `templates/` from `DIR` instead of `books/`.
- `DIR/books` must not exist yet. Writing into an earlier build could leave the files of a removed book in it.

Each story gets a page of its own, because a book can have many: a story of a collection is one file, and one long story’s glossed text is several hundred kilobytes. The front and back matter get no pages of their own: they are on the contents page.

The exit status is 0 when the site is written, and 2 when it cannot be built: `DIR/books` exists, there are no books, a manifest is not valid, a story the manifest names, a file of the front or back matter, the cover, or a picture of an illustration is missing, a story’s file has a name that cannot be a URL segment, a template is missing, two books would have the same URL, an author’s URL segment is `assets`, a vendored font does not match its SHA-256, a text file has markup a page cannot hold (described below), or a book’s EPUB cannot be made or does not match the book’s `revision.toml` ([the revision record](#the-revision-record)). The message names the file at fault, and nothing is written.

The command reads committed files only: each book’s `book.toml`, the files in its `text/` that the manifest names, its front and back matter, its endnotes when `text/` has `endnotes.xhtml`, its `images/cover.svg` and the pictures in `images/` that its illustrations name, its `local.css`, its `revision.toml`, the files in `books/templates/`, and the vendored fonts, whose SHA-256s it checks against the digests in `src/qslex/desk.py`. It imports nothing that imports `qslex.latin2qs` or spaCy, and no third-party package: `qslex/books/__main__.py` runs `qslex.books.site` for `site`, and `qslex.books.epub` for `epub`, before it imports the build command’s modules. So both run without the submodules and on a Python with no packages installed, as the Pages workflow runs them. `tests/test_books_site.py` and `tests/test_books_epub.py` run them with `python -S`, which leaves site-packages off the module path, with spaCy and the build command’s modules made to fail on import, and run them on a copy of `books/` without `upstream/`.

### Titles

The pages take every title from the text, so nothing is written twice:

- A file’s **title heading** is the first element whose `epub:type` includes `title`. That is the `<h2>` of a story that keeps Standard Ebooks’ `<article>`, the `<h1>` of a story the build extracted from a collection, which it puts directly in `<body>`, and the `<h1>` of the titlepage. A file with no such element uses its first heading, and a file with no heading has no title heading. Its content, with the gloss spans, is the file’s Quikscript title.
- A file’s **Latin title** is the text of its `<title>`.
- The **book’s Quikscript title** is the title heading of its titlepage. A titlepage without one gives the book its title in Latin letters.
- The **author’s name in Quikscript** is the content of the titlepage’s first element whose `epub:type` includes `z3998:author`, as Standard Ebooks marks the author on a titlepage. A titlepage without one gives the author in Latin letters only.

### The pages

Every page is an HTML document whose language is `en-Qaas`. Its `<title>`, its `author` and `description` metadata, and its Open Graph title and description are in Latin letters, and the elements that hold Latin text have the `lang` that the book build gave the text’s `<title>`, which is `en-US` for Standard Ebooks’ American books.

A **text page** holds one story:

- A line at the top gives the file’s Latin title, the book’s title and the author in 11px type, so that a reader who cannot read Quikscript yet can tell what they are reading. The book’s title links to the contents page. When the file’s title is the book’s, as when the book is one story, the title is given once.
- The content of the file’s `<body>` is put in `<main>`, which gets `<body>`’s attributes. In the content:
  - `xml:lang` becomes `lang`, and `epub:type` becomes `data-epub-type`, as in Standard Ebooks’ single-page output. Any other attribute with a namespace prefix fails the command.
  - An element that HTML does not treat as void, written as a self-closing tag such as `<span/>`, gets an end tag, because HTML reads `<span/>` as a start tag. `<br/>` and `<hr/>` stay as written.
  - A link, an `href` or `src`, to another file of the book’s text is written as a link to the place where that file is: `the-dog.xhtml#x` as `../the-dog/#x` from a story’s page, and `uncopyright.xhtml` as `#uncopyright` on the contents page, where each file of the matter and the endnotes is a section whose `id` is its name. A link with a fragment goes to that fragment on the file’s page, so a note reference, `endnotes.xhtml#note-1`, is written as `../#note-1`, and a note’s backlink, `the-dog.xhtml#noteref-1`, as `the-dog/#noteref-1`. A picture’s `src`, `../images/<picture>`, is the picture’s place on the site, one directory above the story’s page, and gets the picture’s cache-busting query. A link to anything else but a place on the page or an `https:` URL fails the command, because a link to a file the book does not have would point at nothing.
  - Everything else is copied as written, the gloss spans included, and each line is indented one more tab.
- Links at the bottom go to the previous story’s page, the contents page and the next story’s page, in manifest order, with the previous and next stories’ Latin titles.
- On a device without hover, where `title` tooltips never appear, tapping a word shows its gloss in a popover (`gloss.js`). The listener is on `<main>`, because iOS Safari sends no click event for a tap on plain text to a listener on the document.

A book’s **contents page** has, in `<main>`, in this order:

1. The cover, as an `<img>` with alt text in Latin letters (“The cover of *title*, by *author*”), and with the width and height of the SVG’s `viewBox`, so the browser keeps its place before it loads.
2. A `<header>` with the book’s Quikscript title, the author’s name in Quikscript, the Latin title and author in 11px type, and a link to the book’s EPUB, “EPUB edition”, in 11px type, as the page’s other links in Latin letters are.
3. The imprint: the content of `imprint.xhtml`’s `<body>`, written as a story’s content is.
4. A list of the stories in manifest order: each one’s Quikscript title, linked to its page, with its Latin title in 11px type. A story without a title heading is listed by its Latin title.
5. The endnotes, when the book has them, then the colophon and the Uncopyright, as the imprint is. The endnotes come before the colophon, as in a Standard Ebooks book, and their heading is shown.

The titlepage is not shown; its title and author are the header’s. A footer links to the index. The imprint and the colophon link to the Standard Ebooks edition, so the footer does not.

The **index** lists each book in name order: its Quikscript title, linked to its contents page, with its Latin title and author in 11px type.

Each stylesheet, script, font and picture URL ends in `?v=` and the first eight hex digits of the file’s SHA-256, so a browser fetches the file again when it changes. Safari otherwise keeps a cached font after the file changes. Every link and asset URL is relative, so the pages work under both addresses the site is served at, `https://library.quikscript.net/` and `https://adiabatic.github.io/quikscript-lexicon/`. A link to a page ends in `/`, as GitHub Pages serves it, so it opens a directory listing when the files are opened from a `file:` URL; `make serve-locally` serves them as GitHub Pages does. The output is the same bytes from the same commit.

### The stylesheets

Each page loads three stylesheets, in this order:

- `templates/core.css`: Standard Ebooks’ `core.css`, adapted. It is shared by every book.
- `templates/web.css`: the web layer, shared by every book: the fonts and their sizes, the reading column, illustrations and note references, dark mode, the Latin text at the top and bottom of a page, the contents pages with their cover and front and back matter, the index, and the popover. Its rules for the front and back matter are adapted from Standard Ebooks’ `se.css`, as its comment lists: as in a Standard Ebooks book, the imprint and colophon are centered, their headings are hidden, and the colophon’s paragraphs are divided by short rules.
- `<author_title>/local.css`: the upstream repository’s `local.css`, adapted the same way. It is kept by hand. A book that needs no rules of its own has no `local.css`.

Standard Ebooks releases its stylesheets under CC0, and each adapted file says so in its opening comment, with the list of changes. The changes follow the font’s rules ([`data/abbots-morton-spaceport/README.md`](../data/abbots-morton-spaceport/README.md)):

- Every font size is a multiple of 11px, and each size has a line height to match: the text is 22px on 33px. Standard Ebooks’ sizes are in em, so 2em becomes 44px, 1.5em 33px, 1.17em, 1em, .83em and .67em 22px, and `smaller` 11px. The browser’s own heading sizes are replaced the same way. Bold, which the browser uses for headings and `<b>`, is only drawn at 22px or larger.
- Font smoothing is off, and Quikscript is hyphenated only at hyphens (`:lang(en-Qaas) { hyphens: manual }`), because browsers would hyphenate it with English rules.
- `font-variant: small-caps` and `all-small-caps` are removed. Quikscript has no capital letters, and a browser draws small capitals that a font lacks by scaling its glyphs, which blurs pixel glyphs; `font-synthesis-small-caps: none` stops a later rule from turning them back on. A rule that set nothing else is removed. `<b>` and `<strong>`, which Standard Ebooks sets in small capitals, are Bold instead.
- Italics stay as Standard Ebooks sets them, for ship names, titles, words in other languages, emphasis and epigraphs. The font has no italic, so the browser slants the Regular.
- A selector on `epub:type` selects `data-epub-type`, and the `@namespace` rule is removed.
- In `core.css`, a selector that begins with `article >` also matches `main >`. The book build removes the `<article>` around a story it extracts from a collection, and the page puts the story’s header directly in `<main>`. A story that keeps its `<article>` matches the selector as Standard Ebooks wrote it.
- `-epub-hyphens`, which browsers do not read, is removed.

An illustration is centered at its own size, and made smaller to fit a narrower column, so it is never wider than the column. In dark mode it is dimmed with `filter: brightness(0.85)` and not inverted, because an ink drawing inverted is a negative; `core.css` inverts only pictures that Standard Ebooks marks `se:image.color-depth.black-on-transparent`. A note reference, which `core.css` raises and sets at 11px, has a line height of 0, so its line is no taller than the others.

The reading column is at most 770px wide, 726px of text with 22px on each side. On a screen 480px wide or narrower, a blockquote’s side margins are 1em instead of Standard Ebooks’ 2.5em, which would leave a phone too narrow a column of 22px text, and the cover is 264px wide instead of 440px, so the title shows under it on the first screen. In dark mode the page is light text on a dark background.

### Building and serving the site

```sh
make pages          # write tmp/site: the committed site/ plus the books’ web pages and EPUBs, laid out as GitHub Pages serves them
make validate-epub  # check every EPUB in tmp/site with epubveri
make serve-locally  # make pages, then serve tmp/site at http://localhost:8000/ on every interface
```

`make serve-locally` serves only `tmp/site`, so a phone on the same network can load the pages without the server exposing the repository. `PORT` sets another port.

The books’ web pages and EPUBs are not committed. On every push to `master`, the Pages workflow runs `make pages` with `PAGES_PYTHON=python`, a Python from `actions/setup-python` with no packages installed, then `make validate-epub` with the same Python, and publishes `tmp/site`. It does not check out the submodules. An EPUB that epubveri finds an error or a warning in, or a book whose EPUB does not match its revision record, stops the deploy.

## The EPUB edition

`python -m qslex.books epub --out DIR` writes each book’s EPUB to `DIR/<author>_<title>.epub`, and the `site` command writes the same file beside the book’s contents page, which links to it. `<author>` and `<title>` are the book’s URL segments ([the web edition](#the-web-edition)), so *Short Fiction* is `h-p-lovecraft_short-fiction.epub`, the name Standard Ebooks gives its own EPUB of the book. `--books-dir DIR` reads the books and `templates/` from `DIR` instead of `books/`. `DIR` is made if it does not exist, and an EPUB already in it is replaced.

The EPUB is made by `qslex/books/epub.py` from the same committed files as the web pages, so it needs no submodules and no packages. The exit status is 0 when every book’s EPUB is written, and 2 when one cannot be made: a manifest is not valid, a file the EPUB is made from is missing or cannot be used, a text file links to a file that is not in the book, two books would have EPUBs with the same name, a vendored font does not match its SHA-256, or a book’s `revision.toml` is missing or does not match the EPUB ([the revision record](#the-revision-record)). The message names the file at fault, and nothing is written.

### The package

The EPUB has the layout of Standard Ebooks’ EPUBs, without `toc.ncx`, which only EPUB 2 reading systems read, and without Standard Ebooks’ logo and titlepage image:

```text
mimetype                      application/epub+zip
META-INF/container.xml        names epub/content.opf
epub/content.opf              the package document
epub/toc.xhtml                the navigation document
epub/css/core.css             templates/core.css
epub/css/epub.css             templates/epub/epub.css
epub/css/local.css            the book’s local.css, when it has one
epub/fonts/                   Abbots Morton Spaceport Sans Senior Regular and Bold, Mono Regular, and their license
epub/images/cover.svg         the book’s images/cover.svg
epub/images/<picture>         the picture of each of the book’s illustrations, from its images/
epub/text/<name>.xhtml        each file of the book’s text, the endnotes included when it has them
```

The reading order, which is the package document’s spine, is the titlepage, the imprint, the stories in manifest order, the endnotes when the book has them, the colophon and the Uncopyright. The package document’s manifest lists every file, a picture with its media type, `image/png` or `image/jpeg`. The package document, the spine and the navigation document are made from the book’s manifest and text each time; none is written by hand.

### The text of the EPUB

Each file of the text is the committed file in `text/`, with these changes:

- The sentences of the web edition are removed, and those of the EPUB kept ([sentences for one edition](#sentences-for-one-edition)).
- Each gloss span is replaced by the Quikscript it holds, so the EPUB has no glosses and no word’s ordinary spelling.
- The stylesheet links in `<head>` are replaced by links to `core.css`, `epub.css` and `local.css`, in that order, which is the order of the web edition’s stylesheets.

Everything else is copied as written, `epub:type`, `xml:lang` and `translate="no"` included. The files of the text are in one directory in the EPUB, as in `text/`, and the pictures in `images/` beside it, as in the book’s directory, so a link from one file to another, a note reference and its backlink, and an illustration’s `src` stay as written. A link to anything but a place in the file, an `https:` URL, another file of the book or a picture of the book fails the command.

The cover, the titlepage, the headings and the text are as the committed files have them: in Quikscript, but for the text kept in Latin letters and the cover’s lettering ([the cover](#the-cover)). The metadata and the labels of the navigation document are in Latin letters.

### The stylesheets and the fonts

Quikscript’s letters are in the Private Use Area, which no reading system has a font for, so the EPUB embeds the fonts the web edition uses, the vendored files whose SHA-256s `src/qslex/desk.py` records, with the SIL Open Font License beside them, as the license asks.

`core.css` and the book’s `local.css` are the web edition’s files. `epub.css` is the EPUB’s counterpart of `web.css`: the `@font-face` rules, the font sizes, the rules for the front and back matter from `web.css`, and rules for the titlepage, which the web edition does not show. It leaves out the web pages’ reading column, dark mode, Latin text around the book, contents pages, index and popover, because a reading system sets its own margins and colors. The command writes each selector on `data-epub-type` in the three files as a selector on `epub:type`, which the EPUB’s XHTML has, and adds the `@namespace` rule those selectors need. Comments are copied as written.

The font sizes follow the font’s rules, as on the web pages: every size is a multiple of 11px, Bold is used only at 22px and larger, font smoothing is off, there are no small capitals, and italic is the slanted Regular that a reading system draws. A reading system can scale the text to a size the reader chooses, which blurs the glyphs at sizes that are not a multiple of 11px; the EPUB does not prevent it.

### The package document

`templates/epub/content.opf` is filled in with the book’s metadata, and its manifest and spine are written from the files of the package:

| Metadata                        | Value                                                                                                      |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `dc:identifier`                 | the book’s URL in the web edition, `https://library.quikscript.net/books/<author>/<title>/`                 |
| `dc:title`, `dc:creator`        | the manifest’s `title` and `author`, in Latin letters                                                       |
| `dc:language`                   | `en-Qaas`, the [tag for Quikscript text](conformance.md#the-language-tag)                                  |
| `dc:date`                       | the manifest’s `released`                                                                                  |
| `dcterms:modified`              | the manifest’s `revised`                                                                                   |
| `dc:publisher`                  | Quikscript Library                                                                                         |
| `dc:source`                     | the manifest’s `edition-url`                                                                               |
| `dc:description`                | “*title* by *author*, written in Quikscript.”                                                              |
| `dc:rights`                     | the imprint’s public-domain paragraph without its last sentence: the text is dedicated under CC0, as the Uncopyright says |
| accessibility                   | described below                                                                                            |

The package’s `xml:lang` is the language of the text kept in Latin letters, which is the `xml:lang` of the titlepage’s `<title>`. The book’s producers and the people who made the Quikscript edition are not listed as contributors.

The accessibility metadata says what is true of a text in the Private Use Area. Its access modes are textual and visual, and the mode sufficient to read it is visual, because screen readers and braille displays have no reading for Quikscript’s code points: only the embedded font makes the text readable, and only to a reader who sees it. The features listed are the reading order, the structural navigation of the headings and the table of contents, and the hazards are none. The summary says that the text cannot be read aloud and gives the URL of the Standard Ebooks edition, which has the same text in ordinary spelling and is the edition a reader who uses a screen reader needs. The package makes no claim of conformance to EPUB Accessibility.

### The navigation document

`templates/epub/toc.xhtml` is filled in with two lists, in Latin letters:

- The table of contents has an entry for each file of the text in reading order, labeled with the file’s `<title>`, as the web edition’s titles are ([titles](#titles)). Under each story is an entry for each of its `<section>` elements that has an `id` and a heading or `<hgroup>` of its own, nested as the sections are. The label is the heading’s Latin text, read from its gloss spans, with the parts of an `<hgroup>` joined by a colon, as in Standard Ebooks’ tables of contents: “I: The Horror in Clay”.
- The landmarks have the first story as the start of the body matter, labeled with the book’s title, and, for a book that has them, the endnotes, with the `epub:type` `backmatter endnotes` and the label Endnotes, as Standard Ebooks’ landmarks have them.

### The same bytes from the same commit

Two builds from the same commit write the same bytes on any machine. The zip file has `mimetype` first, then the other files in the order of the UTF-8 bytes of their paths. Every entry is stored uncompressed: deflate’s output differs between zlib implementations, and some Python builds link zlib-ng. Every entry has the manifest’s `revised` in UTC as its timestamp, is marked as made on Unix with the permissions `rw-r--r--`, and has no extra field, and the archive has no comment. Nothing in the EPUB comes from the modification times of files, the working directory, the locale, the time zone or the umask. `tests/test_books_epub.py` runs the command under two time zones, locales, umasks, hash seeds and working directories, and compares the bytes.

### The revision record

A book’s EPUB must not change without its `revised` changing. Each book’s directory has a generated file, `revision.toml`, which the build writes and which is committed:

```toml
# Written by `make books`; do not edit it by hand. …
revised = 2026-12-14T20:00:00Z
contents-sha256 = "…"
```

`contents-sha256` is the SHA-256 of the EPUB’s entries, each one’s path, length and bytes, made with `revised` replaced by 1980-01-01T00:00:00Z, so the digest changes when anything in the EPUB changes but the revision: the text, the cover, a stylesheet or template, a font, the manifest’s other fields, or the code that makes the EPUB. The digest is computed from the entries rather than the zip file’s bytes, so a change in how `zipfile` writes the same entries does not change it.

The build makes the EPUB of each book that passes every check, from the text as it writes it, and compares it with the record in the book’s directory:

- When there is no record, it writes one.
- When `revised` in `book.toml` is earlier than the recorded one, the book fails.
- When the digest differs from the recorded one and `revised` is the recorded one, the book fails with a message that names `revision.toml` and the field to change:

  ```text
  FAILED: h-p-lovecraft_short-fiction
    the EPUB has changed since the revision recorded in books/h-p-lovecraft_short-fiction/revision.toml, 2026-12-14T20:00:00Z; set revised in books/h-p-lovecraft_short-fiction/book.toml to the date and time of this revision, which is later
  ```

- Otherwise, which is when nothing changed or `revised` is later, it writes the record with the book’s `revised` and the digest.

A book that fails this has nothing written, as for a failed check. `--draft` writes its text and cover anyway and leaves the record as it was, so a contributor can read the text before choosing a revision. `--check` fails when the record does not hold the book’s `revised` and the digest of the EPUB made from the fresh build. The `site` and `epub` commands make the same digest from the committed files, and fail when the record does not match, so the Pages workflow does not publish an EPUB that changed without a new revision.

Deleting `revision.toml` makes the next build write a new one without comparing anything, so a pull request that deletes it should be read as one that skips the check.

### Validating the EPUBs

`make validate-epub` runs [epubveri](https://github.com/veripublica/epubveri) on every EPUB in `tmp/site`, which `make pages` writes, and fails when one has an error or a warning. epubveri checks an EPUB against the EPUB specification, as W3C’s epubcheck does, without Java. Its exit status is 0 when no EPUB has an error, whatever its warnings, 1 when one has an error, and 2 when it cannot run; it has no option that fails on warnings. The target therefore runs it twice: once for the report a person reads, and once with `--format json`, whose output `python -m qslex.books.validation` reads. That command fails when the report counts a warning for any EPUB, and also when the report does not have the shape it expects, so a later release that changes the format cannot pass every EPUB. `tools/epubveri.sh` downloads the prebuilt binary of the pinned release for the machine it runs on, Linux or macOS, on x86-64 or ARM, into `tmp/tools/`, checks the archive’s SHA-256 before unpacking it, and runs it with its arguments. The release and the SHA-256s are in that script only. epubveri is licensed under the AGPL: the repository downloads it and runs it, and copies nothing from it.

The CI workflow runs `make pages validate-epub` after `make check`, and the Pages workflow runs `make validate-epub` before it publishes. `make check` does not run it, because it downloads the binary. The tests in `tests/test_books_epub.py` cover what epubveri cannot know: the bytes, the text without glosses, the metadata, the sentences of each edition and the revision record.

epubveri reports these findings of the lowest severity, usage, when it is run with `-u`; none is an error or a warning:

- The cover’s `xlink:href` is deprecated in SVG 2. The cover is Standard Ebooks’ file, copied byte for byte.
- `epub.css` declares fonts with `@font-face`.
- No content document refers to `fonts/LICENSE-OFL-1.1.txt` or to the cover, which is the package’s `cover-image`.
- In a book with endnotes, the `epub:type` `endnote` on each note’s `<li>` is deprecated (OPF-086b). The build adds it for reading systems that read it ([Endnotes](#endnotes)).

### Limitations

- The cover is an SVG. Some reading systems do not show an SVG cover in their library view. A cover lettered in Quikscript will replace Standard Ebooks’ cover; until then it is used as it is, and it is not converted to a raster image.
- The text is Quikscript in the Private Use Area. A reading system that replaces the book’s font with the reader’s shows boxes, and screen readers and braille displays cannot read it.
- A reading system can scale the text, and a scale that is not a multiple of 11px blurs the glyphs. A reading system with a smallest font size larger than 11px enlarges the imprint’s paragraph in Latin letters.
- The navigation document lists the sections of a story that have their own headings. A story whose chapters have no `id` has no entries under it.
- The EPUB has no dark-mode rule for illustrations, so a reading system’s dark mode shows them as they are, or as the reading system changes pictures.
- A book with illustrations has no List of Illustrations ([illustrations](#illustrations)).
