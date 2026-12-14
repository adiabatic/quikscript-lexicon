# A Hepburn-style romanization of Japanese in Quikscript

This scheme writes Japanese names in Senior Quikscript the way Hepburn writes them in Latin letters. Each kana has one fixed spelling, and every spelling uses only existing Quikscript letters. The scheme adds no letters, diacritics, ligatures or marks. The only extra character is the namer dot, which Quikscript already puts before names. An English reader of Quikscript should be able to say the result about as well as an English reader can say Hepburn.

The scheme was made to spell three names in H. Beam Piper’s “Omnilingual”: Sachiko Koremitsu, and Sachi, her short name. Their pronunciation rows are in `books/h-beam-piper_short-fiction/fixups/omnilingual/pronunciations.tsv`. The evidence comes from this repository (its IPA mapping, its rules and its ReadLex-based lexicon), from the transcription of the Quikscript Manual in the abbots-morton-spaceport repository, and from the Senior font, `data/abbots-morton-spaceport/AbbotsMortonSpaceportSansSenior-Regular.woff2`, shaped with HarfBuzz.

## The three names

| Name      | Senior letters                       | Code points                                                    | PUA         | IPA              |
| --------- | ------------------------------------ | -------------------------------------------------------------- | ----------- | ---------------- |
| Koremitsu | ·Key·Owe·Roe·Et·May·Eat·Tea·See·Ooze | U+E654 U+E67C U+E668 U+E672 U+E665 U+E671 U+E652 U+E65A U+E67E | `` | `ˌkəʊreˈmiːtsuː` |
| Sachiko   | ·See·Ah·Cheer·Eat·Key·Owe            | U+E65A U+E676 U+E65E U+E671 U+E654 U+E67C                      | ``    | `sɑːˈtʃiːkəʊ`    |
| Sachi     | ·See·Ah·Cheer·Eat                    | U+E65A U+E676 U+E65E U+E671                                    | ``      | `ˈsɑːtʃiː`       |
| Sachiko’s | ·See·Ah·Cheer·Eat·Key·Owe·Zoo        | U+E65A U+E676 U+E65E U+E671 U+E654 U+E67C U+E65B               | ``   | `sɑːˈtʃiːkəʊz`   |

