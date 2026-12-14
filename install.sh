#!/bin/sh
# Installs the `technas` command for the current user.
#
#   curl -fsSL https://raw.githubusercontent.com/Technas-Organization/technas-python/main/install.sh | sh
#
# What it does, and nothing else:
#   - with pipx: `pipx install technas`;
#   - without: a virtualenv in ~/.technas/venv and a link in ~/.local/bin.
# No root, no telemetry, no change to your shell files. Run it again to update.
#
# Options (environment variables):
#   TECHNAS_VERSION=0.6.0     a given version instead of the latest
#   TECHNAS_HOME=~/.technas   where the virtualenv lives (without pipx)
#   TECHNAS_BIN=~/.local/bin  where the link goes (without pipx)
#   TECHNAS_NO_PIPX=1         do not use pipx even if it is there
#
# Remove: `pipx uninstall technas`, or `rm -rf ~/.technas ~/.local/bin/technas`.
set -eu

REPO="https://github.com/Technas-Organization/technas-python"
VERSION="${TECHNAS_VERSION:-}"
VERSION="${VERSION#v}"
HOME_DIR="${TECHNAS_HOME:-$HOME/.technas}"
BIN_DIR="${TECHNAS_BIN:-$HOME/.local/bin}"

say() { printf '%s\n' "$*"; }
fail() { printf 'technas install: %s\n' "$*" >&2; exit 1; }

# 1. A Python 3.9 or later.
PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 9))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
[ -n "$PYTHON" ] || fail "Python 3.9 or later is needed (https://www.python.org/downloads/), or use: npm install -g technas"

# 2. What to install: PyPI first, the GitHub tag if PyPI does not answer.
if [ -n "$VERSION" ]; then
  FROM_PYPI="technas==$VERSION"
else
  FROM_PYPI="technas"
fi

from_github() {
  wanted="$VERSION"
  if [ -z "$wanted" ]; then
    command -v git >/dev/null 2>&1 || fail "PyPI did not answer and git is missing. Try again later, or install git."
    wanted="$(git ls-remote --tags --refs "$REPO" 'v*' | sed 's|.*refs/tags/v||' | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1)"
    [ -n "$wanted" ] || fail "could not read the versions from $REPO"
  fi
  printf 'technas @ %s/archive/refs/tags/v%s.tar.gz' "$REPO" "$wanted"
}

# 3. Install.
if [ -z "${TECHNAS_NO_PIPX:-}" ] && command -v pipx >/dev/null 2>&1; then
  say "Installing technas with pipx…"
  pipx install --force "$FROM_PYPI" >/dev/null 2>&1 || pipx install --force "$(from_github)"
  COMMAND="technas"
  command -v technas >/dev/null 2>&1 || COMMAND="$(pipx environment --value PIPX_BIN_DIR 2>/dev/null || echo "$HOME/.local/bin")/technas"
else
  say "Installing technas in $HOME_DIR/venv…"
  [ -x "$HOME_DIR/venv/bin/python" ] || "$PYTHON" -m venv "$HOME_DIR/venv" ||
    fail "could not create a virtualenv (on Debian or Ubuntu: sudo apt install python3-venv)"
  pip_install() { "$HOME_DIR/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade "$@"; }
  pip_install "$FROM_PYPI" 2>/dev/null || pip_install "$(from_github)"
  mkdir -p "$BIN_DIR"
  ln -sf "$HOME_DIR/venv/bin/technas" "$BIN_DIR/technas"
  COMMAND="$BIN_DIR/technas"
fi

# 4. Say what happened.
say "$("$COMMAND" --version) is installed: $COMMAND"
if [ "$COMMAND" != "technas" ]; then
  case ":$PATH:" in
    *":$(dirname "$COMMAND"):"*) ;;
    *)
      say "Add it to your PATH (in ~/.zshrc or ~/.bashrc):"
      say "  export PATH=\"$(dirname "$COMMAND"):\$PATH\""
      ;;
  esac
fi
say "Next: technas --help"
