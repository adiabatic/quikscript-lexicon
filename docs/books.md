# Books

This is the spec for [`src/qslex/books/`](../src/qslex/books), which builds the Quikscript text of the books under [`books/`](../books). Each book is one public-domain story from a [Standard Ebooks](https://standardebooks.org/) source repository, converted by the [transliterator](latin2qs.md) with [fix-ups](fixups.md). This step writes text only. It does not write web pages, EPUB packages, covers, or front and back matter.

The package calls only the public API of `qslex.latin2qs` and `qslex.fixups`: for example, it takes the words of a phrase from `Piece.words`, and its excerpts from `excerpt()`, which strict mode uses too. `tests/test_books.py` fails when it imports a name that begins with an underscore from either module, or reads such an attribute.

## Layout

```text
books/
  README.md
  fixups/*.tsv                  the collection tier of fix-ups, shared by every book
  upstream/<se-repository>/     a Standard Ebooks source repository, as a git submodule
  <author_title>/               one book, named with Standard Ebooks’ author_title slug
    book.toml                   the manifest
    fixups/*.tsv                the book tier of fix-ups
    text/<name>.xhtml           the generated Quikscript text, committed
```

The upstream repositories are read and never edited. Git’s submodule pin records which commit of each one a book is built from, so the manifest does not record it. [`books/README.md`](../books/README.md) says how to add a book and how to move a submodule to a newer commit.

## Running it

The build needs the `books` extra, which installs what the `translit` extra does. The dev group already has it.

```sh
make books                                                   # build every book and write its text
uv run python -m qslex.books h-p-lovecraft_the-call-of-cthulhu  # build one book
uv run python -m qslex.books --check                         # what `make check` runs
uv run python -m qslex.books --draft h-p-lovecraft_the-call-of-cthulhu
```

- `BOOK …` names books by their directory under `books/`. With none, every directory there that has a `book.toml` is built, in name order.
- `--check` builds in memory and writes nothing. It fails when a book fails one of [the checks](#the-checks), or when a file in a book’s `text/` directory is missing, differs from a fresh build, or is not produced by the build.
- `--draft` writes each book’s text even when the book fails a check, with the proofreading marks ⬌, ⚠️ and ✢ left on the unresolved words, and still exits with status 1. A book that passes every check is written as without `--draft`. This is the way to write fix-ups: build a draft, search it for the marks, add rows, and build again.
- `--out DIR` writes each book’s text to `DIR/<book>/text/` instead of the book’s own directory, and `--check` compares it there.
- `--books-dir DIR` reads the books, `upstream/` and `fixups/` from `DIR` instead of `books/`.
- `--lexicon DIR` names the directory with `quikscript-lexicon.json`, as for the transliterator.

Without `--check`, a book that passes every check has its text written, and any other `.xhtml` file in its `text/` directory is removed. A book that fails a check has nothing written, unless `--draft` is given.

The exit status is 0 when every book passes, 1 when a book fails a check or a file differs from a fresh build, and 2 when a book cannot be built at all: its `book.toml` is not valid, its upstream repository is not checked out, a source file is missing or cannot be edited, or a fix-up file has an error. The messages name the file at fault. An upstream repository that is not checked out is reported with the command that checks it out, before spaCy is loaded:

```text
h-p-lovecraft_the-call-of-cthulhu cannot be built: books/upstream/h-p-lovecraft_short-fiction is not checked out. Check it out with:
    git submodule update --init books/upstream/h-p-lovecraft_short-fiction
```

## The manifest

Each book’s `book.toml` says where its text comes from:

```toml
title = "The Call of Cthulhu"
author = "H. P. Lovecraft"
upstream = "h-p-lovecraft_short-fiction"
convert-languages = ["x-chthonic"]

[[source]]
file = "src/epub/text/the-call-of-cthulhu.xhtml"
extract = "the-call-of-cthulhu"
```

| Key                 | Required | Meaning                                                                                                   |
| ------------------- | -------- | --------------------------------------------------------------------------------------------------------- |
| `title`             | yes      | the book’s title, in Latin letters                                                                         |
| `author`            | yes      | the author’s name, in Latin letters                                                                        |
| `upstream`          | yes      | the name of the upstream repository’s directory under `books/upstream/`                                    |
| `convert-languages` | no       | the `xml:lang` tags whose text is converted to Quikscript instead of being kept in Latin letters; empty by default |
| `[[source]]`        | yes      | one table for each upstream file the book is built from, in order                                          |
| `source.file`       | yes      | the file’s path inside the upstream repository, with forward slashes                                       |
| `source.extract`    | no       | the `id` of the element that holds the story, when the file is part of a collection                        |

Each source is written to the book’s `text/` directory under the source file’s own name. The build checks the manifest and fails, naming the file, on an unknown or missing key, on an empty or mistyped value, on an `upstream` that is not a single directory name, on a `file` that is not a relative `.xhtml` path without `.` or `..` parts, on an `extract` with whitespace, on a `convert-languages` entry that is English (an English element is always converted), has whitespace or is repeated, and on two sources whose files have the same name. Language tags are compared without regard to case.

## The transformation

Each source file is changed in these ways before its words are converted. The edits are made on the text of the tags: a tag is found with a regular expression, and only the characters the edit changes are replaced, so everything else in Standard Ebooks’ file, such as indentation, attribute order and the spelling of character references, stays as written. No parser is used beyond the standard library’s `re`.

1. **The story is extracted.** With `extract`, the element with that `id` is found in `<body>`, and its content replaces the content of `<body>`. The other stories of the collection are left out.
2. **The `<article>` is removed.** The element named by `extract`, such as `<article id="the-call-of-cthulhu" epub:type="se:short-story">`, is not kept around its content. In Standard Ebooks’ books of a single work, `<body>` holds the work’s sections directly, with no element around the whole work: *The Turn of the Screw* has `<body epub:type="bodymatter z3998:fiction"><section id="chapter-1" epub:type="chapter">`. A story extracted from a collection is now the whole book, so its `<header>` and `<section>` elements are put directly in `<body>`, whose `epub:type` already says the work is fiction. The element’s `id` and `epub:type` are dropped with it.
3. **The indentation the element added is removed.** Each line of the content loses the whitespace by which the element’s start tag was indented more than `<body>`’s, one tab for a story in an SE collection, so the file is indented as a single-work file is.
4. **Headings are promoted.** Every heading in the content is raised by the same number of levels, so that the highest becomes `<h1>`. In an SE collection the story’s title is an `<h2>` and its chapter headings are `<h3>`, so the title becomes `<h1>` and the chapter headings `<h2>`.
5. **Language tags.** The root element’s `xml:lang` becomes `en-Qaas`, the [tag for Quikscript text](conformance.md#the-language-tag). The `<title>` in `<head>` stays in Latin letters, so it is given the root’s original `xml:lang`, which is `en-US` for Standard Ebooks’ American books. An element kept in Latin letters keeps its own `xml:lang`. An element in a language listed in `convert-languages` also keeps its `xml:lang`, such as `x-chthonic`, although its text is now in Quikscript: a private-use tag cannot take a script subtag.

Without `extract`, only the language tags change. A file’s lines are not added or removed inside the parts that are kept, so every report gives the line in the upstream file.

The converter then reads the file as markup, with these [markup rules](latin2qs.md#markup):

- `<head>` is skipped: its content is copied unchanged.
- An element is kept in Latin letters when its `epub:type` includes `z3998:roman`, so a Roman numeral such as the I of a chapter heading is written as it is; or when its `xml:lang` is not English and is not in `convert-languages`. An element whose language is in `convert-languages` is converted, so the invented language of `<i xml:lang="x-chthonic">` gets the Quikscript spellings that its fix-ups give it, while `<i xml:lang="kl">` stays in Latin letters. Everything else is converted.
- The grade is Senior, the default `Options()`. A Junior edition would be built by the same code with `Options(junior=True)` and written to a directory of its own (`qslex.books.build.Edition`).

## Gloss spans

Every word written in Quikscript is wrapped in a span whose `title` is the word in Latin letters, so that a later step can make a page on which tapping a word shows the English word. Another later step removes the spans for the EPUB.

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

- **A book-tier fix-up rule decided nothing.** It is reported with its file and line, as strict mode reports it ([Fix-ups: strict mode](fixups.md#strict-mode)). A collection-tier rule is normally unused by any one book, so it is not reported for one book.
- **The converter moved markup or replaced input** (`Transliteration.rewritten()`): a tag inside a word, which is moved after the word, or the whitespace between the words of a phrase that is spelled as one word. Each place is reported with its upstream line.
- **A Latin letter is in the text of `<body>`** outside an element kept in Latin letters. Attribute values, such as the gloss titles, are not text. An unmatched word is reported as unresolved and is not reported again here. This check finds text that the converter copies unchanged, such as the content of a `<style>` element.

When every book is built, which is what running with no book names does, the build also reports each collection-tier rule that no book used, with its file and line, and fails on it. The check is skipped when a book could not be built, because that book’s rules are not known.

Each book that is built prints one line with the number of words written in Quikscript, which is the number of gloss spans, and the number of fix-up rules used in each tier, in this form:

```text
<book>: <words> words in Quikscript; fix-up rules used: <used> of <rules> in the collection tier, <used> of <rules> in the book tier
```

When every book is built, a last line gives the number of collection-tier rules that at least one book used.

## Freshness

The text is committed, and `make check` runs `python -m qslex.books --check`, which fails when a committed file differs from a fresh build, as `make check` does for the [other generated files](../HACKING.md#checks). The output is the same bytes from the same commit: it depends only on the upstream files, the manifests, the fix-ups and the lexicon, and the files are written as UTF-8 bytes with the upstream file’s line endings. `tests/test_books.py` builds a book twice in one process, and once each under two `PYTHONHASHSEED` values, and compares the bytes.

CI checks out the submodules before it runs `make check`.
