"""Hardware sensor backend for Linfo.

Design rules:
- No root required. Everything here reads world-readable sources
  (psutil / hwmon via psutil, nvidia-smi). RAM frequency via dmidecode
  needs root, so it is read once, cached, and silently skipped when
  unavailable instead of prompting every poll.
- One nvidia-smi invocation per poll for all GPU metrics.
- Every getter degrades to "Unknown" instead of raising, so a missing
  GPU/driver/tool never takes the app down.
"""

import platform
import re
import shutil
import subprocess

import psutil

UNKNOWN = "Unknown"

# All GPU fields fetched in a single nvidia-smi call, in order.
_GPU_QUERY_FIELDS = [
    "temperature.gpu",
    "utilization.gpu",
    "utilization.memory",
    "clocks.gr",
    "clocks.mem",
    "memory.used",
    "memory.total",
    "fan.speed",
    "power.draw",
]
_GPU_KEYS = [
    "GPU Temperature",
    "GPU Usage",
    "GPU Memory Controller Usage",
    "GPU Core Frequency",
    "GPU Memory Frequency",
    "GPU Memory Usage",
    "GPU Memory",
    "GPU Fan Speed",
    "GPU Power",
]

UNITS = {
    "CPU Usage": "%",
    "CPU Frequency": "MHz",
    "CPU Temperature": "°C",
    "RAM Usage": "%",
    "RAM Used": "GiB",
    "Swap Usage": "%",
    "GPU Usage": "%",
    "GPU Memory Controller Usage": "%",
    "RAM Frequency": "MT/s",
    "GPU Temperature": "°C",
    "GPU Throttle Temperature": "°C",
    "GPU Core Frequency": "MHz",
    "GPU Memory Frequency": "MHz",
    "GPU Memory": "MiB",
    "GPU Memory Usage": "MiB",
    "GPU Fan Speed": "%",
    "GPU Fan Speed RPM": "RPM",
    "GPU Power": "W",
}

HISTORY_LIMIT = 300  # samples kept per metric (~5 min at 1s polling)


def _run(cmd, timeout=5):
    """Run a command, return stdout or None on any failure."""
    try:
        return subprocess.check_output(
            cmd, text=True, stderr=subprocess.DEVNULL, timeout=timeout
        )
    except Exception:
        return None


