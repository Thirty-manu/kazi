#!/usr/bin/env bash
# Putting Kazi online. The README lists what each word does.
cd "$(dirname "$0")" || exit 1
here="$PWD"
wsgi_dir="${WSGI_DIR:-/var/www}"

wsgi_file() { ls "$wsgi_dir"/*_pythonanywhere_com_wsgi.py 2>/dev/null | head -1; }

reload() {
  file="$(wsgi_file)"
  if [ -n "$file" ]; then touch "$file"; echo "Kazi is reloading. Give it a few seconds."; fi
}

case "$1" in
  vercel)
    name="$(echo "$2" | tr '[:upper:]' '[:lower:]')"
    [[ "$name" =~ ^[a-z0-9]+$ ]] || { echo "Use: bash online.sh vercel your-pythonanywhere-username"; exit 1; }
    sed -i "s#https://[^/]*\.pythonanywhere\.com#https://$name.pythonanywhere.com#" vercel/vercel.json
    echo "Vercel will send visitors to https://$name.pythonanywhere.com" ;;

  setup)
    for version in 3.13 3.12 3.11 3.10; do
      command -v "python$version" >/dev/null && break
    done
    "python$version" -m venv venv && venv/bin/pip install -q --no-cache-dir -r requirements.txt || exit 1
    mkdir -p instance
    [ -s instance/setup_code ] || venv/bin/python -c "import secrets; print(secrets.token_hex(8))" > instance/setup_code
    chmod 700 instance; chmod 600 instance/setup_code
    echo
    echo "Ready. Now add the web app on the Web tab:"
    echo "  Manual configuration, Python $version"
    echo "Then put this in the Virtualenv box:"
    echo "  $here/venv" ;;

  finish)
    file="$(wsgi_file)"
    [ -n "$file" ] || { echo "Add the web app on the Web tab first."; exit 1; }
    cat > "$file" <<PY
import os
import sys

os.environ["KAZI_ONLINE"] = "1"
sys.path.insert(0, "$here")

from kazi import create_app

application = create_app()
PY
    echo "Done. Press the green Reload button on the Web tab."
    echo "Your setup code is: $(cat instance/setup_code)" ;;

  address)
    [[ "$2" =~ ^https://[A-Za-z0-9.-]+/?$ ]] || { echo "Use: bash online.sh address https://your-name.vercel.app"; exit 1; }
    echo "${2%/}" > instance/public_address
    echo "Links and door codes now use ${2%/}"
    reload ;;

  update)
    git pull --ff-only && venv/bin/pip install -q --no-cache-dir -r requirements.txt && reload ;;

  backup)
    mkdir -p "$HOME/backups"
    copy="$HOME/backups/kazi-$(date +%Y-%m-%d-%H%M).tar.gz"
    venv/bin/python - "$copy" <<'PY'
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as folder, tarfile.open(sys.argv[1], "w:gz") as tar:
    for path in sorted(Path("instance").rglob("*.db")):
        copy = Path(folder, path.name)
        old, new = sqlite3.connect(path), sqlite3.connect(copy)
        old.backup(new)
        old.close()
        new.close()
        tar.add(copy, path)
PY
    chmod 600 "$copy"; echo "Saved $copy" ;;

  companies)
    KAZI_ONLINE=1 venv/bin/python -m kazi.tools companies ;;

  reset)
    KAZI_ONLINE=1 venv/bin/python -m kazi.tools reset "$2" ;;

  signup)
    case "$2" in
      off) touch instance/signup_off; echo "New businesses can't register now." ;;
      on) rm -f instance/signup_off; echo "New businesses can register." ;;
      *) echo "Use: bash online.sh signup on, or signup off" ;;
    esac ;;

  *) echo "Use: bash online.sh vercel, setup, finish, address, update, backup, companies, reset or signup" ;;
esac
