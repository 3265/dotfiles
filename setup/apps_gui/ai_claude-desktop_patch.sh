#!/bin/bash

# Patches the installed Claude Desktop app.asar so a lone Alt press no
# longer pops up the title-bar ☰ menu (File / Edit / View / Go / Help) -
# Alt alone is my kana/IME switch key, so the menu kept stealing focus.
# That menu isn't Electron's auto-hide menu bar but the app's own
# keyboard handler, roughly:
#     onKey(t){let n=t.key==="Alt", ... return i?"open":"pass"}
# Renaming "Alt" there to a key that never exists ("Alx") turns it off;
# the ☰ button still opens the menu on click.
#
# The edit is done in place with the same byte length, so the asar header
# (file offsets + integrity hashes) is left untouched. Re-run after every
# claude-desktop update (apt upgrade overwrites app.asar).

ASAR=/usr/lib/claude-desktop/resources/app.asar

[ -f "$ASAR" ] || { echo "claude-desktop: $ASAR not found, install it first"; exit 1; }

TMP=$(mktemp --suffix=.asar)
trap 'rm -f "$TMP"' EXIT

status=$(python3 - "$ASAR" "$TMP" <<'EOF'
import re, sys
src, dst = sys.argv[1:]
data = open(src, "rb").read()
pat = rb'(onKey\((\w+)\)\{let \w+=\2\.key===")(Alt|Alx)(")'
hits = list(re.finditer(pat, data))
if len(hits) != 1:
    print(f"notfound:{len(hits)}")
    sys.exit()
if hits[0].group(3) == b"Alx":
    print("already")
    sys.exit()
open(dst, "wb").write(re.sub(pat, rb"\1Alx\4", data))
print("patched")
EOF
)

case "$status" in
    already) echo "claude-desktop: already patched, skipping" ;;
    patched)
        sudo cp "$TMP" "$ASAR"
        echo "claude-desktop: patched, restart the app (quit from the tray too) for Alt to stop opening the menu"
        ;;
    *)
        echo "claude-desktop: Alt-menu handler not found ($status) - the app changed, the patch needs updating" >&2
        exit 1
        ;;
esac
