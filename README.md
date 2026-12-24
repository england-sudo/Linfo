# Linfo

**Linfo** is a hardware monitoring tool for Linux, built with Python and
PyQt6. It shows real-time CPU, GPU, RAM, and storage stats in an
HWiNFO-style sensor tree — Current / Minimum / Maximum / Average —
with system-tray integration and dark/light themes. No root required.

---

## Features

- Real-time CPU usage, frequency (with per-core breakdown), Tctl and
  per-CCD temperatures
- NVIDIA GPU usage, temperature, clocks, power, memory, fan % and
  per-fan RPM, throttle temperature
- RAM usage/used, swap, and DDR5 DIMM temperatures (spd5118)
- NVMe composite temperatures, iGPU temperature
- Adjustable polling interval, dark & light themes
- Works on X11 and Wayland (Qt tray; AyatanaAppIndicator when present)
- Headless CLI for scripting and sensor checks — no GUI needed

Sensors are read from world-readable sources only (psutil, hwmon,
`nvidia-smi`). Anything unavailable on your system is silently skipped
rather than erroring.

---

## Installation

```bash
git clone https://github.com/england-sudo/Linfo.git
cd Linfo
python3 install.py
```

`install.py` creates a `.venv` next to the script, installs
dependencies into it (no root, no system pip — safe on
externally-managed distros), writes a desktop entry, and launches the
app. Re-running it refreshes everything. Use `--no-launch` to install
without starting the GUI.

Optional system tools, used when present and skipped when not:
`nvidia-smi` (GPU stats), `nvidia-settings` (per-fan RPM),
`dmidecode` (RAM speed; needs root to read, so usually skipped),
PyGObject + AyatanaAppIndicator (alternative Wayland tray).

---

## Usage

GUI:
```bash
.venv/bin/python hwtop.py
```
Or launch "Linfo" from your app menu. Closing the window minimizes to
the tray; quit from the tray menu or File → Exit.

CLI (no GUI, no root):
```bash
.venv/bin/python cli.py              # one snapshot
.venv/bin/python cli.py --json       # JSON snapshot
.venv/bin/python cli.py --watch 1    # refresh every second
.venv/bin/python cli.py --samples 10 # min/max/avg summary
# equivalently: .venv/bin/python hwtop.py --cli --json
```

---

## Configuration

Settings → Preferences: theme, polling interval, per-core view,
start minimized to tray. View menu toggles per-core frequencies and
expand/collapse all. Min/Max/Average cover a rolling window of the
last 300 samples.

---

## Roadmap

- [ ] Graphing history for metrics
- [ ] Export stats to CSV or JSON from the GUI
- [ ] Alerts on high temperatures
- [ ] AMD/Intel discrete GPU support beyond `nvidia-smi`
- [ ] CPU package power (RAPL is root-only on most kernels)

---

## License

MIT License — Copyright (c) 2025 Alex England

## Author

Developed by [Alex England](https://github.com/england-sudo)
