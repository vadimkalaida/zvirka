#!/usr/bin/env bash
# Publish a built installer as a GitHub pre-release, in parts under 2 GiB plus a SHA-256.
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
sha256sum "$exe" > "$exe.sha256"
split -b 1900M -d -a 2 "$exe" "$exe.part-"
ls -l
gh release delete "$tag" --yes --cleanup-tag 2>/dev/null || true   # rebuild = replace
gh release create "$tag" "$exe".part-* "$exe.sha256" --prerelease \
  --target "$GITHUB_SHA" --title "$program $version — Windows installer" \
  --notes "Built from $GITHUB_SHA. Download all files, then join: cat $exe.part-* > $exe"
