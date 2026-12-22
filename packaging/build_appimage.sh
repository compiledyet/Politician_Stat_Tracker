#!/usr/bin/env bash
# Turns dist/PoliticianStatTracker (from PyInstaller, on Linux) into one AppImage file.
# Run from the project folder. Needs curl and internet access for the AppImage tools.
set -euo pipefail

name=PoliticianStatTracker
work=build/appimage
app=$work/AppDir
releases=https://github.com/AppImage

rm -rf "$work"
mkdir -p "$app/usr/lib"
cp -a "dist/$name" "$app/usr/lib/$name"
cp packaging/icon.png "$app/$name.png"
cat > "$app/$name.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Politician Stat Tracker
Comment=Public data about members of the U.S. Congress
Exec=$name
Icon=$name
Categories=Office;
EOF
cat > "$app/AppRun" <<EOF
#!/bin/sh
exec "\$(dirname "\$(readlink -f "\$0")")/usr/lib/$name/$name" "\$@"
EOF
chmod +x "$app/AppRun"

# Fixed versions, checked against the checksums GitHub lists for them.
curl -fsSL --retry 3 -o "$work/tool" \
    "$releases/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
curl -fsSL --retry 3 -o "$work/runtime" \
    "$releases/type2-runtime/releases/download/20251108/runtime-x86_64"
sha256sum -c - <<EOF
ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0  $work/tool
2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d  $work/runtime
EOF
chmod +x "$work/tool"
ARCH=x86_64 "$work/tool" --appimage-extract-and-run --no-appstream \
    --runtime-file "$work/runtime" "$app" "dist/$name-x86_64.AppImage"
