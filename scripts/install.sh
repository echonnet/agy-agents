#!/usr/bin/env bash
set -euo pipefail

# Portable installer for agy-opencode-hc-mattskills-harness.
# Links (default) or copies skills/, opencode/, templates/, and plugins/agy-harness/
# into ${AGENTS_HOME:-$HOME/.agents}. Never reads or writes *.env* / *.pem / *.key.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
AGENTS_HOME="${AGENTS_HOME:-${HOME}/.agents}"
MODE="symlink"
DRY_RUN=0
FORCE=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [--copy | --symlink] [--force] [--dry-run] [--agents-home DIR]

Options:
  --symlink          Symlink components into AGENTS_HOME (default)
  --copy             Copy components into AGENTS_HOME instead of symlinking
  --force            Back up and replace conflicting existing files/directories
  --dry-run          Print planned operations without modifying the filesystem
  --agents-home DIR  Override target directory (default: \${AGENTS_HOME:-~/.agents})
  -h, --help         Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --copy) MODE="copy"; shift ;;
    --symlink) MODE="symlink"; shift ;;
    --force) FORCE=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --agents-home) AGENTS_HOME="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

run_op() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

install_item() {
  local src="$1"
  local dst="$2"
  local parent
  parent="$(dirname "$dst")"
  run_op mkdir -p "$parent"

  if [[ -L "$dst" ]]; then
    local current
    current="$(readlink "$dst")"
    if [[ "$MODE" == "symlink" && "$current" == "$src" ]]; then
      printf '[ok] %s -> %s\n' "$dst" "$src"
      return 0
    fi
    if [[ "$FORCE" -eq 1 ]]; then
      run_op rm -f "$dst"
    else
      printf '[skip] symlink exists: %s -> %s (pass --force to replace)\n' "$dst" "$current"
      return 0
    fi
  elif [[ -e "$dst" ]]; then
    if [[ "$FORCE" -eq 1 ]]; then
      local backup="${dst}.bak.$(date +%Y%m%d%H%M%S)"
      run_op mv "$dst" "$backup"
      printf '[backup] %s -> %s\n' "$dst" "$backup"
    else
      printf '[skip] target exists: %s (pass --force to back up and replace)\n' "$dst"
      return 0
    fi
  fi

  if [[ "$MODE" == "symlink" ]]; then
    run_op ln -s "$src" "$dst"
    printf '[link] %s -> %s\n' "$dst" "$src"
  else
    run_op cp -R "$src" "$dst"
    printf '[copy] %s -> %s\n' "$src" "$dst"
  fi
}

# 1. Skills
for entry in "${REPO_ROOT}/skills/"*; do
  name="$(basename "$entry")"
  install_item "$entry" "${AGENTS_HOME}/skills/${name}"
done

# 2. Herdr templates
for entry in "${REPO_ROOT}/templates/"*.md; do
  name="$(basename "$entry")"
  install_item "$entry" "${AGENTS_HOME}/herdr/templates/${name}"
done

# 3. OpenCode templates (never copy *.env*)
for entry in "${REPO_ROOT}/opencode/"*; do
  name="$(basename "$entry")"
  case "$name" in
    *.env|*.env.*) continue ;;
  esac
  install_item "$entry" "${AGENTS_HOME}/opencode/${name}"
done

# 4. AGY plugin
install_item "${REPO_ROOT}/plugins/agy-harness" "${AGENTS_HOME}/plugins/agy-harness"

printf 'Done. Target: %s\n' "$AGENTS_HOME"
