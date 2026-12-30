# ESP32-S3 N16R8 Diagnostics Dashboard

A live web dashboard for the **Hosyond ESP32-S3 development board (N16R8)** —
built on [MicroPython](https://micropython.org) with **zero frameworks and zero
build steps**. The whole server is a single Python file (~15 KB) served over
the board's own Wi-Fi.

![Dashboard](docs/dashboard.png)

*Board: Hosyond 3-pack ESP32-S3 "N16R8" dev kit (Amazon ASIN B0F5QCK6X5),
carrying an ESP32-S3-WROOM-1-N16R8 module. Dual USB-C: native
USB-Serial-JTAG + CH343 UART bridge.*

## Features

- 🌡️ **MCU temperature** from the internal sensor (`esp32.mcu_temperature()`),
  color-coded with a live sparkline
- 🧠 **Memory breakdown** — internal SRAM heap *and* the dedicated 8 MB
  PSRAM heap region (`esp32.idf_heap_info()`), each with a usage bar
- 💾 **Live hardware facts** — flash size (`esp.flash_size()`), CPU frequency
  (`machine.freq()`)
- 📶 **Network** — mode, IP, RSSI signal bars, and an on-demand Wi-Fi scan
  sorted by signal strength
- 🔬 **Silicon identity** — `machine.unique_id()`, Wi-Fi MAC, and the last
  reset cause (power-on / hardware / software / deep-sleep / watchdog)
- 🔘 **BOOT button live indicator** (GPIO0) — press it, watch the page
- ✅ **One-click PSRAM test** — allocates and verifies a 1 MB buffer

## Hardware

| Component | Spec |
|---|---|
| SoC | ESP32-S3 (QFN56), dual-core Xtensa LX7 @ 240 MHz |
| SRAM | 512 KB |
| Flash | 16 MB (quad SPI) |
| PSRAM | 8 MB (**octal** SPI) |
| Wireless | Wi-Fi 2.4 GHz, Bluetooth 5.0 LE* |
| USB | 2× USB-C — native USB + CH343 UART (auto-reset to bootloader) |

\* Bluetooth is in the silicon but not exposed by mainline MicroPython.

## Endpoints

| Path | Description |
|---|---|
| `/` | Dashboard (auto-updates every 3 s via `fetch`) |
| `/api` | All diagnostics as JSON |
| `/psram` | Allocate + verify a 1 MB PSRAM buffer |
| `/scan` | Wi-Fi scan, sorted by RSSI |
| `/reboot` | Soft-reset the board |

## Quick start

### 1. Flash MicroPython — use the **SPIRAM_OCT** build!

> ⚠️ The plain `ESP32_GENERIC_S3` build does **not** initialize the N16R8's
> octal PSRAM. Use `ESP32_GENERIC_S3-SPIRAM_OCT`:

```bash
# board appears as /dev/ttyACM1 (COM port) thanks to the CH343 auto-reset
esptool --chip esp32s3 --port /dev/ttyACM1 erase-flash
esptool --chip esp32s3 --port /dev/ttyACM1 write-flash 0x0 \
    ESP32_GENERIC_S3-SPIRAM_OCT-<version>.bin
```

Get the firmware from <https://micropython.org/download/ESP32_GENERIC_S3/>.

### 2. Copy the server to the board

With [ampy](https://github.com/adafruit/ampy), WebREPL, or the bundled
serial deploy tool (checksum-verified, works on stock MicroPython — no
`base64` module required on the board):

```bash
python3 tools/deploy.py /dev/ttyACM1 diag_server.py
python3 tools/deploy.py /dev/ttyACM1 main.py
```

`main.py` launches the server automatically at every boot.

### 3. Connect

No configuration needed — the board opens an access point:

- Wi-Fi: **`ESP32S3-Diagnostics`** (open network)
- Browser: **http://192.168.4.1**

### Optional: join your Wi-Fi instead

Create `wifi.json` on the board:

```json
{"ssid": "your-2.4ghz-network", "password": "your-password"}
```

Reboot; the board joins as a station (2.4 GHz only) and falls back to AP
mode if the connection fails. The station IP is printed on the serial
console at boot and shown on the dashboard.

## Deployment tool notes

`tools/deploy.py` writes files over the serial REPL in verified chunks
(length + byte-sum checked on the board). It exists because stock
MicroPython builds lack `base64`, and long single-line pastes can corrupt
in the REPL's line editor.

## Gotchas learned the hard way

- **Always `f.close()` file writes on the board** — unclosed writes are
  lost on reset (littlefs buffering).
- **Pop `sys.modules` before re-importing** after editing a module — stale
  entries survive across REPL sessions.
- **`wlan.scan()` requires the STA interface active** even when serving as
  an access point.
- **Run the server under `if __name__ == "__main__"`** or importing it from
  the REPL blocks forever in `accept()`.

## Security

The AP is **open and unauthenticated**, and the server has no auth of any
kind. This is a homelab/diagnostic toy — do not expose it to anything
untrusted, and never commit a real `wifi.json`.

## License

MIT — see [LICENSE](LICENSE).

*Not affiliated with Hosyond, Espressif, or the MicroPython project.*