#!/usr/bin/env bash
set -Eeuo pipefail

REPO="kritikakumari0972-bit/Cloud"
REF="novamark-cli"
APP_DIR="${HOME}/.local/share/novamark"
BIN_DIR="${HOME}/.local/bin"
VENV_DIR="${APP_DIR}/venv"
RAW="https://raw.githubusercontent.com/${REPO}/${REF}/novamark"
PATH_UPDATED=0

say() { printf '\033[1;36m[NovaMark]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[NovaMark] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || die "curl is required. Install curl and retry."
PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$candidate"; break; fi
done
[ -n "$PYTHON" ] || die "Python 3.10+ is required. Install Python 3, then rerun this command."
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)' || die "Python 3.10 or newer is required."

say "Preparing an isolated Python environment..."
mkdir -p "$APP_DIR" "$BIN_DIR"
if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$PYTHON" -m venv "$VENV_DIR" || die "Could not create a virtual environment. On Debian/Ubuntu install python3-venv, then retry."
fi

say "Installing the image engine..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV_DIR/bin/python" -m pip install --upgrade 'Pillow>=10.0,<13.0'

say "Downloading NovaMark..."
curl --fail --silent --show-error --location "${RAW}/novamark.py" --output "${APP_DIR}/novamark.py"
"$VENV_DIR/bin/python" -m py_compile "${APP_DIR}/novamark.py" || die "Downloaded NovaMark file failed the Python syntax check."

cat > "${BIN_DIR}/novamark" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/python" "${APP_DIR}/novamark.py" "\$@"
EOF
chmod 755 "${BIN_DIR}/novamark"

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
  PATH_UPDATED=1
  for rc in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
    if [ -f "$rc" ] && ! grep -Fq 'export PATH="$HOME/.local/bin:$PATH"' "$rc"; then
      printf '\n# NovaMark command\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$rc"
    fi
  done
  export PATH="${BIN_DIR}:${PATH}"
fi

say "Installed successfully."
printf '\nTry:\n  novamark --help\n  novamark photo.jpg --text "© {year} Your Name" --position bottom-right\n'
if [ "$PATH_UPDATED" -eq 1 ]; then
  printf '\nOpen a new terminal or run: export PATH="$HOME/.local/bin:$PATH"\n'
fi
