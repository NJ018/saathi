#!/usr/bin/env bash
# Download the Stockfish release JoySide AI is tested with into backend/.engines, which Git ignores.
# Run it once on each machine that serves Chess. The app never downloads anything itself.
set -euo pipefail

version=19
case "$(uname -s)-$(uname -m)" in
  Darwin-*)
    build=macos-universal
    sha256=a1f0e3bcc5a6927a11fe6fc8e54a779754645f3c2bae2cf13420fd1957adaa77 ;;
  Linux-x86_64)
    build=linux-x86-64-universal
    sha256=9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f ;;
  Linux-aarch64 | Linux-arm64)
    build=linux-arm64-universal
    sha256=fe26cfd1d9db4c8af3d21e24d9ff34cacb31c1f940085a7583da11796f2bac01 ;;
  *)
    echo "No build listed for $(uname -sm). Install Stockfish another way and set CHESS_ENGINE_PATH." >&2
    exit 1 ;;
esac

target="$(cd "$(dirname "$0")/.." && pwd)/.engines/stockfish-$version"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$work/stockfish.tar.gz" \
  "https://github.com/official-stockfish/Stockfish/releases/download/sf_$version/stockfish-$build.tar.gz"
if command -v sha256sum > /dev/null; then check="sha256sum"; else check="shasum -a 256"; fi
echo "$sha256  $work/stockfish.tar.gz" | $check -c - > /dev/null

tar -xzf "$work/stockfish.tar.gz" -C "$work"
mkdir -p "$target"
install -m 755 "$work/stockfish/stockfish-$build" "$target/stockfish"
# Its licence travels with it.
cp "$work/stockfish/Copying.txt" "$work/stockfish/AUTHORS" "$target/"
echo "Stockfish $version is in $target"
