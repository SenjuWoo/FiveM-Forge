#!/bin/sh
# Linux and macOS: finds Python and starts the installer. Run it with:  sh start-here.sh
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
for py in python3 python3.15 python3.14 python3.13 python3.12 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
    [ $# -gt 0 ] || set -- --ask
    exec "$py" -X utf8 "$root/src/start.py" --begin "$@"
  fi
done
echo "FiveM-Forge needs Python 3.12 or newer. One of these installs it, then run this again:"
case $(uname -s) in
  Darwin) echo "  brew install python            (Homebrew, https://brew.sh)"
          echo "  or the installer from https://www.python.org/downloads/macos/" ;;
  *) command -v apt-get >/dev/null 2>&1 && echo "  sudo apt install python3 python3-venv      (Ubuntu 24.04, Debian 13 or newer)"
     command -v dnf >/dev/null 2>&1 && echo "  sudo dnf install python3"
     command -v pacman >/dev/null 2>&1 && echo "  sudo pacman -S python"
     echo "  on an older system: https://docs.astral.sh/uv/ , then: uv python install 3.14" ;;
esac
exit 2
