# Vendored Abbots Morton Spaceport fonts

The five `.woff2` files are unmodified copies from [adiabatic/abbots-morton-spaceport](https://github.com/adiabatic/abbots-morton-spaceport). They are vendored so that the pages in [`site/`](../../site), the books’ web pages and the VS Code extension’s stylesheets can be rebuilt from a clean checkout without network access. Each page in `site/` inlines the fonts it uses as `data:` URIs, so those pages also work from a `file:` URL with nothing else installed. The books’ web pages load the fonts as files, which the site command copies next to them ([`docs/books.md`](../../docs/books.md#the-web-edition)), and the books’ EPUBs embed the same files ([`docs/books.md`](../../docs/books.md#the-stylesheets-and-the-fonts)). Both ship `LICENSE-OFL-1.1.txt` beside the fonts, because the OFL asks for the license to go with them.

|          |                                                                                                                                                    |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Upstream | <https://github.com/adiabatic/abbots-morton-spaceport>                                                                                             |
| Release  | [`release/17.009`](https://github.com/adiabatic/abbots-morton-spaceport/releases/tag/release%2F17.009), asset `abbots-morton-spaceport-17.009.zip` |
| License  | SIL OFL 1.1, © Nathan Galt, with glyphs from Departure Mono © 2022–2024 Helena Zhang. See [`LICENSE-OFL-1.1.txt`](LICENSE-OFL-1.1.txt).            |

| File                                            | SHA-256                                                            |
| ----------------------------------------------- | ------------------------------------------------------------------ |
| `AbbotsMortonSpaceportSansJunior-Regular.woff2` | `f6062964896a185c31e30c46e953d3c42da845dbf670545ecfacf616eb6aab18` |
| `AbbotsMortonSpaceportSansJunior-Bold.woff2`    | `d57c95ae3dadbda1c1f4e34db8622580ce66b5a971d1b2f8b33783c2d3f76d3c` |
| `AbbotsMortonSpaceportSansSenior-Regular.woff2` | `3bf958665cf1ccb8b63255ac549ce8937564412411e3fbf337053c986840c63f` |
| `AbbotsMortonSpaceportSansSenior-Bold.woff2`    | `f2dde41d19d69f1597f0d4b6ec2f97bbda9e40a4b3598278d4d90a3c2d9ab7e8` |
| `AbbotsMortonSpaceportMono-Regular.woff2`       | `9791b96d6ef3abb2f18d8dd97e0d386ba1224711765b2351fc14d029c3097108` |

## Which font is used where

- **Sans Junior** draws each letter separately. **Sans Senior** joins letters. The Desk’s Junior/Senior toggle switches the preview and the fix popover between these two fonts. It does not change the spellings.
- **Sans Senior** is also the font the VS Code extension bundles for Markdown previews and the Fixes panel (see `src/qslex/preview.py`), and the font of the books’ web pages and EPUBs, where Mono is the fallback.
- **Mono** includes all of [Departure Mono](https://departuremono.com/) as well as the Quikscript letters. The Desk uses it on its own for the text area and for code. It is also the fallback after each Sans font in the Desk’s `font-family` lists, for characters the Sans fonts do not have.

Only these five files are vendored. The release also contains `.otf` files and a Mono Bold, which nothing here uses.

The pages follow two rules from upstream’s README:

- Every font size on text that contains Quikscript is a multiple of 11px. The glyphs are pixel art, and other sizes blur them.
- Font smoothing is turned off with all three of `-webkit-font-smoothing: none`, `-moz-osx-font-smoothing: unset` and `font-smooth: never`.

The Bold weight is the Regular with a half-pixel overstrike. Upstream recommends 22px or larger for it, and the pages use Bold only at 22px or larger.

## Bumping it

`src/qslex/desk.py` records each file’s SHA-256 and checks it before inlining the file, so replacing the file fails the build until the recorded SHA-256 is updated to match. To bump the fonts:

1. Replace the files.
2. Update the digests here and in `src/qslex/desk.py`.
3. Run `make site` and `make preview`, then `make check`.
