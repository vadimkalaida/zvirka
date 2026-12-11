#!/usr/bin/env bash
# Publish a built installer as a GitHub pre-release plus a SHA-256: the .exe itself when it fits
# in one release file, otherwise in parts under 2 GiB.
#
#   scripts/publish_release.sh <exe-prefix> <tag-prefix> <program-name>
#   e.g. scripts/publish_release.sh zvirka-setup passport-installer «Звірка»
#
# Run from build/installer (with GH_TOKEN and GH_REPO set). Release files don't count toward the
# Actions storage quota (500 MB on a free private repo); a release file must be under 2 GiB.
# The tag is <tag-prefix>-<version>; it must not match a workflow's own tag trigger. A rebuild
# of the same version replaces its release.
set -euo pipefail
exe_prefix=$1
tag_prefix=$2
program=$3

exe=$(ls "$exe_prefix"-*.exe)
version=${exe#"$exe_prefix"-}
version=${version%.exe}
tag="$tag_prefix-$version"
part=${PUBLISH_PART_BYTES:-$((1900 * 1024 * 1024))}   # override only in tests
sha256sum "$exe" > "$exe.sha256"
if [ "$(wc -c < "$exe")" -le "$part" ]; then   # fits in one release file: ship the .exe itself
  files=("$exe")
  notes="Built from $GITHUB_SHA. Download $exe and run it."
else
  split -b "$part" -d -a 2 "$exe" "$exe.part-"
  files=("$exe".part-*)
  notes="Built from $GITHUB_SHA. Download all files, then join: cat $exe.part-* > $exe"
fi
ls -l
gh release delete "$tag" --yes --cleanup-tag 2>/dev/null || true   # rebuild = replace
gh release create "$tag" "${files[@]}" "$exe.sha256" --prerelease \
  --target "$GITHUB_SHA" --title "$program $version — Windows installer" --notes "$notes"
