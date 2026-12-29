#!/bin/sh
# Party of One: one command. Installs the few system programs the game can't
# install for itself, then opens the table. Everything else (the model, the
# painter, the voices) is downloaded by the game's own Setup screen.
set -eu
cd "$(dirname "$0")"

have() { command -v "$1" >/dev/null 2>&1; }

gpu_vendor() {
  vendor=other
  for f in /sys/class/drm/card[0-9]*/device/vendor; do
    [ -r "$f" ] || continue
    case "$(cat "$f")" in
      0x10de) vendor=nvidia ;;
      0x1002) [ "$vendor" = nvidia ] || vendor=amd ;;
    esac
  done
  echo "$vendor"
}

case "$(gpu_vendor)" in
  amd) ollama_pkg=ollama-rocm ;;
  nvidia) ollama_pkg=ollama-cuda ;;
  *) ollama_pkg=ollama ;;
esac

need=""
have uv || need="$need uv"
have git || need="$need git"
have ollama || need="$need $ollama_pkg"

if [ -n "$need" ]; then
  echo
  echo "  Party of One needs these system packages:$need"
  if have pacman; then
    echo "  Installing them with pacman. You'll be asked for your password once."
    echo
    # shellcheck disable=SC2086
    sudo pacman -S --needed $need
  else
    echo "  This script only knows pacman (Arch, CachyOS). Install them your system's way, for example:"
    echo "    uv:      curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo "    ollama:  curl -fsSL https://ollama.com/install.sh | sh"
    echo "  then run ./start.sh again."
    exit 1
  fi
elif have pacman && [ "$ollama_pkg" != ollama ] && ! pacman -Qq "$ollama_pkg" >/dev/null 2>&1; then
  echo "  Tip: Ollama is installed without its graphics-card package. If the Dungeon Master is slow, run:"
  echo "    sudo pacman -S --needed $ollama_pkg"
fi

exec uv run partyofone "$@"
