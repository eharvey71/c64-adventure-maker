#!/bin/bash
# Downloads what the web editor's "Play on a C64" panel runs, into
# web/emulator-src/ (not kept in this repository):
#   - vc64web, the VirtualC64 emulator built for browsers (GPL-3.0)
#   - the C64's BASIC, KERNAL and character ROMs and the 1541 drive ROM, as
#     the VICE emulator ships them. StoryTllr's player calls fixed addresses
#     inside the original KERNAL, so free replacement ROMs cannot run it.
# web/build.sh then puts them on the site. Everything is pinned to one
# revision and the ROMs are checked against known checksums.
#
# Needs: git, curl, internet.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HERE/../web/emulator-src"

# The built emulator, as its authors publish it.
VC64WEB_REPO="https://github.com/vc64web/vc64web.github.io.git"
VC64WEB_REV="e16fe4c9c9fc9475e2776f7ee2619c25816398d4"
# Its licence text, from the emulator's source repository.
LICENSE_URL="https://raw.githubusercontent.com/vc64web/virtualc64web/a30ec2c767953653f33cbcc8873d9f02e2f888d1/LICENSE"
LICENSE_SUM="3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
# The ROM files, from VICE's source mirror.
VICE_DATA="https://raw.githubusercontent.com/VICE-Team/svn-mirror/6dab92f1876372341766a205a01423cefd4ae2b5/vice/data"

checksum() {
  if command -v sha256sum >/dev/null; then
    sha256sum "$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

# fetch <url> <file> <sha256>: downloads unless a good copy is already there.
fetch() {
  if [ -f "$2" ] && [ "$(checksum "$2")" = "$3" ]; then
    return 0
  fi
  curl -fsSL --retry 3 -o "$2" "$1"
  if [ "$(checksum "$2")" != "$3" ]; then
    echo "Checksum mismatch for $2 (from $1)" >&2
    rm -f "$2"
    exit 1
  fi
}

mkdir -p "$DEST/roms"

if [ "$(git -C "$DEST/vc64web" rev-parse HEAD 2>/dev/null)" != "$VC64WEB_REV" ]; then
  echo "Downloading the vc64web emulator (pinned to ${VC64WEB_REV})..."
  rm -rf "$DEST/vc64web"
  git init -q "$DEST/vc64web"
  git -C "$DEST/vc64web" remote add origin "$VC64WEB_REPO"
  git -C "$DEST/vc64web" fetch -q --depth 1 origin "$VC64WEB_REV"
  git -C "$DEST/vc64web" checkout -q FETCH_HEAD
fi

echo "Downloading the emulator's licence and the C64 ROMs..."
fetch "$LICENSE_URL" "$DEST/LICENSE.txt" "$LICENSE_SUM"
fetch "$VICE_DATA/C64/basic-901226-01.bin" "$DEST/roms/basic-901226-01.bin" \
  "89878cea0a268734696de11c4bae593eaaa506465d2029d619c0e0cbccdfa62d"
fetch "$VICE_DATA/C64/kernal-901227-03.bin" "$DEST/roms/kernal-901227-03.bin" \
  "83c60d47047d7beab8e5b7bf6f67f80daa088b7a6a27de0d7e016f6484042721"
fetch "$VICE_DATA/C64/chargen-901225-01.bin" "$DEST/roms/chargen-901225-01.bin" \
  "fd0d53b8480e86163ac98998976c72cc58d5dd8eb824ed7b829774e74213b420"
fetch "$VICE_DATA/DRIVES/dos1541-325302-01%2B901229-05.bin" \
  "$DEST/roms/dos1541-325302-01+901229-05.bin" \
  "d1d45afb46fd4e2b48d93ca367b889d75654a3b7acf73044e51f6d880c09369e"

echo "Done. web/build.sh will put the emulator on the site."
