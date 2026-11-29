#!/usr/bin/env python3
import argparse
import curses
import glob
import os
import re
import time


def read_int(path, default=0):
    try:
        with open(path, "r") as f:
            return int(f.read().strip())
    except Exception:
        return default


def find_gpu_card():
    for card in sorted(glob.glob("/sys/class/drm/card*")):
        if os.path.exists(os.path.join(card, "device", "mem_info_gtt_used")):
            return os.path.join(card, "device")
    return None


def find_hwmon(gpu_dev):
    if not gpu_dev:
        return None
    mons = sorted(glob.glob(os.path.join(gpu_dev, "hwmon", "hwmon*")))
    return mons[0] if mons else None


def get_halogen_pid():
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                with open(f"/proc/{entry}/cmdline", "rb") as f:
                    cmd = f.read().replace(b"\x00", b" ").decode("utf-8", "ignore")
                if "flash_serve" in cmd:
                    return int(entry)
            except Exception:
                continue
    return None


def get_pid_weights_kb(pid):
    rss_kb, pfile_kb, swap_kb = 0, 0, 0
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r") as f:
            for line in f:
                if line.startswith("Rss:"):
                    rss_kb = int(line.split()[1])
                elif line.startswith("Pss_File:"):
                    pfile_kb = int(line.split()[1])
                elif line.startswith("SwapPss:"):
                    swap_kb = int(line.split()[1])
    except Exception:
        pass
    return rss_kb, pfile_kb, swap_kb


def get_meminfo():
    info = {}
    with open("/proc/meminfo", "r") as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 2:
                info[parts[0].rstrip(":")] = int(parts[1])
    return info


def get_gpu_clock_mhz(gpu_dev):
    if not gpu_dev:
        return 0
    try:
        with open(os.path.join(gpu_dev, "pp_dpm_sclk"), "r") as f:
            for line in f:
                if "*" in line:
                    m = re.search(r"(\d+)\s*Mhz", line, re.IGNORECASE)
                    if m:
                        return int(m.group(1))
    except Exception:
        pass
    return 0


def draw_bar(stdscr, y, x, width, pct, color_pair, label_right=""):
    pct = max(0.0, min(100.0, pct))
    bar_w = max(10, width - len(label_right) - 3)
    filled = int(round((pct / 100.0) * bar_w))
    empty = bar_w - filled
    try:
        stdscr.addstr(y, x, "[", curses.A_BOLD)
        stdscr.addstr(y, x + 1, "|" * filled, curses.color_pair(color_pair) | curses.A_BOLD)
        stdscr.addstr(y, x + 1 + filled, " " * empty)
        stdscr.addstr(y, x + 1 + bar_w, f"] {label_right}", curses.A_BOLD)
    except curses.error:
        pass


