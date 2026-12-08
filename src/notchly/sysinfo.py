"""Uso do sistema (CPU, memória, disco, GPU, processos) lido do /proc, sem dependências."""

import os
import shutil
import subprocess
import time
from pathlib import Path

from . import mac, system, windows
from .config import clean_env

PROC = Path("/proc")
TOP_PROCESSES = 5


def _cpu_times():
    fields = (PROC / "stat").read_text().splitlines()[0].split()[1:]
    values = [int(x) for x in fields]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def _process_ticks():
    ticks = {}
    for entry in PROC.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        name = stat[stat.index("(") + 1:stat.rindex(")")]
        rest = stat[stat.rindex(")") + 2:].split()
        try:
            ticks[entry.name] = (name, int(rest[11]) + int(rest[12]), int(rest[21]))
        except (IndexError, ValueError):
            continue
    return ticks


def _meminfo():
    info = {}
    for line in (PROC / "meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        parts = value.split()
        if parts:
            info[key] = int(parts[0]) * 1024
    return info


def _cpu_model():
    try:
        for line in (PROC / "cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return " ".join(line.split(":", 1)[1].split())
    except OSError:
        pass
    return ""


def _cpu_temp():
    """Temperatura do processador pelos sensores hwmon (k10temp, coretemp, zenpower)."""
    for hwmon in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            name = (hwmon / "name").read_text().strip()
        except OSError:
            continue
        if name not in ("k10temp", "coretemp", "zenpower", "cpu_thermal"):
            continue
        for sensor in sorted(hwmon.glob("temp*_input")):
            try:
                return int(sensor.read_text()) / 1000
            except (OSError, ValueError):
                continue
    return None


def _gpus():
    if not shutil.which("nvidia-smi"):
        return []
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3, env=clean_env(),
            **windows.hidden()).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        try:
            gpus.append({"name": parts[0], "util": float(parts[1]), "mem_used": float(parts[2]) * 2**20,
                         "mem_total": float(parts[3]) * 2**20, "temp": float(parts[4])})
        except ValueError:
            continue
    return gpus


def _disks():
    seen, disks = set(), []
    for mount in ("/", "/home", str(Path.home())):
        try:
            st = os.statvfs(mount)
        except OSError:
            continue
        if st.f_fsid in seen and mount != "/":
            continue
        seen.add(st.f_fsid)
        total = st.f_blocks * st.f_frsize
        used = total - st.f_bfree * st.f_frsize
        if total and not any(d["total"] == total and d["used"] == used for d in disks):
            disks.append({"mount": mount, "used": used, "total": total})
    return disks


def _uptime():
    seconds = int(float((PROC / "uptime").read_text().split()[0]))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    return (f"{days}d " if days else "") + f"{hours}h{rest // 60:02d}"


def snapshot(interval=0.5):
    """Foto do uso atual. CPU e processos são medidos durante `interval` segundos."""
    if system.MAC:
        return mac.snapshot(TOP_PROCESSES)
    if system.WINDOWS:
        return windows.snapshot(TOP_PROCESSES, _gpus)
    total1, idle1 = _cpu_times()
    procs1 = _process_ticks()
    time.sleep(interval)
    total2, idle2 = _cpu_times()
    procs2 = _process_ticks()
    cores = os.cpu_count() or 1
    elapsed = max(total2 - total1, 1)
    cpu_percent = 100.0 * (1 - (idle2 - idle1) / elapsed)

    page = os.sysconf("SC_PAGE_SIZE")
    top = []
    for pid, (name, ticks, rss_pages) in procs2.items():
        before = procs1.get(pid)
        delta = ticks - before[1] if before and before[0] == name else 0
        # % do processador inteiro (mesma escala da barra de CPU)
        top.append({"name": name, "cpu": 100.0 * delta / elapsed, "rss": rss_pages * page})
    top.sort(key=lambda p: (p["cpu"], p["rss"]), reverse=True)

    mem = _meminfo()
    total_mem = mem.get("MemTotal", 0)
    load = os.getloadavg()
    return {
        "cpu": {"percent": max(0.0, min(cpu_percent, 100.0)), "cores": cores, "model": _cpu_model(),
                "temp": _cpu_temp()},
        "memory": {"used": total_mem - mem.get("MemAvailable", 0), "total": total_mem},
        "swap": {"used": mem.get("SwapTotal", 0) - mem.get("SwapFree", 0), "total": mem.get("SwapTotal", 0)},
        "gpus": _gpus(),
        "disks": _disks(),
        "top": top[:TOP_PROCESSES],
        "uptime": _uptime(),
        "load": f"{load[0]:.2f} {load[1]:.2f} {load[2]:.2f}",
    }


def vitals():
    """Só o que os alertas usam, sem listar processos: % de memória e disco, temperaturas."""
    temps = []
    if system.MAC:
        total = mac._out(["/usr/sbin/sysctl", "-n", "hw.memsize"])
        used, total = mac.parse_vm_stat(mac._out(["/usr/bin/vm_stat"])), int(total) if total.isdigit() else 0
        disks = mac._disk()
    elif system.WINDOWS:
        memory = windows._memory()[0]
        used, total = memory["used"], memory["total"]
        disks = windows._disks()
    else:
        info = _meminfo()
        total = info.get("MemTotal", 0)
        used = total - info.get("MemAvailable", 0)
        disks = [d for d in _disks() if not os.statvfs(d["mount"]).f_flag & os.ST_RDONLY]
        cpu = _cpu_temp()
        if cpu is not None:
            temps.append(("CPU", cpu))
    if not system.MAC:
        temps += [("GPU", gpu["temp"]) for gpu in _gpus()]
    return {"memory": 100 * used / total if total else None,
            "disks": [(d["mount"], 100 * d["used"] / d["total"]) for d in disks if d["total"]],
            "temps": temps}


def _gb(value):
    return f"{value / 2**30:.1f} GB"


def describe(info):
    """Resumo em texto para o modelo falar."""
    lines = [f"CPU: {info['cpu']['percent']:.0f}% of {info['cpu']['cores']} threads"
             + (f", {info['cpu']['temp']:.0f} °C" if info["cpu"].get("temp") else "")]
    mem = info["memory"]
    if mem["total"]:
        lines.append(f"RAM: {_gb(mem['used'])} used of {_gb(mem['total'])} ({100 * mem['used'] / mem['total']:.0f}%)")
    swap = info["swap"]
    if swap["total"]:
        lines.append(f"Swap: {_gb(swap['used'])} of {_gb(swap['total'])}")
    for gpu in info["gpus"]:
        lines.append(f"GPU {gpu['name']}: {gpu['util']:.0f}% busy, VRAM {_gb(gpu['mem_used'])} of "
                     f"{_gb(gpu['mem_total'])}, {gpu['temp']:.0f} °C")
    for disk in info["disks"]:
        lines.append(f"Disk {disk['mount']}: {_gb(disk['used'])} used of {_gb(disk['total'])} "
                     f"({100 * disk['used'] / disk['total']:.0f}%)")
    if info["top"]:
        lines.append("Top processes: " + ", ".join(f"{p['name']} {p['cpu']:.0f}% CPU {_gb(p['rss'])}"
                                                   for p in info["top"]))
    lines.append(f"Uptime {info['uptime']}" + (f", load {info['load']}" if info["load"] else ""))
    return "\n".join(lines)
