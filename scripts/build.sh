#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")/.."
app="$PWD/需求会助手.app"
if [[ -e "$app" && ! -f "$app/Contents/MacOS/MeetingCopilot" ]] || [[ -L "$app" ]]; then
  echo '已有同名项目，请先移走，再构建。' >&2
  exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/AppIcon.iconset"
swift scripts/Icon.swift "$tmp/AppIcon.iconset"
iconutil -c icns "$tmp/AppIcon.iconset" -o "$tmp/AppIcon.icns"
swiftc -swift-version 5 src/Mac.swift -o "$tmp/MeetingCopilot"
plutil -lint src/Info.plist
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp src/Info.plist "$app/Contents/Info.plist"
cp ui/index.html ui/style.css ui/minutes.js ui/app.js "$app/Contents/Resources/"
cp "$tmp/AppIcon.icns" "$app/Contents/Resources/AppIcon.icns"
mv -f "$tmp/MeetingCopilot" "$app/Contents/MacOS/MeetingCopilot"
codesign --force --sign - --identifier local.meeting.copilot "$app"
codesign --verify --strict "$app"
echo "$app"
