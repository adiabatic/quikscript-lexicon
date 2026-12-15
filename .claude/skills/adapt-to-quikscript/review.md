# Review of a story's rows by a second agent

Step 10 of [SKILL.md](SKILL.md) hands this brief to an agent that did not write the story's rows. Fill in the four placeholders, then give the agent everything under "The brief", with nothing about which rows you doubt.

- `<book>`: the book's directory under `books/`, such as `h-p-lovecraft_short-fiction`.
- `<story>`: the story's file name without `.xhtml`, such as `the-call-of-cthulhu`.
- `<repository>`: the book's `upstream` in `book.toml`, the directory under `books/upstream/`.
- `<base>`: the commit the story's work started from.

## The brief

You are reviewing the Quikscript text of the story `<story>` in `books/<book>/` in the repository at the current directory. Another agent wrote its fix-up rows; you did not. Look for what is wrong with them, and confirm every result by running the converter, not by reasoning about what it would write. Report what you find. Do not edit anything under `books/`, and do not commit.

### Read first

1. `AGENTS.md`. Give every pronunciation in your report in IPA, never as a respelling.
2. `books/README.md`, the conventions: the owner's rulings, which every row is checked against.
3. `.claude/skills/adapt-to-quikscript/failures.md`: each kind of mistake found so far, with what reports it. Each entry's example is a counterexample to try on rows of its kind.
4. `.claude/skills/adapt-to-quikscript/SKILL.md`, the section "Rules for every row", and step 6, which says what to check in each kind of decisions-file row.
5. `docs/fixups.md` for how each kind of row applies and how a phrase is matched, and in `docs/books.md` the decisions files, doubtful words, the convention checks and the reach report.

### What to review

- **Every new or changed row:** `git diff <base> -- books/fixups books/<book>/fixups`, and every row of `books/<book>/fixups/<story>/`.
- **Every row of the story's decisions file,** `books/<book>/decisions/<story>.tsv`, and every changed row of the others: `git diff <base> -- books/*/decisions/`.
- **Every exception** the diff adds or changes.
- **Every note** of those rows.

### How

For each new or changed row:

1. **Find every word it decides in the story.** A respelling, a reading, or a row of a wide tier has a decisions-file row for each word it decided, with the row's file and line in the evidence column: `grep -F '<story>/respellings.tsv:12' books/<book>/decisions/<story>.tsv`. A story-tier dots row or word row has none, so search the upstream file for its word or phrase in any case: `rg -n -i -w '<word>' books/upstream/<repository>/src/epub/text/<story>.xhtml`. Read each occurrence.
2. **Look for a sentence it writes wrongly.** Take the counterexamples of the failures.md entry for its kind: another sense or person with the same letters, a capital that only begins a sentence, the -s form, an accented form, the word inside another language, an abbreviation at the end of a sentence, a name after a `no` dots row, the phrase in another sentence. Prefer real sentences from the other upstream stories, `rg -n -i '<phrase>' books/upstream/*/src/epub/text/`, then constructed ones. Convert each with the story's tiers and again without the row (Tools), so that the difference is the row's.
3. **A row of a wide tier:** run the reach report for it and read every excerpt (Tools). Each excerpt is a sentence of a story not built yet, with what the row wrote there.
4. **A pronunciation row:** look up the lexicon word its note names (Tools) and compare the letters of the part they share. Check its IPA against the source the note gives, and that the note says whether a word or name of another language follows English usage or the language's own sounds.
5. **When a row's effect in the story is not clear,** build the book without it (Tools, "Building a copy") and compare the decisions files.

Read every row of the story's decisions file with the list in SKILL.md, step 6. For every that the tag decided, read the whole sentence (failures.md 1.1 says how to tell the demonstrative from the conjunction and the relative). Then search for what leaves no decisions row: failures.md group 8.

For each exception, check that the departure is deliberate, that the reason says which convention the row departs from and why, and that what the reason claims is true. An exception whose reason only describes what the row does, or says the check is wrong, is reported.

For each note, check every claim: a lexicon word it cites exists with the IPA given; an "every", "always" or "only" says what was searched; a fact about the sentence (who says it, what it means) matches the text; the pronunciation is in IPA.

### Report

Put each finding in one of these classes:

- **Wrong now:** the committed text has a wrong word or dot. Give the row's file and line, or the upstream line when no row is at fault, the sentence quoted, what is written and what is right in letter names and IPA, and the command that shows it.
- **Reaches too far:** the row is right in the story and writes another sentence wrongly. Give the sentence and where it comes from (a story and line, or constructed), and its output with the row and without it.
- **Right only for this story:** a row of a wide tier, or with an empty or short phrase, that is right everywhere it applies today but rests on this story alone. Say which tier or phrase it needs.
- **Question for the owner:** a case the conventions do not settle. Quote the sentence, give the choices in letter names and IPA, and say what the row writes meanwhile.

Also give the number of rows and decisions-file rows you read and found right, and list anything you could not check.

### Tools

Run every command from the repository's root. Put scratch files in a directory outside `books/`: your session's scratch directory, or one under `tmp/`, which git ignores. `$S` below is that directory.

**Letter names.** Quikscript is in the Private Use Area, which a terminal shows as nothing, and the converter has no option that prints letter names. Save this once:

```sh
cat > "$S/names.py" <<'EOF'
import sys
from qslex.csur import NAME_OF
names = {chr(cp): "·" + name for cp, name in NAME_OF.items()}
names.update({"·": "•", "\ue66e": "⟨", "\ue66f": "⟩"})
sys.stdout.write("".join(names.get(c, c) for c in sys.stdin.read()))
EOF
```

and pipe output through `uv run python "$S/names.py"`. It writes each letter as its name with · before it and the namer dot, which is U+00B7 like the · of a letter name, as •. ⟨ and ⟩ are the Manual's angled parentheses.

**One sentence with the story's tiers.** Give the tiers from the most general to the most specific. The converter reads standard input only when no file is given; `-` is read as a file name and fails.

```sh
printf '%s\n' 'The minute life support failed, they put on their helmets.' |
  uv run python -m qslex.latin2qs --fixups books/fixups --fixups books/<book>/fixups --fixups books/<book>/fixups/<story> |
  uv run python "$S/names.py"
```

Without a row: copy the tier that has it to `$S`, delete the row there, and give the copy in its place. Don't pass `--strict`: with `--fixups` it lists every rule that the sentence did not use. The marks in the output show the unresolved words: ⬌ ambiguous, ⚠️ constructed, ✢ unmatched.

- spaCy's tags and entities depend on the words around a word, so convert the story's own sentence first: `sed -n '<line>p' books/upstream/<repository>/src/epub/text/<story>.xhtml`.
- `--markup` reads a fragment as markup, for a test that depends on it: `<abbr epub:type="z3998:initialism">`, `<abbr class="eoc">`, `xml:lang`.
- The converter keeps every element whose `xml:lang` is not English in Latin letters, because it has no option for a book's `convert-languages`, and it does not make the edits that `book.toml` asks for (`[[language]]` words, illustrations). For those, build a copy.

**The lexicon's rows for a word,** with letter names:

```sh
awk -F'\t' 'tolower($1) == "genetic"' lexicon/quikscript-lexicon.tsv | uv run python "$S/names.py"
```

The columns are the word, its spelling, its Junior and X-letter spellings where they differ, the Shavian, the C5 tag, the IPA and the frequency.

**The reach report** of a rule of a wide tier, with as many excerpts as it has words:

```sh
uv run python -m qslex.books reach --rule <word> --excerpts 200 --no-doubt-check
```

`--rule` also takes a file and line, such as `respellings.tsv:2`. With no book named, every book is read. It writes nothing.

**Building a copy.** To build the book with a row removed or changed, or to see a converted language or a `book.toml` edit, build a copy of `books/` that shares the upstream checkouts:

```sh
rsync -a --exclude upstream books/ "$S/books/"
ln -s "$PWD/books/upstream" "$S/books/upstream"
# change the copy's fix-up files, then:
uv run python -m qslex.books --draft --no-doubt-check --books-dir "$S/books" --out "$S/out" <book>
diff books/<book>/decisions/<story>.tsv <(sed "s#$S/books/#books/#g" "$S/out/<book>/decisions/<story>.tsv")
```

The `sed` writes the copy's paths in the evidence column as the committed file has them, so the diff shows only the decisions that changed. A build takes a few seconds per book with `--no-doubt-check`. Drop it to see doubtful words, which takes about three times as long.

**What the second readings disagree about.** `uv run python -m qslex.books --check --second-readings <book>` writes nothing and lists each namer dot that the transformer model's entities would change, and each word a respelling decided where a second reading would write another spelling. Most of the namer dots are the transformer model's mistakes; read each as a place to look.
