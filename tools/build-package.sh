#!/bin/sh
# Build from a verified upstream tarball. Output directory must be new.
set -eu
cd "$(dirname "$0")/.."
dest=${1:?absolute output path required}
case "$dest" in /*) ;; *) exit 2 ;; esac
lock=vendor/zapret/zapret.lock
version=$(sed -n 's/^zapret_version=//p' "$lock")
ref=$(sed -n 's/^zapret_ref=//p' "$lock")
digest=$(sed -n 's/^archive_sha256=//p' "$lock")
compat=$(sed -n 's/^lua_compat_ver=//p' "$lock")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
file=zapret2-v$version.tar.gz
if [ "$#" -gt 1 ]; then
    cp "$2" "$tmp/$file"
else
    curl -fsSL --retry 3 "https://github.com/bol-van/zapret2/releases/download/v$version/$file" -o "$tmp/$file"
fi
printf '%s  %s\n' "$digest" "$tmp/$file" | sha256sum -c -
mkdir "$dest"
cp -R bin lib config systemd strategies vendor install.sh uninstall.sh README.md docs LICENSE "$dest/"
mkdir "$dest/tools"
cp tools/*.py tools/*.sh tools/*.txt "$dest/tools/"
mkdir "$dest/tests"
cp tests/*.sh "$dest/tests/"
mkdir "$dest/zapret2"
tar -xzf "$tmp/$file" --strip-components=1 --exclude='*/.github' --exclude='*/.git' -C "$dest/zapret2"
cp "$lock" "$dest/zapret2/"
for arch in linux-x86_64 linux-arm64 linux-arm; do
    test -x "$dest/zapret2/binaries/$arch/nfqws2"
done
binary="$dest/zapret2/binaries/linux-x86_64/nfqws2"
"$binary" --version 2>&1 | grep -F "v$version ($ref) lua_compat_ver $compat"
python3 tools/make-package-manifest.py "$dest"
python3 tools/make-package-manifest.py "$dest" --check