class Sensor:
    """Fetches and tracks hardware stats with min/max/avg history."""

    def __init__(self):
        self.stats = {}
        self.units = dict(UNITS)
        self._ram_frequency = self._read_ram_frequency()  # once, cached
        self._gpu_fan_list = None  # built lazily, X11/nvidia-settings only
        self.component_names = {
            "CPU": self._cpu_name(),
            "GPU": UNKNOWN,
        }
        self._gpu_static_done = False
        self._throttle_done = False
        # Prime psutil's cpu_percent so the first real reading is valid.
        psutil.cpu_percent(interval=None)

    # -- history ------------------------------------------------------
    def _record(self, key, value):
        if value is None or value == UNKNOWN:
            return
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        history = self.stats.setdefault(key, [])
        history.append(value)
        if len(history) > HISTORY_LIMIT:
            del history[: len(history) - HISTORY_LIMIT]

    # -- static info --------------------------------------------------
    def _cpu_name(self):
        out = _run(["lscpu"])
        if out:
            for line in out.splitlines():
                if line.startswith("Model name:"):
                    return line.split(":", 1)[1].strip()
        return platform.processor() or UNKNOWN

    def _read_ram_frequency(self):
        """Configured RAM speed via dmidecode. Needs root; never prompts.

        Returns the max configured speed in MT/s, or UNKNOWN. Called once
        at startup — RAM speed does not change while the machine runs.
        """
        if not shutil.which("dmidecode"):
            return UNKNOWN
        out = _run(["dmidecode", "-t", "17"])
        if not out:
            return UNKNOWN
        frequencies = []
        for line in out.splitlines():
            if "Configured Memory Speed:" in line or "Configured Clock Speed:" in line:
                match = re.search(r"(\d+)", line.split(":", 1)[1])
                if match:
                    frequencies.append(int(match.group(1)))
        return max(frequencies) if frequencies else UNKNOWN

    # -- CPU / RAM ----------------------------------------------------
    def _cpu_temperature(self):
        try:
            temps = psutil.sensors_temperatures()
        except Exception:
            return UNKNOWN
        for name in ("k10temp", "coretemp", "cpu_thermal", "zenpower"):
            entries = temps.get(name)
            if entries:
                # Prefer the package/Tctl reading over per-core CCDs.
                for entry in entries:
                    if entry.label and entry.label.lower() in ("tctl", "tdie", "package id 0"):
                        return entry.current
                readings = [e.current for e in entries if e.current is not None]
                if readings:
                    return max(readings)
        return UNKNOWN

    # -- GPU ----------------------------------------------------------
    def _poll_gpu(self):
        """One nvidia-smi call for every GPU metric."""
        if not shutil.which("nvidia-smi"):
            return
        out = _run([
            "nvidia-smi",
            f"--query-gpu={','.join(_GPU_QUERY_FIELDS)}",
            "--format=csv,noheader,nounits",
        ])
        if not out:
            return
        values = [v.strip() for v in out.strip().splitlines()[0].split(",")]
        for key, value in zip(_GPU_KEYS, values):
            if value not in ("[N/A]", "N/A", ""):
                self._record(key, value)
        if not self._gpu_static_done:
            self._gpu_static_done = True
            name = _run(["nvidia-smi", "--query-gpu=name",
                         "--format=csv,noheader"])
            if name:
                self.component_names["GPU"] = name.strip()

    def _poll_gpu_fans_rpm(self):
        """Per-fan RPM via nvidia-settings. X11 only; silently skipped
        on Wayland or when the tool is missing."""
        if not shutil.which("nvidia-settings"):
            return
        if self._gpu_fan_list is None:
            self._gpu_fan_list = []
            for idx in range(8):
                out = _run(["nvidia-settings", "-q", f"[fan:{idx}]/GPUCurrentFanSpeedRPM"])
                if out and re.search(r":\s*(\d+)\.", out):
                    self._gpu_fan_list.append(idx)
                else:
                    break
        for idx in self._gpu_fan_list:
            out = _run(["nvidia-settings", "-q", f"[fan:{idx}]/GPUCurrentFanSpeedRPM"])
            if out:
                match = re.search(r":\s*(\d+)\.", out)
                if match:
                    self._record(f"GPU Fan Speed RPM {idx}", int(match.group(1)))

    def _gpu_throttle_temperature(self):
        if self._throttle_done or not shutil.which("nvidia-settings"):
            return
        self._throttle_done = True  # static value; read once
        out = _run(["nvidia-settings", "-q", "[gpu:0]/GPUSlowdownTempThreshold"])
        if out:
            match = re.search(r":\s*(\d+)\.", out)
            if match:
                self._record("GPU Throttle Temperature", int(match.group(1)))

    def _poll_hwmon(self):
        """Direct hwmon reads psutil doesn't surface well: per-CCD CPU
        temps, DDR5 DIMM temps (spd5118), NVMe composite, iGPU edge.
        All world-readable, no root."""
        import glob
        import os
        counters = {}
        for base in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            try:
                with open(os.path.join(base, "name")) as f:
                    chip = f.read().strip()
            except OSError:
                continue
            if chip not in ("k10temp", "spd5118", "nvme", "amdgpu"):
                continue
            for path in sorted(glob.glob(os.path.join(base, "temp*_input"))):
                label_path = path.replace("_input", "_label")
                label = ""
                try:
                    with open(label_path) as f:
                        label = f.read().strip()
                except OSError:
                    pass
                try:
                    with open(path) as f:
                        value = int(f.read().strip()) / 1000.0
                except (OSError, ValueError):
                    continue
                if chip == "k10temp" and label.startswith("Tccd"):
                    key = f"CPU {label} Temperature"
                elif chip == "spd5118":
                    counters["dimm"] = counters.get("dimm", 0) + 1
                    key = f"RAM DIMM {counters['dimm']} Temperature"
                elif chip == "nvme" and label == "Composite":
                    counters["nvme"] = counters.get("nvme", 0) + 1
                    key = f"NVMe {counters['nvme']} Temperature"
                elif chip == "amdgpu" and label == "edge":
                    key = "iGPU Temperature"
                else:
                    continue
                self.units.setdefault(key, "°C")
                self._record(key, value)

    # -- main poll ----------------------------------------------------
    def update_all(self):
        self._record("CPU Usage", psutil.cpu_percent(interval=None))

        freq = psutil.cpu_freq()
        if freq:
            self._record("CPU Frequency", freq.current)
        for i, core in enumerate(psutil.cpu_freq(percpu=True) or []):
            self._record(f"Core {i} Frequency", core.current)

        self._record("CPU Temperature", self._cpu_temperature())
        vm = psutil.virtual_memory()
        self._record("RAM Usage", vm.percent)
        self._record("RAM Used", vm.used / 1024**3)
        self._record("Swap Usage", psutil.swap_memory().percent)
        self._poll_hwmon()
        self._record("RAM Frequency", self._ram_frequency)

        self._poll_gpu()
        self._poll_gpu_fans_rpm()
        self._gpu_throttle_temperature()

    # -- reporting ----------------------------------------------------
    def snapshot(self):
        """Current values as {metric: (value, unit)} for CLI/JSON use."""
        result = {}
        for key in sorted(self.stats):
            values = self.stats[key]
            if values:
                unit = "MHz" if key.startswith("Core ") else self.units.get(key, "")
                result[key] = (values[-1], unit)
        return result

    def summary(self):
        """Min/max/avg/current per metric."""
        result = {}
        for key in sorted(self.stats):
            values = self.stats[key]
            if values:
                result[key] = {
                    "min": min(values),
                    "max": max(values),
                    "avg": sum(values) / len(values),
                    "current": values[-1],
                    "unit": "MHz" if key.startswith("Core ") else self.units.get(key, ""),
                }
        return result


# Backwards-compatible alias (old name was lowercase).
sensor = Sensor
