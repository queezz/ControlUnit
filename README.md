[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

# ControlUnit

Raspberry Pi–based control and data-acquisition system for a plasma laboratory.
Logs vacuum and plasma parameters, controls gas flow via MFCs, and runs a
closed-loop PID on plasma current. Built and operated by one principal developer
over six years, with contributions from students and lab-mates passing through.

The box exists. It sits in a multi-chamber plasma lab. It is used today.

## Current status

| Function | State |
|---|---|
| ADC acquisition via I²C (AIO-32/0RA-IRC, 10 Hz) | **live** |
| ADC spoof warning: half the board held below ground | **built** (4.39.0, not yet on the rig); the Log says so, names Bd then Bu to check, and says when it clears; [channel map](docs/hardware/channel-map.md#when-half-the-board-reads-below-ground) |
| MFC gas control — H₂ + O₂ via DAC8532 | **live** |
| Plasma current PID via galvanically isolated MCP4725 | **live** (Apr 2026) |
| GPIO sync signal for external loggers (QMS, others) | **live** |
| Kikusui LAN voltage/current recording | **optional**, timestamped CSV with Qt and full WebUI readouts; [setup](docs/hardware/kikusui-lan.md) |
| LabKeeper current box over LAN | **optional**, found by discovery, its own CSV beside the run, shown beside Ip only once it answers; not yet wired on PIHTI; [setup](docs/hardware/current-box.md) |
| HV bias supply (Kikusui PWR401H) over LAN | **optional**, read only, its own CSV beside the run, shown only once it answers; needs `kikusui_hv.yml` on the Pi; [setup](docs/hardware/kikusui-hv.md) |
| Membrane temperature control via MAX6675 + SSR | dormant — migrated to NI/Windows |

Hardware: Raspberry Pi 4 (8 GB) + custom PCB.
Runs on-rig; also boots on Windows/macOS with dummy hardware stubs.

## Quick start

On the lab Pi:

```shell
python -m controlunit.main
```

`pigpiod` is started automatically. GPIO access requires the daemon to have
been started with appropriate permissions — on the rig this is handled by
`controlunit/start_gpio.py`.

Off-rig (Windows/macOS — GUI only, no hardware):

```shell
python -m controlunit.main
```

Missing hardware libraries (`pigpio`, `smbus`, `RPi.GPIO`, `spidev`) are
automatically replaced with no-op stubs from `controlunit/devices/dummy.py`.

## Web view

Add `--web` and the same process also answers a browser, so the rig can be
read from a laptop on the lab network:

```shell
python -m controlunit.main --web --host 127.0.0.1 --port 4187
```

It listens on loopback and port 4187 unless told otherwise, and it is
read-only: a Lab page showing this service, the PIHTI journal and the PIHTI
vacuum diagram with the state of each, plus `GET /api/health` for the two
neighbours to read back. The neighbours' addresses come from a `Neighbours:`
block in the machine-local `~/.controlunit/settings.yml`, which this
repository never carries. Without `--web` nothing about the program changes.

## Documentation

Full documentation is at **<https://queezz.github.io/ControlUnit/>**

| Page | Contents |
|---|---|
| [Home](https://queezz.github.io/ControlUnit/) | Overview and navigation |
| [Archaeology](https://queezz.github.io/ControlUnit/Archaeology/) | Forensic reconstruction of the full codebase history — primary technical reference |
| [Qt Threading](https://queezz.github.io/ControlUnit/architecture/qt-threading/) | Thread ownership, data flow, and shutdown safety diagrams |
| [Channel Map](https://queezz.github.io/ControlUnit/hardware/channel-map/) | ADC channels, signal names, conversion functions |
| [Related Projects](https://queezz.github.io/ControlUnit/ecosystem/related-projects/) | Ecosystem: echelle_spectra, pihtivacuum, TemperatureControl, tclogger |

Hardware documentation lives in the lab-wide knowledge base:
[aklab-howto](https://queezz.github.io/aklab-howto/hardware/controlunit/control-unit/).

## Repository structure

```
controlunit/        Python package — acquisition, control, UI
  devices/          per-device worker threads + chip drivers
  ui/               pyqtgraph docks and widgets
  settings.yml      channel map + conversion function registry (canonical)
docs/               MkDocs source
  Archaeology.md    primary historical document
archive/pdoc3/      legacy pdoc3-generated HTML (2022 snapshot, preserved)
images/             screenshots and physical box photos
tests/              minimal CI tests
examples/           scratch notebooks from development
```

## Screenshots

|                Controls                 |                Settings                  |
| :-------------------------------------: | :--------------------------------------: |
| ![UI](images/app_screenshot_v0.4.0.png) | ![UI](images/app_screenshot_v0.4.0_settings.png) |

| Front panel | Back panel |
| :---: | :---: |
| ![box front](images/ControlBlock_2.png) | ![box back](images/ControlBlock_1.png) |

## Historical note

This codebase has accreted over six years: a 2020 monolithic worker
template-copied from an earlier spectrograph application (`echelle_spectra`),
extended by students, gradually refactored during experimental downtime,
and still running in the lab. The full story — contributor history, threading
evolution, design decisions, dormant capabilities, and ecosystem context —
is documented in [Archaeology.md](docs/Archaeology.md).
