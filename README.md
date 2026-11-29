# halogentop

Live TUI memory monitor for the **AMD Strix Halo** (e.g. Ryzen AI Max 395, 128 GiB unified memory) running the **Halogen Flash server** (`flash_serve`).

Strix Halo's unified memory architecture makes "how much memory is actually free?" a tricky question. `free` and `htop` lie to you when a huge n-gram table lives in the OS page cache and model weights are file-backed. `halogentop` cuts through that and shows what the GPU and the Halogen server are *really* doing.

## What it shows

| Panel | Meaning |
|-------|---------|
| **GPU Compute** | GPU busy %, current SM clock (MHz), and temperature from `gpu_busy_percent`, `pp_dpm_sclk`, and hwmon. |
| **GPU GTT Pool** | GTT (GPU Translation Table) aperture usage — where the KV cache and compute buffers land — from `mem_info_gtt_used/total`. |
| **True Used RAM** | Real memory pressure: total minus available, with file-backed weight pages excluded, so you see what's actually committed (weights + GTT + OS/apps). |
| **N-gram Cache** | How much of the ~47.7 GiB n-gram table is resident in the OS page cache — the trick that keeps a huge model + big n-gram cache coexisting. |
| **Pinned Weights / Swap** | Server RSS, file-backed (Pss_File) weight pages, system swap used, and the server's own SwapPss. |

The server is detected by scanning `/proc` for a process whose cmdline contains `flash_serve`.

## Requirements

- Linux with an AMD GPU driver exposing `/sys/class/drm/card*/device/` sensors (`mem_info_gtt_used`, `gpu_busy_percent`, `pp_dpm_sclk`) — i.e. amdgpu on Strix Halo.
- Python 3 with the standard library only (`curses` ships with most distros; on Fedora: `python3`).
- No root needed — all sources are world-readable sysfs/procfs files.

## Usage

```bash
./halogentop.py            # refresh every 2s
./halogentop.py -n 0.5     # refresh every 500ms
```

Controls:
- `q` / `Esc` — quit
- `r` — force re-scan of the server process RSS/weight stats

## Interpretation tips

- **True Free Headroom** is the number to watch before loading a bigger model or longer context: it discounts file-backed weight pages that the kernel can evict under pressure.
- If **N-gram Cache** is near 100%, the n-gram table is fully resident and hits will be fast. If it drops, the table is being evicted and you'll feel it in latency.
- **GTT pool** climbing steadily is your KV cache growing with context; watch it if you plan to raise `--ctx-size`.

## Disclaimer

Built for Ross's Strix Halo lab box. Metrics paths are amdgpu/procfs-specific; other hardware will show zeros rather than crash.
