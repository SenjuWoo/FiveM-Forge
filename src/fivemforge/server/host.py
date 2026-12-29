"""The files a machine needs to run a server by itself. Windows: a script for the daily backup (`daily`). Linux: a service, a daily
backup, and the commands a person types there (`linux`).

One layout for Linux, so that an update replaces the program and nothing else:
  /srv/fivem/server   the server build          /srv/fivem/data      server.cfg, secrets.cfg, resources/
  /srv/fivem/txData   the data of txAdmin       /srv/fivem-backups   backups, copied off the machine from there
Written from the documentation and the start script of the build. No systemd was at hand to run them.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..util import ROOT, ForgeError, is_checkout, write_text

DAILY = r"""@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem One backup of the server into this folder, written down in backup.log. Written by FiveM-Forge.
rem A second place, best on another machine: put its folder behind the = sign, such as \\nas\fivem
set "COPY="

cd /d "%~dp0"
echo ---- %DATE% %TIME% >> backup.log
call {forge} {call} >> backup.log 2>&1
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" goto failed
if not defined COPY exit /b 0
robocopy . "%COPY%" *.zip /R:2 /W:10 /NP /NJH >> backup.log 2>&1
set "RESULT=%ERRORLEVEL%"
rem robocopy answers 0 to 7 when all went well
if %RESULT% LSS 8 exit /b 0
:failed
echo FAILED with exit code %RESULT% >> backup.log
exit /b %RESULT%
"""

FILES = {
    "fivem.service": """[Unit]
Description=FiveM server under txAdmin
After=network-online.target mariadb.service
Wants=network-online.target

[Service]
User=fivem
WorkingDirectory=/srv/fivem/server
# Outside of the build folder: an update replaces that folder.
Environment=TXHOST_DATA_PATH=/srv/fivem/txData
ExecStart=/bin/bash /srv/fivem/server/run.sh
# Without txAdmin: WorkingDirectory=/srv/fivem/data and run.sh +exec server.cfg
Restart=on-failure
RestartSec=10
KillSignal=SIGINT
TimeoutStopSec=60
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
""",
    "fivem-backup.service": """[Unit]
Description=Backup of the FiveM server
After=mariadb.service

[Service]
Type=oneshot
User=fivem
ExecStart=/opt/fivem-forge/fivemforge server backup /srv/fivem/data --txdata /srv/fivem/txData --out /srv/fivem-backups --keep 14
""",
    "fivem-backup.timer": """[Unit]
Description=Backup of the FiveM server every morning

[Timer]
OnCalendar=*-*-* 05:00:00
Persistent=true

[Install]
WantedBy=timers.target
""",
}
STEPS = [
    "a user of its own, without a login shell: useradd --system --home-dir /srv/fivem --shell /usr/sbin/nologin fivem",
    "folders /srv/fivem/server, /srv/fivem/data, /srv/fivem/txData and /srv/fivem-backups, owned by fivem: "
    "chown -R fivem:fivem /srv/fivem /srv/fivem-backups",
    "the build: tar -xJf fx.tar.xz -C /srv/fivem/server",
    "the server folder into /srv/fivem/data, then chmod 600 /srv/fivem/data/secrets.cfg",
    "MariaDB with a database and a user that owns only this database; the login goes into secrets.cfg",
    "the forge into /opt/fivem-forge (Python 3.12 or newer); the backup uses it",
    "copy the three files to /etc/systemd/system, then systemctl daemon-reload",
    "systemctl enable --now fivem.service fivem-backup.timer",
    "one backup by hand: systemctl start fivem-backup.service, then journalctl -u fivem-backup.service",
    "firewall: 30120 TCP and UDP open, 40120 (txAdmin) and 3306 (database) closed to the outside",
]


def daily(server: Path, at: str, out: str | None, keep: int | None, txdata: str | None, without: list[str]) -> dict:
    """The script that makes this backup, and the line a person types once so that Windows runs it every day."""
    if os.name != "nt":
        raise ForgeError("--daily writes a script for Windows", "on Linux a timer does it", next="fivemforge server linux --out deploy")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise ForgeError(f"--daily {at} is no time", "hours and minutes, such as --daily 05:00")
    if not out or out.lower().endswith(".zip"):
        raise ForgeError("--daily needs the folder for the backups", "--out <folder on another disk>")
    folder, keep = Path(out).resolve(), keep or 14
    if folder.is_relative_to(server.resolve()):
        raise ForgeError(f"{folder} is inside the server folder and would be saved with it", "--out <folder outside of it>, best on another disk")
    script = folder / "backup.cmd"
    if script.exists() and "Written by FiveM-Forge" not in script.read_text("utf-8", "replace"):
        raise ForgeError(f"{script} exists and is not from the forge", "name another folder")
    call = ["server", "backup", f'"{server.resolve()}"', "--out", ".", "--keep", str(keep)]
    call += ["--txdata", f'"{Path(txdata).resolve()}"'] if txdata else []
    call += [x for w in without for x in ("--without", w)]
    forge = f'"{ROOT / "fivemforge.cmd"}"' if is_checkout() else "fivemforge"
    text = DAILY.replace("{forge} {call}", f"{forge} {' '.join(call)}".replace("%", "%%%%"))  # `call` reads the line a second time
    write_text(script, text.replace("\n", "\r\n"))
    return {
        "script": str(script),
        "keeps": keep,
        "a_person_must": [
            f"run the script once and read {folder / 'backup.log'}",
            f'register it, once: schtasks /create /tn "FiveM backup {server.name}" /sc daily /st {at} /tr "\\"{script}\\""',
            "look at the task in the Task Scheduler: whether it also runs while nobody is logged on is a setting of the task",
            "put the folder of another machine behind COPY= in the script: a copy on the same disk is no backup",
        ],
        "not_checked": "the forge makes no backup now and registers no task",
        "next": "fivemforge server restore <a new folder> --from <the zip of the first run>",
    }


def linux(out: str | None) -> dict:
    if not out:
        raise ForgeError("no folder to write to", "--out <folder>", next="fivemforge server linux --out deploy")
    folder = Path(out).resolve()
    clash = [n for n in FILES if (folder / n).exists()]
    if clash:
        raise ForgeError(f"{folder} already has {', '.join(clash)}", "name another folder, or delete them")
    for name, text in FILES.items():
        write_text(folder / name, text)
    return {
        "folder": str(folder),
        "files": list(FILES),
        "a_person_must": STEPS,
        "update": "systemctl stop fivem; sudo -u fivem /opt/fivem-forge/fivemforge server update /srv/fivem/server; systemctl start fivem",
        "not_checked": "these files were not run: this forge was tested on Windows",
        "next": "fivemforge guide production",
    }
