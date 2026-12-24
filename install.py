#!/usr/bin/env python3
"""Install Linfo for the current user. No root, no system pip.

Creates a venv next to this script (.venv), installs requirements into
it, writes a desktop entry pointing at the venv interpreter, and copies
the icon. Safe to re-run: everything is refreshed, nothing is skipped
just because it already exists.

    python3 install.py            # install, then launch the GUI
    python3 install.py --no-launch
"""

import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VENV_DIR = os.path.join(BASE_DIR, ".venv")
VENV_PYTHON = os.path.join(VENV_DIR, "bin", "python")
APP_NAME = "linfo"
LOCAL_APPS_PATH = os.path.expanduser("~/.local/share/applications")
ICON_TARGET_PATH = os.path.expanduser(f"~/.local/share/icons/{APP_NAME}.svg")


def resource_path(relative_path):
    return os.path.join(BASE_DIR, relative_path)


def ensure_venv():
    if not os.path.exists(VENV_PYTHON):
        print(f"Creating venv at {VENV_DIR} ...")
        subprocess.check_call([sys.executable, "-m", "venv", VENV_DIR])
    print("Installing requirements into venv ...")
    subprocess.check_call([
        VENV_PYTHON, "-m", "pip", "install", "--upgrade",
        "-r", resource_path("requirements.txt"),
    ])


def ensure_icon():
    source = resource_path("icon.svg")
    if os.path.exists(source):
        os.makedirs(os.path.dirname(ICON_TARGET_PATH), exist_ok=True)
        with open(source, "rb") as src, open(ICON_TARGET_PATH, "wb") as dst:
            dst.write(src.read())
        print(f"Copied icon to {ICON_TARGET_PATH}")
    else:
        print("Warning: icon.svg not found. Icon will not appear in launcher.")


def ensure_desktop_entry():
    os.makedirs(LOCAL_APPS_PATH, exist_ok=True)
    desktop_path = os.path.join(LOCAL_APPS_PATH, f"{APP_NAME}.desktop")
    content = f"""[Desktop Entry]
Type=Application
Name=Linfo
Comment=Linux Hardware Monitor
Exec="{VENV_PYTHON}" "{resource_path('hwtop.py')}"
Icon={ICON_TARGET_PATH}
Terminal=false
Categories=Utility;
"""
    with open(desktop_path, "w") as f:
        f.write(content)
    os.chmod(desktop_path, 0o755)
    print(f"Desktop entry written to {desktop_path}")


def launch():
    os.execv(VENV_PYTHON, [VENV_PYTHON, resource_path("hwtop.py")])


if __name__ == "__main__":
    ensure_venv()
    ensure_icon()
    ensure_desktop_entry()
    print("Installed. CLI check:  .venv/bin/python cli.py")
    if "--no-launch" not in sys.argv:
        launch()
