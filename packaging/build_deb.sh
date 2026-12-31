#!/bin/bash
# Build dist/pipit-browser_VERSION_all.deb. Needs only dpkg-deb.
# dist/release-VERSION then holds every file that a GitHub release must have.
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
version=$(python3 -c 'import pipit; print(pipit.__version__)')
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"

install -d "$root/usr/lib/pipit-browser" "$root/DEBIAN"
find pipit -type f \( -name '*.py' -o -path 'pipit/data/*' \) -print0 |
    while IFS= read -r -d '' file; do
        install -D -m 644 "$file" "$root/usr/lib/pipit-browser/$file"
    done
install -D -m 644 packaging/io.github.Namo1205.Pipit.desktop -t "$root/usr/share/applications"
install -D -m 644 packaging/io.github.Namo1205.Pipit.svg \
    -t "$root/usr/share/icons/hicolor/scalable/apps"
install -m 755 packaging/install-update -t "$root/usr/lib/pipit-browser"
install -D -m 644 packaging/io.github.Namo1205.Pipit.policy -t "$root/usr/share/polkit-1/actions"
install -d "$root/usr/bin"
cat > "$root/usr/bin/pipit-browser" <<'START'
#!/usr/bin/python3
import sys

sys.path.insert(0, "/usr/lib/pipit-browser")
from pipit.__main__ import main

sys.exit(main())
START
chmod 755 "$root/usr/bin/pipit-browser"
install -d "$root/usr/share/doc/pipit-browser"
cat > "$root/usr/share/doc/pipit-browser/copyright" <<'COPYRIGHT'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Source: https://github.com/Namo1205/pipit-browser

Files: *
Copyright: 2026 Namo1205
License: GPL-3.0-or-later
 On Ubuntu and Debian the full text is in /usr/share/common-licenses/GPL-3.

Files: usr/lib/pipit-browser/pipit/data/filters/*
Copyright: The EasyList authors (https://easylist.to/)
License: CC-BY-SA-3.0
 https://creativecommons.org/licenses/by-sa/3.0/
COPYRIGHT
chmod 644 "$root/usr/share/doc/pipit-browser/copyright"
cat > "$root/DEBIAN/control" <<CONTROL
Package: pipit-browser
Version: $version
Architecture: all
Maintainer: Namo1205 <Namo1205@users.noreply.github.com>
Homepage: https://github.com/Namo1205/pipit-browser
Conflicts: lite-browser
Replaces: lite-browser
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.12), python3-gi, gir1.2-gtk-4.0 (>= 4.14), gir1.2-webkit-6.0, gir1.2-secret-1, apparmor, bubblewrap
Recommends: gnome-keyring, gstreamer1.0-plugins-good, gstreamer1.0-libav, python3-speechd, speech-dispatcher, gnupg
Provides: www-browser
Section: web
Priority: optional
Description: Small web browser that uses little memory
 Sleeping tabs, ad blocking, saved passwords and a reading view, built on the system's GTK 4 and WebKitGTK.
CONTROL
install -D -m 644 packaging/apparmor-profile "$root/etc/apparmor.d/pipit-browser"
echo /etc/apparmor.d/pipit-browser > "$root/DEBIAN/conffiles"
cat > "$root/DEBIAN/postinst" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = configure ] && aa-enabled --quiet 2>/dev/null; then
    apparmor_parser -r -T -W /etc/apparmor.d/pipit-browser ||
        echo "pipit-browser: could not load its AppArmor profile" >&2
fi
SCRIPT
cat > "$root/DEBIAN/prerm" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = remove ] && aa-enabled --quiet 2>/dev/null; then
    apparmor_parser -R /etc/apparmor.d/pipit-browser 2>/dev/null || true
fi
SCRIPT
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"
mkdir -p dist
dpkg-deb --root-owner-group --build "$root" "dist/pipit-browser_${version}_all.deb"

release=dist/release-$version
rm -rf "$release"
mkdir "$release"
cp "dist/pipit-browser_${version}_all.deb" "$release/pipit-browser.deb"
checksum=$(sha256sum "$release/pipit-browser.deb" | cut -d' ' -f1)
for kind in new month day; do  # Same content: see pipit/updates.py
    printf '{"version": "%s", "sha256": "%s"}\n' "$version" "$checksum" \
        > "$release/check-$kind.json"
done
(cd "$release" && sha256sum pipit-browser.deb > SHA256SUMS)