def main(stdscr, interval):
    curses.curs_set(0)
    stdscr.timeout(int(max(50, interval * 1000)))
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN, -1)
    curses.init_pair(2, curses.COLOR_YELLOW, -1)
    curses.init_pair(3, curses.COLOR_RED, -1)
    curses.init_pair(4, curses.COLOR_CYAN, -1)
    curses.init_pair(5, curses.COLOR_MAGENTA, -1)

    gpu_dev = find_gpu_card()
    hwmon = find_hwmon(gpu_dev)

    cached_pid = None
    rss_kb, pfile_kb, swap_kb = 0, 0, 0
    ch = -1

    while True:
        if ch in (ord("q"), ord("Q"), 27):
            break

        pid = get_halogen_pid()

        if pid != cached_pid or ch in (ord("r"), ord("R")):
            cached_pid = pid
            if pid:
                rss_kb, pfile_kb, swap_kb = get_pid_weights_kb(pid)
            else:
                rss_kb, pfile_kb, swap_kb = 0, 0, 0

        mem = get_meminfo()
        total_gib = mem.get("MemTotal", 0) / 1048576.0
        avail_gib = mem.get("MemAvailable", 0) / 1048576.0
        cached_gib = mem.get("Cached", 0) / 1048576.0
        swap_total_gib = mem.get("SwapTotal", 0) / 1048576.0
        swap_free_gib = mem.get("SwapFree", 0) / 1048576.0

        rss_gib = rss_kb / 1048576.0
        pfile_gib = pfile_kb / 1048576.0
        gtt_used_gib = read_int(os.path.join(gpu_dev, "mem_info_gtt_used")) / 1073741824.0 if gpu_dev else 0.0
        gtt_total_gib = read_int(os.path.join(gpu_dev, "mem_info_gtt_total")) / 1073741824.0 if gpu_dev else 0.0
        gpu_busy = read_int(os.path.join(gpu_dev, "gpu_busy_percent")) if gpu_dev else 0
        gpu_mhz = get_gpu_clock_mhz(gpu_dev)
        temp_c = read_int(os.path.join(hwmon, "temp1_input")) / 1000.0 if hwmon else 0.0

        ngram_cache_gib = max(0.0, cached_gib - pfile_gib)
        true_free_gib = max(0.0, avail_gib - pfile_gib)
        true_used_gib = max(0.0, total_gib - true_free_gib)

        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()
        w = min(max_x - 2, 92)

        status_str = f"ONLINE (PID {pid})" if pid else "OFFLINE"
        status_col = 1 if pid else 3

        try:
            stdscr.addstr(0, 1, "halogentop", curses.color_pair(4) | curses.A_BOLD)
            stdscr.addstr(0, 13, "| Strix Halo Unified Memory Monitor | Server: ")
            stdscr.addstr(0, 57, status_str, curses.color_pair(status_col) | curses.A_BOLD)
            stdscr.addstr(1, 1, "-" * w)

            gpu_col = 1 if gpu_busy < 75 else (2 if gpu_busy < 92 else 3)
            stdscr.addstr(3, 1, f"GPU Compute ({gpu_mhz:4d} MHz | {temp_c:4.1f}°C)", curses.A_BOLD)
            draw_bar(stdscr, 4, 1, w, gpu_busy, gpu_col, f"{gpu_busy:5.1f}%")

            gtt_pct = (gtt_used_gib / gtt_total_gib * 100.0) if gtt_total_gib > 0 else 0.0
            stdscr.addstr(6, 1, "GPU GTT Pool (KV Cache & Compute Buffers)", curses.A_BOLD)
            draw_bar(stdscr, 7, 1, w, gtt_pct, 4, f"{gtt_used_gib:6.2f} / {gtt_total_gib:6.2f} GiB ({gtt_pct:4.1f}%)")

            ram_pct = (true_used_gib / total_gib * 100.0) if total_gib > 0 else 0.0
            ram_col = 1 if ram_pct < 80 else (2 if ram_pct < 92 else 3)
            stdscr.addstr(9, 1, "True Used RAM (Weights + GTT + OS/Apps)", curses.A_BOLD)
            draw_bar(stdscr, 10, 1, w, ram_pct, ram_col, f"{true_used_gib:6.2f} / {total_gib:6.2f} GiB ({ram_pct:4.1f}%)")

            ngram_target = 47.68
            ngram_pct = min(100.0, (ngram_cache_gib / ngram_target) * 100.0)
            stdscr.addstr(12, 1, "N-gram Cache (OS Page Cache vs 47.7 GiB Table)", curses.A_BOLD)
            draw_bar(stdscr, 13, 1, w, ngram_pct, 5, f"{ngram_cache_gib:6.2f} / {ngram_target:6.2f} GiB ({ngram_pct:4.1f}%)")

            stdscr.addstr(15, 1, "-" * w)
            stdscr.addstr(16, 1, f"Pinned Weights (RSS): {rss_gib:6.2f} GiB | True Free Headroom: {true_free_gib:6.2f} GiB", curses.A_BOLD)
            swap_used_gib = max(0.0, swap_total_gib - swap_free_gib)
            stdscr.addstr(17, 1, f"System Swap Used: {swap_used_gib:6.2f} GiB | Halogen SwapPss: {swap_kb/1048576.0:6.2f} GiB")
            stdscr.addstr(19, 1, f"Controls: [q] Quit [r] Force re-scan process RSS (Refresh: {interval:g}s)", curses.A_DIM)
        except curses.error:
            pass

        stdscr.refresh()
        ch = stdscr.getch()


def cli():
    parser = argparse.ArgumentParser(description="Live Strix Halo & Halogen Flash Server memory monitor")
    parser.add_argument("-n", "--interval", type=float, default=2.0, help="Refresh interval in seconds (default: 2.0)")
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("Interval must be greater than 0")
    curses.wrapper(main, args.interval)


if __name__ == "__main__":
    cli()
