#!/bin/sh
# Runs epubveri, an EPUB validator, with the arguments given, such as `-i book.epub`; its exit status is 0 when every EPUB has no errors, 1 when one has errors, and 2 when it cannot run. The first run downloads the prebuilt binary for this machine into tmp/tools/, which git ignores, and checks its SHA-256 before unpacking it. epubveri is AGPL-3.0 software: it is downloaded and run, and nothing from it is copied into this repository (docs/books.md#validating-the-epubs).
set -eu

VERSION=v0.58.0
# The SHA-256 of each release asset this script can use, from the release's assets. The Linux builds are the musl ones, which are linked statically.
case "$(uname -s)-$(uname -m)" in
Linux-x86_64)
	ASSET=epubveri-x86_64-unknown-linux-musl
	SHA256=fd96d1be1f9656a796ee76c1cccb9bf671be544116edb3f6b651fd5e0b163c6d
	;;
Linux-aarch64 | Linux-arm64)
	ASSET=epubveri-aarch64-unknown-linux-musl
	SHA256=ffb36fe8475c0f1eab51b146b9ce447b90e19dd6dcc70ed84c0541111b3fb231
	;;
Darwin-arm64)
	ASSET=epubveri-aarch64-apple-darwin
	SHA256=9712fcba497478ebb9cc2ed7fd64235efaf9bf54703b575e3d305078b6d74936
	;;
Darwin-x86_64)
	ASSET=epubveri-x86_64-apple-darwin
	SHA256=cbb5180fc9ee5fa4032fa9a463f97ba6692513191eaa5b51d74ac797fd43afc1
	;;
*)
	echo "epubveri.sh: no epubveri $VERSION build for $(uname -s) $(uname -m)" >&2
	exit 2
	;;
esac

DIRECTORY="$(cd "$(dirname "$0")/.." && pwd)/tmp/tools/epubveri-$VERSION"
BINARY="$DIRECTORY/$ASSET/epubveri"

if [ ! -x "$BINARY" ]; then
	mkdir -p "$DIRECTORY"
	ARCHIVE="$DIRECTORY/$ASSET.tar.gz"
	curl --fail --silent --show-error --location --retry 3 \
		--output "$ARCHIVE" \
		"https://github.com/veripublica/epubveri/releases/download/$VERSION/$ASSET.tar.gz"
	if command -v sha256sum >/dev/null 2>&1; then
		ACTUAL="$(sha256sum "$ARCHIVE" | cut -d ' ' -f 1)"
	else
		ACTUAL="$(shasum -a 256 "$ARCHIVE" | cut -d ' ' -f 1)"
	fi
	if [ "$ACTUAL" != "$SHA256" ]; then
		rm -f "$ARCHIVE"
		echo "epubveri.sh: $ASSET.tar.gz has SHA-256 $ACTUAL, expected $SHA256" >&2
		exit 2
	fi
	tar -xzf "$ARCHIVE" -C "$DIRECTORY"
fi

exec "$BINARY" "$@"