Each IPA string is a pronunciation row with the tag NP0, which the build spells by the lexicon’s own mapping and rules ([`docs/fixups.md`](../../../docs/fixups.md#pronunciationstsv)). Each produces exactly the letters in its row. To spell another name by this scheme, write its IPA by the table below and add a pronunciation row; don’t type the letters.

In running text, each name takes the namer dot, U+00B7, as the converter already does for the story’s other names. A name gets one dot before its first word and none after it, so “Sachiko Koremitsu” is `· `, as “Martha Dane” is ·Martha Dane. Koremitsu, Sachi or Sachiko’s standing alone gets its own dot. The possessive is ·Zoo with no apostrophe, as in the converter’s Martha’s and the Manual’s “Mr Jones’s” (··May·Roe ·Jay·Owe·No·Zoo·Zoo).

The Senior font joins the names like this (`~b~` is a baseline join, `~x~` an x-height join and `|` no join):

- Koremitsu: `·Key | ·Owe ~x~ ·Roe | ·Et ~b~ ·May | ·Eat | ·Tea | ·See ~b~ ·Ooze`
- Sachiko: `·See | ·Ah ~x~ ·Cheer ~b~ ·Eat | ·Key | ·Owe`
- Sachi: `·See | ·Ah ~x~ ·Cheer ~b~ ·Eat`

## The table

| Hepburn                                              | Quikscript                                                             | Example                                                  |
| ---------------------------------------------------- | ---------------------------------------------------------------------- | -------------------------------------------------------- |
| a                                                    | ·Ah                                                                    | Sachi ·See·Ah·Cheer·Eat                                  |
| i                                                    | ·Eat                                                                   | Sachiko ·See·Ah·Cheer·Eat·Key·Owe                        |
| u                                                    | ·Ooze                                                                  | Koremitsu …·Tea·See·Ooze                                 |
| e                                                    | ·Et                                                                    | Koremitsu ·Key·Owe·Roe·Et…                               |
| o                                                    | ·Owe                                                                   | Sachiko …·Key·Owe                                        |
| ei                                                   | ·Eight                                                                 | Keiko ·Key·Eight·Key·Owe                                 |
| ā, ii, ū, ē, ō (long vowels)                         | the vowel letter twice: ·Ah·Ah, ·Eat·Eat, ·Ooze·Ooze, ·Et·Et, ·Owe·Owe | Yūko ·Ye·Ooze·Ooze·Key·Owe                               |
| k g s z t d n h b p m r w y                          | ·Key ·Gay ·See ·Zoo ·Tea ·Day ·No ·He ·Bay ·Pea ·May ·Roe ·Way ·Ye     |                                                          |
| shi; sha, shu, sho                                   | ·She·Eat; ·She + vowel                                                 |                                                          |
| chi; cha, chu, cho                                   | ·Cheer·Eat; ·Cheer + vowel                                             | Sachi ·See·Ah·Cheer·Eat                                  |
| tsu                                                  | ·Tea·See·Ooze                                                          | Koremitsu …·May·Eat·Tea·See·Ooze                         |
| fu                                                   | ·Fee·Ooze                                                              |                                                          |
| ji (じ and ぢ); ja, ju, jo                           | ·Jay·Eat; ·Jay + vowel                                                 |                                                          |
| zu (ず and づ)                                       | ·Zoo·Ooze                                                              |                                                          |
| kya, kyu, kyo, and gy-, ny-, hy-, by-, py-, my-, ry- | consonant + ·Ye + vowel                                                | Kyoto (lexicon) ·Key·Ye·Owe·Tea·Owe                      |
| wa; o (を)                                           | ·Way·Ah; ·Owe                                                          |                                                          |
| n (ん)                                               | ·No, but ·May before p, b and m                                        | Shimbashi ·She·Eat·May·Bay·Ah·She·Eat                    |
| n’ (ん before a vowel or y)                          | ·No followed by an apostrophe                                          | Shin’ichi ·She·Eat·No’·Eat·Cheer·Eat                     |
| kk, pp, ss, tt (geminates)                           | the consonant letter twice                                             | Nippon ·No·Eat·Pea·Pea·Owe·No; kitte ·Key·Eat·Tea·Tea·Et |
| tch, ssh, tts                                        | ·Tea·Cheer, ·She·She, ·Tea·Tea·See                                     | matcha ·May·Ah·Tea·Cheer·Ah                              |

A vowel that Japanese devoices, such as the final u of Koremitsu, is still written, as Hepburn writes it.

## Why these letters

### Vowels

Japanese does not reduce unstressed vowels the way English does, so each Japanese vowel has one letter wherever it falls, as in Hepburn. The lexicon’s Japanese words are anglicized: ReadLex gives stressed vowels full letters and reduces most of the others. The table follows that precedent where it matches the Japanese sound and leaves it where it doesn’t.

- **a is ·Ah.** The lexicon writes the stressed a of karate, sake, tsunami, origami, mikado, Osaka and Yokohama with ·Ah, and the Manual spells Panama with a final ·Ah. Against this, the lexicon has ·At in samurai, kamikaze, yakuza and Yamaha, and ·Utter where ReadLex reduces an unstressed a (the end of Osaka and Hiroshima). ·At would suggest the anglicized “Satchy”.
- **i is ·Eat.** Japanese i is a tense [i] in every position, and ·It is the lax vowel of “it”. The lexicon writes ·Eat only for a stressed i (bushido `bʊˈʃiːdəʊ`) and ·It elsewhere: kimono, Hiroshima, mikado, origami, and ju-jitsu `ˌdʒuː-ˈdʒɪtsuː`, whose ·Jay·It·Tea·See·Ooze is the nearest shape in the lexicon to -mitsu. Most final i’s in the lexicon are ·It (207 of the 234 rows whose Latin ends in -i and whose spelling ends in ·It or ·Eat), including sake, karate, origami, obi, emoji and Nazi. ReadLex writes these with happY `i`, and the Manual writes the unstressed terminal -y with ·It and keeps ·Eat “for distinction where the terminal is stressed” ([§ Terminal -y][y]). That rule names -y, -ey, -ie, -e, -ily and -ity, not -i, and the lexicon’s `terminal-y` rule does not match a final -i. The lexicon also has unstressed final ·Eat in kiwi, rani, Hawaii and litchi, and litchi `ˈlaɪtʃiː` ends ·Cheer·Eat, as Sachi does. Writing ·Eat everywhere keeps Sachi a visible prefix of Sachiko. A reader might take the final ·Eat of Sachi as a stressed syllable; Japanese has no stress, so that reading does no harm. If Read’s terminal convention is preferred for a final i, Sachi is ·See·Ah·Cheer·It, from `ˈsɑːtʃi` (checked with the pipeline).
- **u is ·Ooze.** The lexicon has ·Ooze in tsunami, satsuma, ju-jitsu, judo and tofu, and the Manual writes the weak u of visual with ·Ooze. Against this, the lexicon has ·Foot for the unstressed u of samurai, bushido and yakuza.
- **e is ·Et.** Japanese e is a mid front vowel with no glide. ReadLex writes the vowel of “et” with the same symbol, [e], while ·Eight is a diphthong. Keeping ·Et for e also leaves ·Eight for Hepburn’s ei, which Japanese says as a long [eː] and English readers already say as “ay” (Keiko). Against this, the Manual’s Drake passage spells Fuego ·Fee·Foot·Eight·Gay·Owe, with ·Eight for a Spanish e in an open syllable, while Tierra and del, whose e is in a closed syllable, have ·Et. The lexicon also has a final ·Eight in Kobe and anime. Following Fuego would make Koremitsu ·Key·Owe·Roe·Eight·May·Eat·Tea·See·Ooze, from `ˌkəʊreɪˈmiːtsuː` (checked with the pipeline).
- **o is ·Owe.** The lexicon writes Japanese o with ·Owe in Tokyo, Kyoto, kimono, Kobe, judo, mikado, bushido, Osaka, Yokohama, shogun, obi, emoji and karaoke, and Read’s Fuego ends in ·Owe. ·Ox appears only in the closed syllable of Hiroshima `hɪˈrɒʃɪmə` (and in Honda). It is the British short o, which an American reader says as “ah”. ·Awe appears in Sapporo `səpˈɔːrəʊ`, where an o before r became the vowel of “or”; with ·Awe, Koremitsu would begin like the English word “core”. The English word coreligionist begins ·Key·Owe·Roe·It, the same shape as Koremitsu.

### Long vowels

Quikscript has no macron. A Japanese long vowel lasts two beats (morae), so the scheme writes the vowel letter twice, as Hepburn writes ii and many romanizations write oo and uu. Quikscript readers already read two vowel letters in a row as two vowels (atheism ·Eight·Thaw·It·It·Zoo·Utter·May). Hepburn’s ei is ·Eight, not a doubled letter. For place names that English already writes without the length, keep the lexicon’s spellings: Tokyo is ·Tea·Owe·Key·Ye·Owe and Osaka is ·Owe·See·Ah·Key·Utter. The three names in the story have no long vowels.

### Consonants

- shi, chi, ji and fu take the letters for the English sounds that Hepburn chose these Latin letters for: ·She, ·Cheer, ·Jay and ·Fee. Japanese f is [ɸ], made with both lips, and Quikscript has no letter for it. ·Fee is what English readers say for Hepburn’s f, and the lexicon spells tofu ·Tea·Owe·Fee·Ooze.
- r is ·Roe, as in the lexicon’s Hiroshima, karate, origami and Sapporo. Japanese r is a flap and always comes before a vowel, so a reader with a non-rhotic accent says it too.
- A y-glide after a consonant is ·Ye, as in the lexicon’s Kyoto ·Key·Ye·Owe·Tea·Owe. After sh, ch and j there is no ·Ye, because Hepburn writes sha, not shya, and ·She, ·Cheer and ·Jay already include the palatal sound.
- Syllabic n is ·No. Before p, b and m it is ·May, because traditional Hepburn writes m there and Quikscript spells the sound that is said. Before k and g, readers assimilate the n without help, and Hepburn writes n. Before a vowel or y, an apostrophe follows the ·No, as in Hepburn. Without it, Shin’ichi and Shinichi would have the same letters.
- A geminate is the consonant letter written twice, as Hepburn doubles the Latin letter. Quikscript writes a doubled letter only where two consonants are said (the lexicon’s unknown ·Utter·No·No·Owe·No and keenness ·Key·Eat·No·No·Et·See), and a Japanese geminate is held for two beats. Hepburn’s tch and tts become ·Tea·Cheer and ·Tea·Tea·See.

### Namer dot

The Manual says: “Where a Name will not be easily recognized without special indication, a preceding name-dot is used” ([§ Punctuation etc.][punct]). An unfamiliar Japanese name in an English text is such a name, so it takes the dot. The same section says foreign words should be underlined. The converter does not implement underlining, and these are names rather than foreign words, so they are not underlined.

## How to write [ts]

**Decision: ·Tea·See.** tsu is ·Tea·See·Ooze.

The reasons:

1. Quikscript spells sounds, and [ts] is a [t] followed by an [s]. Quikscript has no single letter for the pair, and neither does the Latin alphabet. Hepburn writes it with the two letters t and s, and this scheme writes it with the two Quikscript letters for those sounds.
2. The lexicon writes every /ts/ as ·Tea·See, at the start of a word and before a vowel as well as at the end: tsar and czar ·Tea·See·Ah·Roe, tsetse ·Tea·See·Et·Tea·See·It, Mozart, pizza, Nazi, howitzer, kibbutz, waltz, quartz and blitz. Three of its words contain Japanese tsu: tsunami ·Tea·See·Ooze·No·Ah·May·It, ju-jitsu ·Jay·Ooze-·Jay·It·Tea·See·Ooze and satsuma ·See·At·Tea·See·Ooze·May·Utter. ReadLex keeps the [t] of tsunami (`tsuˈnɑːmi`), although many English speakers drop it, and its Shavian column agrees (𐑑𐑕). No row in the lexicon writes /ts/ any other way.
3. [Section II][sec2] of the Manual lists ts among the “combinations of two consonants which should become habitual”, with ·Tea joined to ·See at the baseline. The Manual adds letters only for sounds English lacks (·Loch and ·Llan, for Scottish, Welsh and Irish place names). [ts] is an ordinary English sequence, as in cats, its and pizza.
4. An English reader of Quikscript already knows ·Tea·See from words like cats and its. The only new thing is saying it at the start of a syllable, and a reader of Hepburn’s tsu has to do the same.

The alternatives:

- **·See alone**, as many English speakers say tsunami. It writes つ the same as す, so Koremitsu would read as Koremisu, a different name. Hepburn keeps the t, and so does the lexicon’s tsunami.
- **·Cheer.** It is already the consonant of ち (Sachiko), so tsu would be written the same as chu, and Koremitsu the same as Koremichu.
- **·Tea·She.** A reader says it as t followed by sh, which is the sound of ·Cheer.
- **·Tea·Zoo or ·Day·Zoo**, by analogy with German tz or Italian z. Both are voiced, and Japanese tsu is not.
- **·Excite**, the X letter. It stands for [ks], and the Manual limits it to places where Orthodox spells the sound with x.
- **A new letter, a ·Tea·See ligature or a mark.** The scheme adds none, and nothing in the evidence calls for one.

### The syllable boundary

Koremitsu is the only one of the names with ·Tea·See. Its ·May·Eat·Tea·See·Ooze can be divided as “meets-oo” or as “mee-tsoo”. Both divisions give the same sounds in the same order, and Hepburn’s “mitsu” can be divided the same two ways.

Within the scheme, ·Tea·See always spells つ. In Japanese, every consonant except ん and っ is followed by a vowel, so t and s are adjacent only inside つ. っ before s is ·See·See, and っつ is ·Tea·Tea·See, so the single and doubled forms (mitsu and mittsu) are written differently. Sachiko and Sachi have ·Cheer, which a reader cannot confuse with ·Tea·See.

### What the font does

The Senior font has no ligature or special glyph for ·Tea·See, or for ·Tea·She, which does not join at all. It joins ·Tea to ·See at the baseline when ·See ends the word or comes before a letter such as ·Ah (Mozart: `·Tea ~b~ ·See`). Before ·Ooze, it joins ·See to ·Ooze at the baseline instead and leaves ·Tea unjoined, so tsu is drawn `·Tea | ·See ~b~ ·Ooze`. The font draws tsunami, ju-jitsu and satsuma the same way, and none of the stylistic sets ss01 to ss08 changes this. So the font does not draw the [ts] of Koremitsu as one unit.

### Evidence against ·Tea·See

None of it is strong:

- Many English speakers say tsunami with a plain [s], so some readers will skip the ·Tea, as some readers of Hepburn skip the t.
- Before ·Ooze, the font breaks the ts join that the Manual recommends, so tsu does not look like a unit.
- ReadLex’s Shavian column writes the u of tsunami with 𐑫 (the vowel of foot) rather than 𐑵. This concerns the vowel, not [ts].

## Stress

Japanese has a pitch accent and no stress, and Quikscript does not mark stress. ReadLex-style IPA needs a stress mark, so the IPA above marks the syllable that English readers stress: sa-CHEE-ko, SAH-chee and ko-re-MEE-tsu.

The marks do not change the letters. The pipeline was run with the primary stress on each syllable of each name, and with no stress mark, and it produced the same letters every time. In this lexicon, stress changes a letter only through the ɪə rule, through the rules keyed to Latin endings (such as `terminal-y` on -y, -ie and -e), and through the vowels that ReadLex reduces in its own IPA. The scheme has no ɪə, none of the three names has a Latin ending that a rule matches, and the scheme writes every vowel in full. So when you build IPA for a name in this scheme, write every vowel in full (`ɑː iː uː e əʊ`), never as `ə`, `ɪ` or happY `i`, wherever the stress falls.

[y]: https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#terminal-y
[punct]: https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#punctuation-etc
[sec2]: https://adiabatic.github.io/abbots-morton-spaceport/the-manual.html#section-2
