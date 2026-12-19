#!/usr/bin/env bash
# Put a checksum-verified relate binary in .relate/bin. Crosstalk's tools run that copy and never a relate on PATH.
#
#   bash scripts/install-relate.sh
#
# Environment:
#   RELATE_VERSION     release to install, default 1.5.0; "latest" resolves the newest release tag
#   RELATE_DIR         where the binary goes, default .relate/bin
#   RELATE_SHA256SUMS  a local SHA256SUMS file to check against, instead of the release's own (for testing)
set -euo pipefail

VERSION="${RELATE_VERSION:-1.5.0}"
DIR="${RELATE_DIR:-.relate/bin}"
REPO="relatedb/relate"

die() { printf 'install-relate: %s\n' "$*" >&2; exit 1; }

case "$(uname -s)" in
  Linux) os=linux ;;
  Darwin) os=darwin ;;
  MINGW*|MSYS*) os=windows ;;
  *) die "unsupported system $(uname -s); download a binary from https://github.com/$REPO/releases" ;;
esac
case "$(uname -m)" in
  x86_64|amd64) arch=amd64 ;;
  aarch64|arm64) arch=arm64 ;;
  *) die "unsupported machine type $(uname -m)" ;;
esac
exe=""
if [ "$os" = windows ]; then exe=".exe"; fi
asset="relate-$os-$arch$exe"
target="$DIR/relate$exe"

if [ "$os" = linux ]; then
  glibc="$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')"
  if [ -n "$glibc" ] && [ "$(printf '%s\n' 2.35 "$glibc" | sort -V | head -n 1)" != "2.35" ]; then
    die "relate needs glibc 2.35 or newer, and this system has $glibc"
  fi
fi

if [ "$VERSION" = latest ]; then
  tag="$(curl -fsSL --retry 3 "https://api.github.com/repos/$REPO/releases/latest" | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1)"
  [ -n "$tag" ] || die "could not resolve the latest release tag"
  VERSION="${tag#v}"
fi

installed_version() {
  DO_NOT_TRACK=1 RELATE_TELEMETRY=0 "$target" --version 2>/dev/null | sed -n 's/^Relate v\([^ ]*\).*/\1/p' | head -n 1
}

if [ -x "$target" ] && [ "$(installed_version)" = "$VERSION" ]; then
  printf 'relate %s installed in %s (already present, nothing downloaded)\n' "$VERSION" "$DIR"
  exit 0
fi

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'; else shasum -a 256 "$1" | awk '{print $1}'; fi
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
base="https://github.com/$REPO/releases/download/v$VERSION"

curl -fsSL --retry 3 -o "$tmp/$asset" "$base/$asset" || die "could not download $base/$asset"
if [ -n "${RELATE_SHA256SUMS:-}" ]; then
  cp "$RELATE_SHA256SUMS" "$tmp/SHA256SUMS" || die "could not read $RELATE_SHA256SUMS"
else
  curl -fsSL --retry 3 -o "$tmp/SHA256SUMS" "$base/SHA256SUMS" || die "could not download $base/SHA256SUMS"
fi

want="$(awk -v name="$asset" '$2 == name {print $1}' "$tmp/SHA256SUMS")"
[ -n "$want" ] || die "SHA256SUMS has no line for $asset"
got="$(sha256_of "$tmp/$asset")"
[ "$got" = "$want" ] || die "checksum mismatch for $asset: expected $want, got $got"

mkdir -p "$DIR"
cp "$tmp/$asset" "$target"
chmod +x "$target"

now="$(installed_version)"
[ "$now" = "$VERSION" ] || die "$target reports version '${now:-none}', expected $VERSION"
printf 'relate %s installed in %s\n' "$VERSION" "$DIR"
