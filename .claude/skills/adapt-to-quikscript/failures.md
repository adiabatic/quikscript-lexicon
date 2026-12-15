# What goes wrong when a story is adapted

Each entry is a kind of mistake that was made, or found by an audit, in "The Call of Cthulhu" and "Omnilingual" and in the stories of the two collections that are not built yet. It gives what goes wrong, the real example, what reports it today, and the row that fixes it. Entries marked **handled by the converter** describe a mistake the converter no longer makes; they are kept so that nobody writes a row for it.

## Notation

- A spelling is written in letter names, as fix-up rows write it: ·They·At·Tea. In a spelling, • is the namer dot, as the letter-name command in [review.md](review.md#tools) prints it: •·Key.·Ox.
- In Latin text, · before a word is the namer dot: The Wizard of ·Oz.
- IPA is in ReadLex's conventions, as fix-up rows write it.
- The wide tiers are the collection tier, `books/fixups/`, and a book's tier, `books/<book>/fixups/*.tsv`. The story tier is `books/<book>/fixups/<story>/`.
- A line number is a line of the upstream file, `books/upstream/<repository>/src/epub/text/<story>.xhtml`, as the build and the decisions files give it.
- "Decisions file, kind `x`" means a row of `books/<book>/decisions/<story>.tsv` whose `kind` column is `x` ([docs/books.md](../../../docs/books.md#the-kinds-of-row)).

## Handled by the converter: write no row for these

- The that of a lexicon phrase (so that, except that, that is): 1.7.
- has, used and supposed before "to" where the words around them settle the form: 1.6.
- A wide-tier dots row that one book needs undone: 2.12.
- God inside a capitalized epithet that begins inside a sentence: 3.7.
- A dots phrase matching a capital that only begins a sentence: 3.10.
- A title directly after a name: 3.11.
- Compound titles, titles with no name after them, and a title-adjective before a place: 3.5.
- One dot on an initialism written with periods, and on a capital initialism with a spellings row: 4.1.
- A second dot on a letter after an initial, and initials rows inside an initialism: 4.3.
- The period of an abbreviation that ends a sentence, where Standard Ebooks marks it `class="eoc"`: 4.4.
- An accented word losing the name role of the row it is spelled from: 2.8.
- The two rows of that, which one IPA cannot choose between: the `pos` column, 1.1.

## 1. The tag chose the wrong spelling

### 1.1 that: the demonstrative and the sign exchanged

- **What goes wrong.** The Penn tag chooses between the demonstrative, ·They·At·Tea (DT0), and the §III sign ·They·Tea (CJT), which writes the conjunction and the relative. Both lexicon rows have the IPA ðæt, so a list of heteronyms by IPA shows no difference: the earlier audits listed them that way and found none of the 15 wrong ones.
- **Example.** Omnilingual 39, “We always find [that]—except, of course, at places like Pompeii”: tagged IN and written ·They·Tea; right ·They·At·Tea, the demonstrative pronoun, the object of find. Cthulhu 38, “and I know [that] panic would have broken loose”: tagged DT and written ·They·At·Tea; right ·They·Tea, the conjunction after know (said ðət in running speech).
- **How to tell them apart.** DT0 when that goes with a noun ("that tall one", "that cryptic regularity", "chant that hideous phrase", where chant is the verb) or stands for a thing ("expected that to erase", "the secret—that was never spoken aloud", "that which I hope", and "that is" meaning "in other words" or "I mean"). CJT when it begins a clause after a verb, noun or adjective ("I know that panic would", "meant that sounds like -ng"), when it is a relative that could be which or who ("something like this, that would be self-explanatory"), and in a cleft sentence ("It was then that he began"). A that before a noun is the conjunction when the noun is the subject of the clause it begins (panic, above). The that of degree ("wait that long") is an open question (3.9 has the other open questions): write `AV0`, which keeps the lexicon's ·They·Tea, and list it for the owner.
- **Found by.** The doubtful-word check, for most. Every that a tag decided is a decisions-file row of kind `tag`, with its letter names. Every model missed Omnilingual 111 (8.1).
- **Fix.** A story-tier respelling with the sentence's phrase, the IPA ðæt and `pos` DT0 or CJT. Its note names the word's role: "the demonstrative pronoun, the object of find; spaCy tags it a conjunction".

### 1.2 A heteronym whose spellings differ by part of speech or tense

- **What goes wrong.** The tag gives a verb the noun's tag, or a past tense the present's, and the row for that tag is written with no mark. The tag of read is unreliable when no auxiliary or "to" comes before it: three test sentences without one ("I read the book yesterday", "I read books daily", "The book I read was good") were all tagged wrong.
- **Example.** Cthulhu 33, “the manuscript [records] daily calls of the young man”: tagged NNS and written ·Roe·Et·Key·Awe·Roe·Day·Zoo, ˈrekɔːdz; right ·Roe·It·Key·Awe·Roe·Day·Zoo, rɪˈkɔːdz, the verb. Cthulhu 162, “That was the document I [read]”: tagged VBP and written ·Roe·Eat·Day, riːd; right ·Roe·Et·Day, red. Omnilingual 53, “working with [minute] delicacy”: written ·May·It·No·It·Tea, ˈmɪnɪt; right ·May·I·No·Ye·Ooze·Tea, maɪˈnjuːt. "Naudsonce" 390, the verb converts written ˈkɒnvɜːts for kənˈvɜːts.
- **Found by.** The doubtful-word check; the decisions file, kind `tag`. Compare letters, not IPA: in “the learned societies” the tag VBN gives the letters of the adjective ˈlɜːRnƏd, so it is right.
- **Fix.** A story-tier respelling with the phrase.

### 1.3 A capitalized common word given the proper noun's row

- **What goes wrong.** The lexicon is looked up in lowercase, so a capitalized common word that spaCy tags NNP gets the row of the name. 41 lexicon words have a second spelling that only NNP, SYM, FW or UH reaches (Reading, Job, Nice, Slough).
- **Example.** Omnilingual 187, “the Reading Room”: tagged NNP and written ·Roe·Et·Day·-ing, ˈredɪŋ, the town; right ·Roe·Eat·Day·-ing, ˈriːdɪŋ.
- **Found by.** The decisions file, kind `tag`, with `tag NNP` in the evidence and (NP0) after what was written; the doubtful-word check when the transformer model tags it a noun.
- **Fix.** A story-tier respelling with the phrase.

### 1.4 A dialect or clipped spelling written as another word

- **What goes wrong.** A spelling in dialogue that is also a lexicon abbreviation or initialism is written as that word, with no mark.
- **Example.** "The Dunwich Horror" 109 and 110, “Col’ Spring Glen”: Col’ (cold) written as colonel, ·Key·Utter·Roe·No·Utter·Low, ˈkɜːRnəl; right ·Key·Owe·Low, kəʊl. Line 36, pa (father) written as the initialism, ·Pea·Eat·Eight, ˌpiːˈeɪ; right ·Pea·Ah, pɑː.
- **Found by.** The decisions file, kind `tag`, where the alternatives show the other row; the doubtful-word check, whose parse reading flagged both Col’ when the signals were measured, although the transformer model flagged neither. Read the dialogue's short words and the words with an apostrophe at either end.
- **Fix.** A respelling with the phrase when the lexicon has the right row (pa, pɑː). Otherwise a reading with the phrase and a headword that has the sounds: `col` / `Col’ Spring Glen` / `coal` writes ·Key·Owe·Low, and its note says so ("cold with its d dropped, kəʊl, written as the lexicon writes coal"). Convert the sentence first, because the apostrophe can be a token of its own.

### 1.5 A word no tag can decide, decided again in each story

- **What goes wrong.** For some words the lexicon has two spellings under one tag, so every occurrence is ⬌ and needs a row: evening (ˈiːvnɪŋ and ˈiːvənɪŋ), wind (wɪnd and waɪnd), deserts, represented, representing, putting, swinging, tinged, rows, graves, bows, lead, mate. Each story writes rows for the same choice, and a later one can choose the other way with nothing to compare it with.
- **Example.** evening has three phrase rows in Omnilingual's tier and one in Cthulhu's, and `evening` / “that evening” is a key of both. The unbuilt stories have evening 92 times in Piper's and 53 in Lovecraft's, and wind 70 times in Lovecraft's.
- **Found by.** The build (⬌).
- **Fix.** A story-tier respelling with the phrase, after searching every tier for the word (`rg -i '^evening\t' books/fixups books/*/fixups`) and choosing as the earlier rows did. A respelling with an empty phrase in a wide tier needs an exception to `wide-respelling`; the owner has written three (again and against, each one word said two ways, and mate in Lovecraft's tier after the reach report). Propose another to the owner with the reach report's counts instead of writing it.

### 1.6 The forms of have, has, used and supposed before "to" (partly handled by the converter)

- **What goes wrong.** These words have a second form before "to" (hæs in "has to go", juːst in "used to be"), which was once written wherever "to" followed. "has to" meaning possesses, and every passive "used to", got the wrong form with no mark.
- **Example.** Cthulhu 162, “I have looked upon all that the universe [has] to hold of horror”: written ·He·At·See, hæs; right ·He·At·Zoo, hæz. Omnilingual 213, “the shifts these people [used] to keep a civilization going here”: written ·Ye·Ooze·See·Tea, juːst; right ·Ye·Ooze·Zoo·Day, juːzd.
- **Handled by the converter.** It now reads the words around the word ([docs/latin2qs.md](../../../docs/latin2qs.md#the-words-before-to)) and writes both spellings (⬌) where they do not settle it, so both examples are reported as ambiguous.
- **Found by.** The build (⬌) where the converter cannot tell; the decisions file, kind `before-to`, for each form it decided, with its reason.
- **Fix.** A story-tier respelling with the phrase and the form's IPA, with an empty `pos`: juːst (accustomed, or what was once usual), juːzd (the verb use), hæs (must), hæz (possesses), hæf, səˈpəʊst. Read every `before-to` row.

### 1.7 A lexicon phrase replaced the spelling of its that (handled by the converter)

- **Handled by the converter.** Six lexicon phrases (except that, given that, now that, save that, so that, that is) are no longer merged, so their that is written by its tag, and a respelling reaches it as it reaches any that (1.1). A merged phrase's words take their §III contractions: a little is ·Utter ·Low·It·Low. A respelling or reading with a phrase also leaves a lexicon phrase unmerged where it applies (lead singer).
- **Example (before the change).** Cthulhu 24, 51, 100 and 152, “so that his passing”: ·See·Owe ·They·At·Tea; right ·See ·They·Tea. The Uncopyright template's “an item [that is] in the public domain”: ·They·At·Tea ·Zoo in every book; right ·They·Tea ·Zoo. 12 of the 16 such phrases in the two unproofread stories were wrong.

## 2. A row reaches further than the place it was written for

### 2.1 A word row in the collection or book tier

- **What goes wrong.** A pronunciation, alias, spelling, clitic, name or title row in a wide tier decides its word in every story of every book it reaches, for every person and sense, with no mark. It also takes away the ✢, so the build does not ask about the word in a later story; only a `wide` row of that story's decisions file shows it.
- **Example.** The collection's machen `NP0` ˈmækən, written for Arthur Machen, also wrote “Dr. Machen resigned from the faculty of Princeton Seminary in 1929.” as ·May·At·Key·Utter·No; J. Gresham Machen said ˈmeɪtʃən, ·May·Eight·Cheer·Utter·No. It is now in Lovecraft's tier. The collection's breton row (AJ0, ˈbretən), written for “Seventeenth Century Breton architecture”, still writes “Captain Brunot was a Breton” with a dot that the nationality convention forbids, leaves “Breton laughed softly.” (Ronald Breton, a surname) with none, and writes Jules Breton, brəˈtɒn, ·Bay·Roe·Utter·Tea·Ox·No, as ·Bay·Roe·Et·Tea·Utter·No. The collection's colophon row writes the Ionian city in “Xenophanes wrote a poem on the Founding of Colophon” with no dot and no mark.
- **Found by.** In a new story, the decisions file: each word a wide row decided has a row of the row's kind flagged `wide`. Before the row is kept, the reach report, for the books under `books/` only.
- **Fix.** The story tier. The book tier only for the author's own name or a name the reach report shows is the same in every story (Lovecraft's Machen). The collection tier only for a word with one sense and one pronunciation in any text.

### 2.2 A respelling or reading with no phrase in a wide tier

- **What goes wrong.** It decides every occurrence of its word in every later story, although the word is one the lexicon spells two ways.
- **Example.** The collection's respelling `mate` / (no phrase) / meɪt wrote “sipping his mate through a silver bombilla” as ·May·Eight·Tea; right ·May·Ah·Tea·Eight, ˈmɑːteɪ, the drink, which is ⬌ without the row. It is now in Lovecraft's tier, with an exception that cites the reach report's three other mates.
- **Found by.** The check `wide-respelling`.
- **Fix.** A phrase, or the story tier. An exception only with a reason a reviewer can check against the reach report (1.5).

### 2.3 A dots row with an empty phrase

- **What goes wrong.** It sets the dot of every occurrence of its word in the files its tier covers, names included.
- **Example.** Omnilingual's `group` / (empty) / `no`, for “Group One” of the periodic table: “He was posted to Group Headquarters at Uxbridge.” gets no dot; right ·Group Headquarters. Its `helium` / `no` would also take the dot from “the twin cities of Helium”. The collection's `lascar` / `no`, written for “Two Lascar sailors”, took it from “Lascar Row was full of seamen.”
- **Found by.** A wide-tier row: the decisions file, kind `dot` flagged `wide`, and the reach report. A story-tier row: nothing automatic. Before writing it, search the story for every capitalized occurrence of the word (`rg -n -w 'Group' <upstream file>`) and read each.
- **Fix.** The phrase of each occurrence. An empty phrase only in the story tier, and only when every capitalized occurrence in the story is decided the same way.

### 2.4 A `no` row on the first word of a name

- **What goes wrong.** A `no` row also says its word is not part of a name for the word after it. When spaCy puts the next word in the same entity, that word is not the entity's first capitalized word, so the whole name has no dot. When the next word is a fix-up name, it begins a name of its own and takes the dot.
- **Example.** Omnilingual's `cretan` / (empty) / `no`: “Theseus sailed across the Cretan Sea to Knossos.” has no dot anywhere; right ·Cretan Sea. The collection's former `hittite` / `no`: “The Hittite Empire fell about 1180 B.C.” had none; Omnilingual's tier has `hittite` / `Hittite Empire` / `yes` beside its `hittite` / `no`, and the longer phrase decides. The collection's `egyptology` / `no` leaves “the Egyptology Department of University College” with no dot. The other way: Cthulhu's `lost` / `the Lost Lemuria` / `no` makes Lemuria, a fix-up name, begin a name, which gives “·Atlantis and the Lost ·Lemuria” the two dots the title convention wants.
- **Found by.** Nothing automatic for a story-tier row: no word of the name has a decisions row. Search the story for the word followed by a capitalized word.
- **Fix.** A `yes` row with the name's phrase beside the `no` row, or `no` rows with the phrases of the nationality uses only.

### 2.5 A phrase that matches other sentences

- **What goes wrong.** A phrase matches wherever its words recur, in any case for a respelling or reading, and across a hyphen. A short phrase of common words matches sentences it was not written for.
- **Example.** Each was converted with and without the row:
  - `minute` / “the minute life” / maɪˈnjuːt: “The minute life support failed, they put on their helmets.” is written ·May·I·No·Ye·Ooze·Tea; right ·May·It·No·It·Tea, ˈmɪnɪt.
  - `used` / “people used to keep” / juːzd: “In the old days people used to keep their gold in the temple.” is written ·Ye·Ooze·Zoo·Day; right ·Ye·Ooze·See·Tea, juːst.
  - `lead` / “in the lead” / liːd: “The isotopes were sealed in the lead container.” is written ·Low·Eat·Day; right ·Low·Et·Day, led. It also matches “in the lead-lined”.
  - `st.` / “Thomas St.” / street: “Sir Thomas St. Leger” and “Thomas St. John of Boston” get ·See·Tea·Roe·Eat·Tea; right saint, ·See·Utter·No·Tea.
  - `burrows` / “Burrows, and” / `no`: “I sent for Burrows, and he came at once.” loses the surname's dot.
  - `western` / “in Western Europe” / `no` (since removed): “It is the oldest cathedral in Western Europe.” lost its dot.
- **Found by.** In its own story, a respelling or reading has a decisions-file row for each word it decided, with its file and line in the evidence: `grep -F '<story>/respellings.tsv:12' books/<book>/decisions/<story>.tsv`. A dots row has none: search the story for its phrase. A story-tier row reaches no other story; for a wide-tier row, the reach report.
- **Fix.** Lengthen the phrase until it matches only the place meant.

### 2.6 A name row for a word that is also a common word

- **What goes wrong.** An `NP0` pronunciation row or a names.tsv row makes every capitalized occurrence of its word a name, at the start of a sentence, in a heading and in its -s form. Many such rows decide no dot in the text they were written for: of the 18 `NP0` rows from a to h in the collection tier, 15 changed no dot in the two stories.
- **Example.** Piper's `terra` `NP0`: “Terra cotta was the favorite material of the Etruscan potters.” is written •·Tea·Et·Roe·Utter; right no dot. Cthulhu's names.tsv `vigilant` (the freighter): “Vigilant and silent, the old watchman waited by the gate.” gets the dot. The collection's former angell `NP0` dotted Pepys's “There came three Angells out of the East”.
- **Found by.** A wide row: the decisions file, kinds `name` and `pronunciation` flagged `wide`; the reach report. A story-tier row: nothing automatic.
- **Fix.** Give a pronunciation row for a word that is also a common word, or for a word of a title, the common word's tag (NN1, AJ0), unless its name role sets a dot that nothing else sets: rivolta and necronomicon are NN1, because a title takes no dot for being a title. To see whether it sets one, build a copy of `books/` with the tag changed and compare the decisions file (review.md, Tools). Keep a names.tsv row in the story tier, and give such a word a dots row where it is not a name.

### 2.7 The -s form of a fix-up word

- **What goes wrong.** The -s form of a fix-up word is matched with no mark, and the -s form of an `NP0` row is a name. A dots row keyed by a word does not cover its -s form. A key that begins with one of the converter's prefixes is split at the prefix before its -s form is tried.
- **Example.** “The Turcos charged the Prussian guns.” is dotted by spaCy, and Omnilingual's `turco` / `no` row does not cover Turcos. micros is constructed as micro- and the letter s, ·May·I·Key·Roe·Owe·Et·See ⚠️. An -es form is not matched (dinguses stays ✢).
- **Found by.** The -s form of a wide row: the decisions file, its kind flagged `wide`. Of a story-tier row: nothing automatic; search the story for the key followed by s.
- **Fix.** A row for the -s form where it differs: a dots row for turcos, a pronunciation row for micros.

### 2.8 An accented word written from a row without the accent

- **What goes wrong.** A word that nothing spells as written is looked up with its accents folded, in the lexicon and then in the word fix-ups, so an accented word in another sense is written from a row written for the plain one. (The name role of such a row used to be lost through folding; the converter now looks names up by the folded key too, so “Céleste came in” is dotted as “Celeste came in” is.)
- **Example.** The collection alias vise → vice writes “His passport bore the visé of the American consul.” as ·Vie·I·See, vaɪs; right ·Vie·Eat·Zoo·Eight, ˈviːzeɪ. The lexicon's charge wrote chargé.
- **Found by.** The check `folded`, when a fix-up row wrote the word or set its dot; the decisions file, kind `folded`, when a lexicon word wrote it.
- **Fix.** A row keyed by the accented spelling, which is found before folding, in the story tier.

### 2.9 An English row inside another language

- **What goes wrong.** In a book whose `convert-languages` lists a language, a row written for an English word also writes that word inside an element in that language, with English sounds.
- **Example.** "Look Homeward, Angel" has `<span xml:lang="it">Celeste Aïda</span>`. With Italian converted, the collection's celeste row writes •·See·Utter·Low·Et·See·Tea, səˈlest; by its Italian sounds it is ·Cheer·Et·Low·Et·See·Tea·Et, tʃeˈleste. With German converted, “Was machen Sie hier?” writes machen from the Machen row of Lovecraft's tier, ·May·At·Key·Utter·No, where the German is ·May·Ah·Loch·Utter·No, ˈmɑːxən.
- **Found by.** The check `foreign`, which fails on a word of a converted language that the English lexicon or a wide-tier row wrote.
- **Fix.** A pronunciation row in the story tier, whose note gives its basis (5.3). When the same story also has the English word, ask the owner.

### 2.10 An initials row that is true of one person

- **What goes wrong.** An initials row writes its initial wherever the initial and a period come before its `name`, and that name is only the next word.
- **Example.** Cthulhu's `H` before `a` (H. A. Wilcox): “The letter was signed only with a large H. A man had left it at the door.” writes •·He, where the letter's name, •·Eight·Cheer, is right. Its `A` before `wilcox` writes ·At, for Anthony, which is wrong for “Mr. A. Wilcox, whose given name was Arthur”. The collection's `H` before `p` writes ·He in any “H. P.”.
- **Found by.** A wide row: the reach report. A story-tier row: nothing automatic; search the story for the initial, its period and the name.
- **Fix.** The story tier, except the author's own initials, which the front and back matter need in the book tier.

### 2.11 An abbreviation with more than one expansion

- **What goes wrong.** An alias or spellings row has no phrase, so it expands its key one way everywhere in its tier's files.
- **Example.** Cthulhu's aliases: co. → company (“He was born in Co. Galway in 1880.” is written ·Company; right County), acct → account (“John Smith, Chartered Acct.” is accountant), mtg → meeting (“The First Mtg. Bonds” is mortgage). A reading of LA as Louisiana with an empty phrase would be wrong for Los Angeles; Cthulhu's has the phrase “New Orleans, LA”.
- **Found by.** Nothing automatic in the story tier; the reach report for a wide row.
- **Fix.** A reading with the occurrence's phrase. A reading's key can be an abbreviation that spaCy splits (w. in “W. Longitude”), and it is merged only inside its phrase.

### 2.12 A wide-tier dots row that one book needs undone (handled by the converter)

- **Handled by the converter.** A dots row with `rules` gives its word back to the namer-dot rules in its tier ([docs/fixups.md](../../../docs/fixups.md#cancelling-a-row)). Without it, a collection-tier `breton` / `no` row and a book-tier `breton` / `yes` row gave “Ronald Breton” two dots, because a `yes` row sets its word's dot whatever is before it, and a names.tsv row does not override a dots row. Use `rules` for this, not `yes`.

## 3. Namer dots

### 3.1 A name with no dot

- **What goes wrong.** spaCy marks no entity, or puts two names in one entity, and no row makes the word a name.
- **Example.** Omnilingual 276, “Chamberlain shrugged.”: no dot, where the four other Chamberlains that stand alone have one. “Sometimes Sachiko dropped in” put the dot on Sometimes, and “Nuts, Sid” on Nuts. “the Space Force officers”, “the Standard Ebooks edition”, “the Internet Archive” and “Project Gutenberg” had none. In “Intelligence School and Criminal Investigation School” spaCy marks one entity, so Criminal had none.
- **Found by.** The decisions file, kinds `no-dot-nnp` (Chamberlain), `no-dot-mid` and `no-dot-inside`. `uv run python -m qslex.books --check --second-readings <book>` lists the dots that the transformer model's entities would change; most of those are its mistakes, but it gave Chamberlain its dot. Compare a word's dotted and undotted occurrences.
- **Fix.** A `yes` dots row with the phrase; a `no` row on a word that took the name's dot. A names.tsv row in the story tier for a name spaCy misses more than once (Sid, Wilhelm, Auckland).

### 3.2 A dot on a word that is not a name

- **What goes wrong.** spaCy marks an entity where there is no name: a capitalized word at the start of a sentence, an interjection, an element, a capitalized style or period word.
- **Example.** Omnilingual: “Braziers, made of”, “Photographs, and photostats”, the interjection Ach, Helium's and Carbon-14. Cthulhu: “Runic inscriptions”, “Titan blocks”, “lovely Colonial houses”. Without dots rows, 43 of the 479 dots of Omnilingual and 70 of the 371 of Cthulhu differ from the audited text.
- **Found by.** The decisions file, kind `dot-entity`. Its evidence gives the label and says “first in its sentence” or “also a common word”.
- **Fix.** A `no` dots row with the phrase. A phrase copied from the start of a sentence begins with a small letter, which also matches the capital, unless its first word is capitalized wherever it stands.

### 3.3 A title of a work

- **What goes wrong.** spaCy marks a title as an entity, so its first word takes the dot, and a name inside it loses its own. The owner's ruling ([books/README.md](../../../books/README.md#conventions)): a title of a work (a book, story, painting, film, periodical or legal text) takes no dot for being a title, and only the actual names in it are dotted, as in running text. So “The Wizard of ·Oz”, “·Frazer’s Golden Bough”, “Witch-Cult in ·Western Europe”, “·Atlantis and the Lost ·Lemuria” and the “·Sydney Bulletin”; and no dot in “Astounding Science Fiction”, *Short Fiction*, “Omnilingual”, the Necronomicon, La Rivolta or ‘Man Sawing Wood’. The Manual's only rule is “Where a Name will not be easily recognized without special indication, a preceding name-dot is used”, and the source's italics and quotation marks already mark a title.
- **Example.** spaCy wrote The ·Wizard of Oz, ‘·Man Sawing Wood’, The ·Sacred Grove, ·La Rivolta, ·Astounding Science Fiction, ·Quarterly Archaeological Review, ·Sexy Stories and ·Short Fiction, and dotted Universal in “CC0 1.0 Universal Public Domain Dedication”. Cthulhu's former row `western` / “in Western Europe” / `no` took the dot off the place inside Miss Murray's title, written for an earlier ruling.
- **Found by.** The decisions file, kind `dot-entity` with a WORK_OF_ART or ORG entity, and `no-dot-inside` for a name inside one. Search the source for the titles Standard Ebooks marks (`rg -n 'se:name\.' <upstream file>`) and for quoted titles.
- **Fix.** A `no` row on the title's first dotted word, with the title as its phrase; a `yes` row on a name inside it (`oz` / “The Wizard of Oz”). Then read the word after each `no` row (2.4). A pronunciation row for a word of a title gets the word's own tag, not `NP0` (rivolta NN1).

### 3.4 A period of time or a capitalized common noun

- **What goes wrong.** spaCy dots a period or a capitalized common noun. By the owner's rulings a period of time takes no dot (the Fifties, the Stone Age, the Dark Ages, Seventeenth Century), and a capitalized common noun is not a name (the University, the Museum): the test is whether the word is an actual name, not whether it is capitalized. Places, organizations and ships are names (Hyde Park, College Street, Space Force, the Royal Society, Standard Ebooks, the Alert), with one dot, on the first word.
- **Example.** Omnilingual 72, “back in the Fifties”: dotted as a place (GPE). “Dark Ages” was dotted in one of its two occurrences. spaCy dotted four of the five capitalized Universities of Omnilingual, the Martian building. Cthulhu 120, “the Museum in College Street”: spaCy made one entity of it, with the dot on Museum and none on College Street.
- **Found by.** The decisions file, kinds `dot-entity` and `no-dot-inside`.
- **Fix.** A `no` row with the phrase, and a `yes` row for a name inside the same entity (`college` / “Museum in College Street”). An empty-phrase story-tier row only when every capitalized occurrence in the story is the common noun (Omnilingual's `university` / “the University” covers all five).

### 3.5 Titles before and after a name (compound titles handled by the converter)

- **What goes wrong.** A title before a name is the first word of the name and takes its one dot (Inspector in “Inspector John R. Legrasse”, Second in “Second Mate Johansen”, Miss in “Miss Mars, 1996”); a title after a name takes none.
- **Handled by the converter.** A compound title (second mate, police inspector, lieutenant colonel, and those of titles.tsv) has one dot, on its first word, when a name follows: ·Second Mate Johansen, ·Police Inspector Cassidy. A title with no name after it has none (“The Lieutenant Colonel was absent”), and a title that is also an adjective takes none before a place (“Major ·London banks failed”).
- **Example still made.** The converter's list (`TITLES` in `src/qslex/latin2qs.py`) has no major, sergeant or general alone, so Piper's book tier has a titles.tsv row for major; it is there and not in the collection tier because major is also an adjective. Ph. D. after “Anthony Lattimer” and “Professor Emeritus” after a name took spaCy's dot. “Miss Mars, 1996” is right as written: its `dot-title` row puts the dot on Miss because spaCy tags Mars NNP.
- **Found by.** The decisions file, kinds `title` (`wide`) and `dot-title`.
- **Fix.** A titles.tsv row in the narrowest tier for a rank that is in neither list; a `no` row for a title after a name.

### 3.6 Nationality and people words

- **What goes wrong.** A nationality or a people's name takes no dot (“degenerate Eskimos”), but the first word of a name does (the ·Hittite Empire), and a discipline named after a place takes none (Egyptology). spaCy's label decides today: Martian labeled NORP has no dot, and the same word labeled GPE has one.
- **Example.** The collection's breton row (2.1) leaves “Captain Brunot was a Breton” dotted by spaCy. “Cretan Linear B script” was dotted on Cretan; right ·Linear B.
- **Found by.** The decisions file: `dot-entity` with a GPE or ORG label on a nationality word; `no-dot-norp` rows confirm the convention and show where a name begins with such a word.
- **Fix.** A `no` row with the phrase. An empty phrase only in the story tier, after reading every occurrence (2.3, 2.4).

### 3.7 God in an epithet (handled by the converter inside a sentence)

- **Handled by the converter.** Capitalized God takes the dot, and inside a capitalized epithet of a being the epithet's first word takes it instead: “Dagon, the ·Fish-God” (once written Fish-·God), “Fasif, ·Great God of Khift”, where the epithet begins inside a sentence.
- **Example still made.** At the start of a sentence or a quotation the converter cannot tell an epithet from a capital that only begins the sentence: “God of the sea and brother of Jupiter, Neptune ruled the waters.” is written ·God; right no dot. In “the Unknown God of the Dead” spaCy dots Dead.
- **Found by.** The decisions file, kind `name` flagged `wide` (the collection's names.tsv `god`) and `dot-entity` for Dead. The reach report finds 52 Gods in 17 of Lovecraft's unbuilt stories.
- **Fix.** Dots rows with the phrase.

### 3.8 Capitalized words and pronouns for a being (open question)

- **What goes wrong.** The conventions dot Thing, Old Ones, and They, Their, Them, His and It when they refer to such beings, at the start of a sentence too, and not when the capital only begins the sentence (“They were Donovan, Guerrera and Angstrom”). The owner has since said this is undecided; it is dotted today by an earlier decision. spaCy dots none of them.
- **Example.** Cthulhu has 36 `yes` rows for them: “and They had had great cities”, “Cthulhu from His tomb”, “when It lumbered”. About 30 of the story's 46 missing dots, before its rows, were these words.
- **Found by.** The decisions file, kind `no-dot-mid`, inside a sentence. At the start of a sentence: nothing automatic (8.3).
- **Fix.** A `yes` row with the phrase, as Cthulhu's tier has, and each one listed for the owner.

### 3.9 Named events and the other open questions

- **What goes wrong.** The conventions do not say whether a named event takes a dot, and the owner has not decided. spaCy labels “the Thirty Days’ War” a DATE and gives it none.
- **Example.** Omnilingual 76: Omnilingual's tier dots it with `thirty` / “Thirty Days’ War” / `yes`; "The Edge of the Knife" has it four more times.
- **Found by.** The decisions file, kind `no-dot-nnp`.
- **Fix.** Follow the current practice (the dot) and list it for the owner. The other open questions are in [SKILL.md](SKILL.md#9-put-the-open-questions-to-the-owner).

### 3.10 A dots phrase matching a capital that only begins a sentence (handled by the converter)

- **Handled by the converter.** A dots phrase is matched in the case its row writes, except its first letter. Before, Lovecraft's `great` / “Great Old Ones” / `yes` dotted “Great old ones they were, the elms of that avenue.”, and `old` / “Old Ones” dotted “Old ones and young ones alike crowded to the fair.”; neither is dotted now. Write a dots phrase with the capitals of the name.

### 3.11 A name directly after another name (handled by the converter for a title)

- **Handled by the converter.** A title after a name that ends there begins a name of its own: “At Princeton Dr. Tobey lectured” is written ·Princeton ·Dr. Tobey (once ·Princeton Dr. Tobey).
- **Example still made.** Any other capitalized name word directly after a name continues it and takes no dot, and “Alfred Lord Tennyson”, written with no comma, gets two dots by the title rule. A dots row decides these.
- **Found by.** The decisions file, kind `no-dot-inside` or `dot-title`.

## 4. Initialisms, initials and abbreviations

### 4.1 An initialism not written by the convention

- **What goes wrong.** By the convention, an initialism that Standard Ebooks marks `z3998:initialism` is written as the first Quikscript letter of each word it stands for, with the source's periods, no added spaces and one namer dot, which only a fix-up row can give. The converter writes the letters' names.
- **Example.** The collection alias p.m. → pm, written for the time of day, writes `<abbr epub:type="z3998:initialism">P.M.</abbr>` (Prime Minister) as •·Pea·Eat·Et·May; right •·Pea.·May. The 66 unbuilt stories have 152 initialisms, every one written as letter names with no row.
- **Handled by the converter.** The one dot: an initialism written with periods (U.N., H.P.) and a capital token with a period after each letter that a spellings row writes (C.O.) take one dot, on the first letter, so the old dots rows for C.O. are no longer needed.
- **Found by.** The check `initialism`.
- **Fix.** A story-tier spellings row with the letters and periods: `c.o.` ·Key.·Ox. (commanding officer), `a.a.s.` ·Utter.·Ah.·See., `n.z.` ·No.·Zoo. A key matches every case, so where a story has the initialism P.M. and the time p.m., the story's spellings row keyed `p.m.` replaces the alias there, and each time of day gets a reading with its phrase and the headword pm. f.s. is written fps on purpose (6.5).

### 4.2 A given-name initial with no row

- **What goes wrong.** By the convention, a given-name initial is written as the first Quikscript letter of the name it stands for, and a name has one dot. With no row, the converter writes each initial as the letter's name with a dot of its own, with no mark, and only A, I and O get a decisions-file row.
- **Example.** “H. A. Wilcox” with no rows is •·Eight·Cheer. •·Eight., two letter names with a dot each; Henry Anthony Wilcox, with Cthulhu's rows, is •·He. ·At. H. P. Lovecraft is Howard Phillips, ·He and ·Fee; John R. Legrasse is John Raymond, ·Roe; W. Scott-Eliott is William, ·Way.
- **Found by.** Nothing automatic (8.2).
- **Fix.** An initials row for each initial, in the story tier; the author's own initials in the book tier. Find what the initial stands for and say in the note where. Where the story never gives the name, the note says so; where the letter's sound is uncertain, as for C or G, ask the owner. “Joseph D. Galvez” got ·Day, because every given name spelled with D begins with ·Day.

### 4.3 A second dot after an initial (handled by the converter)

- **Handled by the converter.** A letter after an initial that a row writes continues its name: “The photographs were by H. P. Robinson of Leamington.” is •·He. ·Pea·Eat. (once •·He. •·Pea·Eat.). An initials row does not write a letter of an initialism written with periods, so “a 40 H.P. engine” is •·Eight·Cheer.·Pea·Eat.

### 4.4 An abbreviation at the end of a sentence (handled by the converter where Standard Ebooks marks it)

- **Handled by the converter.** A word inside an element with `class="eoc"` keeps a period after its spelling: “at ten p.m. The house was dark.” is ·Pea·Eat·Et·May. followed by the next sentence.
- **Example still made.** A key that ends in a period merges a clipped word at the end of a sentence that is not marked eoc: the collection alias prof. → professor writes “That is exactly what I told the prof.” as ·Pea·Roe·Utter·Fee·Et·See·Utter·Roe, with no full stop; right ·Pea·Roe·Ox·Fee., the lexicon's prof and the period.
- **Found by.** Nothing automatic; search the story for each key with a period that ends a sentence.
- **Fix.** Key a row without its period when the period can end the sentence and the converter keeps it (Cthulhu's `acct`), and don't key one with a period when the word without it is a lexicon word said another way (prof, capt).

### 4.5 An abbreviation written with a hair space

- **What goes wrong.** Standard Ebooks writes some abbreviations with a hair space (“Ph. D.”). A key that merges the two parts replaces the hair space, and the build fails on replaced input.
- **Example.** Omnilingual 267, “Anthony Lattimer, Ph. D.”.
- **Found by.** The build (“replaced input”).
- **Fix.** A row for each part: Omnilingual's spellings row `ph.` ·Pea·Eat·Eight·Cheer, the lexicon's letter d, and a dots row `d` / “Ph. D.” / `no`.

### 4.6 Post Office abbreviations and street abbreviations

- **What goes wrong.** By the convention, a Post Office abbreviation that Standard Ebooks marks `z3998:place` is written as the place's name. The lexicon reads St. as Saint.
- **Example.** Cthulhu: LA in “121 Bienville St., New Orleans, LA” is the reading `la` / “New Orleans, LA” / louisiana, and RI is a spellings row (·Roe·Owe·Day ·I·Low·No·Day), because a pronunciation row for Rhode Island would keep the vowel the lexicon's -land rule drops. St. in “7 Thomas St.” is a reading to street, whose phrase also matched “Thomas St. John” (2.5).
- **Found by.** The build (✢) for LA and RI; nothing automatic for St.
- **Fix.** Readings with phrases long enough for one place.

## 5. Pronunciation rows

### 5.1 A part of the word spelled another way than the lexicon spells it

- **What goes wrong.** The build spells a pronunciation row with the lexicon's rules, and some rules read the Latin spelling or are turned off for a lexicon word by `src/qslex/data/rule-words.tsv`, which fix-ups cannot change. So a fix-up word can be spelled unlike the lexicon word it is made from.
- **Example.** beryllo, bəˈrɪləʊ, was written ·Bay·It·Roe·It·Low·Owe by the be- prefix rule, which rule-words.tsv turns off for beryllium (·Bay·Utter·Roe·It·Low·It·Utter·May); right ·Bay·Utter·Roe·It·Low·Owe, which the IPA ˌbəˈrɪləʊ gives. atmosphered, ˈætməsfɪəRd, was written ·…·Fee·It·Utter·Roe·Day where atmosphere has ·Fee·Eat·Utter·Roe; ˈætməsˌfɪəRd gives it. angell, ˈeɪndʒəl, is ·Eight·No·Jay·Utter·Low, because the rule that drops the vowel of a final -el reads the spelling, while the lexicon's angel is ·Eight·No·Jay·Low; it is now an alias to angel. gamogenetic, ˌɡæməʊdʒəˈnetɪk, spelled its -genetic ·Jay·Utter·No·Et·Tea·It·Key against the lexicon's genetic, dʒɪˈnetɪk, ·Jay·It·No·Et·Tea·It·Key.
- **Found by.** The check `homophone` when the row has the sounds of a lexicon word (angell); the check `note-lexicon` when the note cites the lexicon word with its IPA; the reach report's advice after the books, which lists the rows that spell a part of their word another way than the lexicon spells it (it found gamogenetic). Read the letters of every new pronunciation row against the word its note names.
- **Fix.** The lexicon's IPA for the shared part; an alias to the lexicon word when the sounds are the same; a spellings row with the right letters when a rule cannot be avoided (Cthulhu's channing, whose -ing a pronunciation row would lose).

### 5.2 A compound that differs from the lexicon's entry

- **What goes wrong.** When the source writes a compound with an accent or without the lexicon's hyphen, its parts are spelled by rows of their own, which can differ from the lexicon's spelling of the compound.
- **Example.** Omnilingual 24, “the first Crò-Magnon cave-artist”: the rows crò and magnon, ˈmæɡnən, wrote ·Key·Roe·Owe-·May·At·Gay·No·Utter·No; the lexicon's Cro-Magnon, krəʊˈmænjən, is ·Key·Roe·Owe-·May·At·No·Ye·Utter·No. The collection now has the alias crò-magnon → cro-magnon. Standard Ebooks writes jackhammer, planetwide and relight where Project Gutenberg has jack-hammer, planet-wide and re-light, so rows written for another edition need checking against Standard Ebooks' text.
- **Found by.** Nothing automatic; compare the letters with the lexicon's compound.
- **Fix.** An alias to the lexicon's entry. A compound the lexicon has only with a hyphen or a space is spelled from its parts as the lexicon spells them (jackhammer from jack and hammer; spraygun from spray-gun).

### 5.3 A word or name of another language whose basis is not stated

- **What goes wrong.** How far a foreign name follows its own language's sounds is unsettled, and no check enforces either way. `books/README.md` writes a word of another language as English speakers say it, and by its own language's sounds where English speakers have no settled way of saying it. A row whose note does not say which basis it follows cannot be checked.
- **Example.** johansen, jəʊˈhænsən, ·Ye·Owe·He·At·No·See·Utter·No, has the Norwegian j where English speakers say dʒəʊˈhænsən, ·Jay·Owe·…; its note says the owner chose it. friedrich, ˈfriːdrɪx, ends ·Loch where most English readers say ˈfriːdrɪk, ·Key, and the lexicon is split (koch kɒx and wilhelm ˈvɪlhelm, against munich ˈmjuːnɪk and reich raɪk). selim, səˈliːm, ·See·Utter·Low·Eat·May, and gicquel, ʒɪˈkel, reduce vowels that Turkish and French say in full (seˈliːm, ·See·Et·Low·Eat·May; ʒiːˈkel, ·J’ai·Eat·Key·Et·Low), and their notes, "Turkish, stressed on the second syllable" and "French (Breton)", do not say which basis they follow. klaproth, ˈklæprəʊt, has ·At for the German long a, ·Ah, and its note, "German; th is t", says nothing of its vowels.
- **Found by.** Nothing automatic. The check `foreign` only requires a story-tier row for a word Standard Ebooks tags with a converted language, and most names are not tagged.
- **Fix.** The note says the basis, English usage with its source or the language's sounds with the source of the IPA, and the row is listed for the owner when unsure. The precedents the rows follow:
  - German ch is ·Loch, as the lexicon spells Koch kɒx (ach, Friedrich); German W is ·Vie, as in the lexicon's Wagner and Wilhelm (Wincklemann); German J is ·Ye (Johannes); German th is t (Klaproth).
  - A French nasal vowel is `ɒn`, as the lexicon spells restaurant ˈrestərɒnt and Rouen ˈruːɒn (Laurent).
  - A word with no settled English pronunciation is written by its language's sounds with the vowels of [hepburn.md](hepburn.md): the Spanish soroche is ·See·Owe·Roe·Owe·Cheer·Et, and the Italian La Rivolta is ·Low·Ah ·Roe·Eat·Vie·Ox·Low·Tea·Ah. Where English has a settled way, it follows English: the Greenlandic angekok has the ·Gay that English says after its ng.
  - Japanese names follow [hepburn.md](hepburn.md): every vowel written in full, and ts as ·Tea·See.
  - Where a word has more than one romanization, the spelling follows the source's (Beijing with ·Bay, Peking with ·Pea).
  - -men in a compound is said as in workmen and foremen (pickmen, spademen, basketmen).
  - In “sounds like -ng or -ch or -sh”, each letter pair stands for one sound and is written as the one letter for it (·-ing, ·Cheer, ·She), with story-tier rows for ng and ch.

### 5.4 A pronunciation the lexicon does not offer

- **What goes wrong.** The lexicon has one pronunciation where the text needs another, often British where the reader is American. No row can add a pronunciation to a word the lexicon spells: a pronunciation row for it is an error.
- **Example.** Omnilingual 126, “A child's primer, maybe”: written ·Pea·Roe·I·May·Utter·Roe, ˈpraɪməR, the British word; an American reader says ˈprɪməR, ·Pea·Roe·It·May·Utter·Roe. Cthulhu's tulane, tjuːˈleɪn, follows the lexicon's British yod, ·Tea·Ye·Ooze·Low·Eight·No, where Americans and the university say tuːˈleɪn.
- **Found by.** Nothing automatic.
- **Fix.** A question for the owner, in IPA.

### 5.5 Two spellings taken for variants

- **What goes wrong.** Two spellings of a word in the source are taken to be one word said one way.
- **Example.** “again” is one word said two ways, but the two spellings of “reprocessing” had different vowels, and the first had the vowel of procession.
- **Found by.** Nothing automatic.
- **Fix.** Read each spelling's sentence and give each its own IPA.

## 6. Notes and exceptions

### 6.1 A note cites a lexicon word that is not there

- **Example.** The note of audiovisual cited “the lexicon's audio-visual”; the lexicon has audio-, audio and audio-lingual only. The note of antiphonal said it was stressed “as antiphony is”; the lexicon has no antiphony.
- **Found by.** The check `note-lexicon`, when the note cites the lexicon in one of the forms it reads (SKILL.md, "Rules for every row").
- **Fix.** Correct the note, and cite in those forms.

### 6.2 A note says the row agrees with a lexicon word, and the letters differ

- **Example.** beryllo was “stressed as beryllium”, and angell “said as angel, as the lexicon has it”, and each was spelled unlike that word (5.1).
- **Found by.** The check `homophone`, for the same sounds; the reach report's advice; otherwise the reviewer, by spelling both.
- **Fix.** Correct the row, or the note.

### 6.3 A note claims more than was searched

- **Example.** The collection's mate row said that every mate in the collection is the English word, about stories nobody had read. The exception now in its place says what the reach report found: three, with their sentences.
- **Found by.** Nothing automatic; the reviewer reads every "every", "always" and "only".
- **Fix.** Say what was searched.

### 6.4 A note that states a wrong fact or does not follow the prose rules

- **Example.** Omnilingual's `journal` row said “one of the words Martha offers”; Penrose says it (line 313). Nine dots rows of the collection tier said their nationality word was one “which the converter does not dot”, when spaCy dots it and the row is what takes the dot away. The note of the collection's breton row gives “BRET-n” and that of Cthulhu's tulane “too-LANE”, respellings that `AGENTS.md` forbids.
- **Found by.** Nothing automatic.
- **Fix.** Correct the note: the fact, and the pronunciation in IPA.

### 6.5 A deliberate departure not recorded as one

- **Example.** f.s., marked `z3998:initialism` in Omnilingual 134, is written ·Fee·Pea·See, the modern fps, and not ·Fee.·See. with a dot as the initialism convention gives. The owner chose it as a modernization; an audit that read the row against the convention classed it as wrong.
- **Found by.** The check `initialism`, which fails until an exception records it.
- **Fix.** An exceptions.tsv row in the tier the report names, whose reason says which convention the row departs from and why, as Omnilingual's says for f.s.

### 6.6 An exception that is not a deliberate departure

- **What goes wrong.** An exception written to make the build pass waives a mistake that the check found, and nothing reports it again. None of the exceptions in the tiers today is of this kind.
- **Found by.** Nothing automatic; the reviewer reads every reason.
- **Fix.** Remove the exception and fix the row. When the check itself looks wrong for the case, ask the owner.

## 7. The source

### 7.1 A word Standard Ebooks did not tag with its language

- **What goes wrong.** An untagged word of another language comes out ✢. A `[[language]]` table marks it, and it then marks every whole-word occurrence in the file, including one where the same letters are an English word or a name.
- **Example.** Kukan, the Martian name of the city, is in plain text five times in Omnilingual, and one of its five Mastharnorvods is untagged.
- **Found by.** The build (✢) for the untagged word. Nothing automatic for a listed word that is English somewhere: search the file for each listed word.
- **Fix.** A `[[language]]` table, then read every place it marks.

### 7.2 A ’ written as nothing

- **What goes wrong.** A ’ that spaCy tags as a possessive and that closes no ‘ in its paragraph is dropped, which is right for a plural possessive and wrong for a closing quotation mark whose ‘ is in an earlier paragraph.
- **Example.** The eight dropped in Omnilingual (“each others’ specialties”) are all plural possessives.
- **Found by.** The decisions file, kind `apostrophe`.

## 8. What no automatic signal finds

Nothing fails and no decisions row shows these. Each needs a search and a reading.

### 8.1 A reading of that that every model shares

Omnilingual 111, “That was the first time [that] had come out in just so many words”: tagged WDT and written ·They·Tea; right ·They·At·Tea, the subject of “had come out”. Every model and the parse read it as a relative. "The Dunwich Horror" 166, “something … that one could not see, but [that] had all the vicious malevolence”: written ·They·At·Tea; right ·They·Tea, the second of two relatives. Read every `tag` row of that by its letter names (1.1).

### 8.2 Initials in names

An initial with no row is written as the letter's name (4.2). Standard Ebooks marks most of them, `<abbr epub:type="z3998:given-name">H. A.</abbr> Wilcox`, and not all (“N. Dzhoubinsky” in "Operation R.S.V.P." is plain text). Search for both: `rg -n 'z3998:given-name' <upstream file>` and `rg -n -o '\b[A-Z]\. [A-Z][a-z]+' <upstream file>`.

### 8.3 Capitalized words for a being at the start of a sentence

A capitalized word for a being that begins a sentence has no decisions row (3.8). In a story with such beings, list the capitalized pronouns, `rg -n -o -w 'They|Them|Their|His|Him|It|Its|Thing|Things|Ones' <upstream file>`, and read each one that begins a sentence against what it refers to. "The Dunwich Horror" has about 20.

### 8.4 Story-tier rows with an empty or short phrase

A story-tier dots row has no decisions row, and a story-tier word row has none either (2.3, 2.4, 2.5, 2.10, 2.11). For each, search the story for its word or phrase in any case, and read every occurrence.

### 8.5 The words of a note

`note-lexicon` reads only a note's citations of the lexicon. A note's other claims, its stated basis and its prose are read by the reviewer (5.3, 6.3, 6.4).

### 8.6 A pronunciation the lexicon does not offer

5.4: notice it while reading, and ask the owner.

### 8.7 The §III signs of can, will and do

The §III layer writes can, will and do as their signs whatever their sense: “a can of beans” is ·Key, and “made his will” is ·Low. The census found no wrong do among 34, and the conventions say nothing about the nouns. List a noun can or will for the owner.

### 8.8 A namer dot that the models agree on

The transformer model's entities disagree with the converter's in 15 to 25 places a story, and with the current rows 32 of the 42 dots it would change in the two books are worse. Its disagreements (`--second-readings`) are places to look, not answers; read the dot rows of the decisions file (3.1, 3.2).

## 9. Measured rates

From the census of the two built stories, which read every decision, and from "Naudsonce" and "The Dunwich Horror", converted with the collection and book tiers and never proofread.

- **that.** 15 of the 322 that a tag decided in the two stories were wrong, 4.7%: 9 of 142 tagged IN, 3 of 57 tagged WDT, 3 of 121 tagged DT. In the two unproofread stories at least 31 of 408 were wrong, 7.6% or more. Read every one.
- **Other heteronyms.** 2 of 142 wrong (1.4%). The article a, 0 of 641, and the words whose other spelling is a name or a letter (who, us, sat, sun), 0 of 97; the decisions file leaves the article out.
- **The doubtful-word check.** In the two unproofread stories the transformer model's disagreement covered 32 of the 35 wrong words that a tag decided (91%), and 32 of the 39 words it flagged were wrong (82%). On the built stories it covered 15 of 17 (88%). The parse reading covered 21 of the 35, among them the two Col’ that the transformer model missed. Together they covered 34 of 35.
- **What the check does not flag.** In a random sample of 200 occurrences that no signal flagged, 1 was wrong (0.5%), so about 3 errors are expected among the 564 unflagged occurrences of the two stories. That is why every `tag` row is read.
- **Namer dots.** Without dots rows, spaCy's dots differ from the audited text in 43 of 479 places in Omnilingual (9%) and 70 of 371 in Cthulhu (19%); about 30 of Cthulhu's 46 missing dots were the capitalized pronouns of the Old Ones. After the hand audit, 1 of 688 dots that rest on spaCy alone was wrong (Chamberlain).
- **Wide-tier rules.** In the census, rules of the two wide tiers with no phrase decided 212 words in Omnilingual (114 rules) and 222 in Cthulhu (104 rules). The audits found 23 such rows that would have written later stories wrongly.
- **The unbuilt stories.** The checks found 152 initialisms not written by the convention, 44 words folded to lexicon words (chargé written as charge), and, with every tagged language converted, 33 words of other languages written from the English lexicon in 14 stories.
