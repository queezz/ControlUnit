# Signal Flow and Data Pipeline

## ADC acquisition cycle (per 0.1 s tick)

1. `ADC.acquisition_loop()` runs in its own `QThread`.
2. `self.pause(self.sampling_time)` (default 0.1 s) — an abort-aware sleep.
3. `collect_data()` reads N channels via
   `aio.analog_read_volt(channel, datarate, gain)`.
   The PCA9554 mux is reconfigured only when the channel range demands it.
4. Raw row appended to `adc_values` DataFrame; converted row appended to
   `converted_values`.
5. If a plasma-current setpoint is non-zero:
   `plasma_current_control()` steps the cathode loop (`CathodeLoop`, below)
   against `Ip` and emits `send_control_voltage` → `MCP4725`.
6. Every `STEP` ticks: `send_processed_data_to_main_thread()` emits
   `data_ready([dataframe, device_name])`.
   `MainApp.on_worker_step` routes to `_adc_step`, which calls `save_data`
   (CSV append) first, then adds the rows to the bounded
   `self.datadict["ADC"]` (`RunHistory`) and redraws the plots.

## What the main thread remembers of a run

The file is the record; `self.datadict["ADC"]` is only what the window
draws and what a baseline averages. It is a `RunHistory`
(`controlunit/history.py`): plain column arrays filled in place, at most
200,000 rows. When full, the older half is thinned to every second row, so
a long run stays on the screen whole at a resolution that falls with age.
A delivery costs what it brings and no more, however long the run.

It was one pandas frame concatenated at every delivery until 4.22.3. Two
days into the 0.1 s run of 2026-09-30 a delivery cost 1.3 s against 0.3 s
between deliveries, the main thread was 25 hours behind, and the rows
waiting behind it were lost when the frozen program was killed
([the October 2 run](../diagnostics/2026-10-02-ar-plasma-pid-run.md)).

Three things now stand between a slow window and the record. The file is
written before anything is drawn. Each batch carries the moment the reader
handed it over, and a delivery that arrives more than `BEHIND_SECONDS = 2`
late is not redrawn, so the thread catches up; the Log says so once each
way. And the lag travels in the web record: `/api/state` carries it as
`data.behind`, and `/api/health` answers `degraded` with "screen N s behind
the reader" while it lasts, so a surface can no longer say `live` over
readings that are hours old.

## Averaging at slow sampling

A period of one second or longer is not read once. From
`AVERAGE_FROM_SECONDS = 1.0` upwards (`controlunit/devices/adc.py`) the
reader converts every `INNER_SECONDS = 0.2` seconds through the period and
records one row at the period's end whose raw voltages are the mean of those
readings — fifty of them fill the rig's ten-second setting. Below the
threshold nothing changed: one conversion per period, because fast sampling
is for watching transients and the instant is the point. Slow sampling is an
overnight or weekend log, where a single ~1 ms conversion records whatever
noise sat on the line at that instant and the period's mean is the truer
number (owner decision 2026-09-07).

The mean is taken over the *raw* voltages and converted afterwards, exactly
as one reading is converted, so a row stays self-consistent: converting the
raw column of the CSV reproduces the converted column beside it. The columns,
the timestamp (the period's end) and the one-row-per-period shape are
unchanged, so the CSV, the web ring and PIHTI Log see nothing new. The period
is measured with `time.monotonic()` and each inner conversion is due at a
fixed offset from its start, so the conversions' own time comes out of the
waits and ten seconds of sampling still take ten seconds. Both the inner
cadence and the period wait through `DeviceThread.pause`; an abort mid-period
ends the loop at once and the half-measured period records nothing. The
plasma-current PID runs once per recorded row, on the averaged value.

## Fast sampling on an idle rig

A rate faster than one second is stepped down to the overnight 10 s once
the rig has sat idle for half an hour, and given back the moment work starts
(4.37.0, `controlunit/idle_sampling.py`). After the plasma run of
2026-12-17 the rig recorded at 0.01 s for 72 hours, nearly a gigabyte;
queezz: "1GB of mostly useless data! Ah, the busy students...". And of a
slower rate during work: "1s during work is bad..", because the PID steps at
the rate the rows come.

- **Idle** is all of: the cathode supply's own output read off by fresh
  LAN telemetry, no output holding anything (gas, the cathode drive, the
  PID setpoint, as the web record has them), and Ip read and not above the
  current that calls a discharge lit. Anything not known is work: telemetry
  lost or stale, a reader not delivering, Ip not read. On a rig with no
  supply link the rate is never stepped down.
- **The half hour** (`IDLE_AFTER_S`) counts from the last of those to become
  true, and starts again whenever a person chooses a rate (the Set button,
  a browser, or a Start). Other presses, such as a gauge's mode or a zero,
  do not count.
- **Down** goes only a rate below `STEP_DOWN_BELOW_S = 1 s`, to
  `IDLE_SAMPLING_S = 10 s`; 1 s and 10 s are left alone. The Log says so,
  and the dock's combo, the watchdog and the web view all show 10 s.
- **Back** comes the rate the person last chose, within a second of the
  first sign of work, with a Log line naming it ("the cathode supply's
  output is on", "outputs live: gas flow H2", "the plasma is lit").
  The reader takes a new rate when the period it is in ends, so the first
  fast row can be up to ten seconds after that line.
- **A stop while stepped down** puts the person's rate back on the screen,
  so the next Start runs at it; the screen memory never keeps the guard's
  10 s.

The main thread decides, on a one-second timer (`IDLE_CHECK_MS`), from what
it already holds; nothing is asked of a worker.

## STEP batching

```python
# controlunit/devices/adc.py
if step % (self.STEP - 1) == 0 and step != 0:
    self.send_processed_data_to_main_thread()
    step = 0
else:
    step += 1
```

`STEP` serves two purposes simultaneously: averages noisy ADC samples *and*
amortises Qt signal-emission overhead. One parameter, two jobs.

`STEP` is set dynamically by sampling rate:

```python
# controlunit/devices/device.py
def set_sampling_time(self, sampling_time):
    if sampling_time >= 0.9:  self.STEP = 1
    if sampling_time < 0.9:   self.STEP = 3
    if sampling_time < 0.1:   self.STEP = 5
```

## Plasma current PID

Live. `CathodeLoop` in `controlunit/devices/cathode_loop.py`, held by the
ADC worker.

- Gains `PID_GAINS = (10, 5, 0)`: 10 mV per ampere of error and 5 mV per
  ampere-second (4.36.0; until then 30 and 40). Output is the cathode
  drive, limited to 0–5000 mV, all of the DAC.
- **Why so slow** (2026-12-17, argon and deuterium at 1.50 A). For about
  40 of 80 minutes Ip sat at 0.72 A, rose to the preanode supply's
  current limit (2.4 A on the Hall scale), sat there and fell back, every
  4.6 to 5.5 s, the drive a ±45 mV triangle. Fitted to that evening's
  drive and Ip, the discharge answers the drive after about 1 s of dead
  time and 1 s of lag (the filament heating), along a curve 0.04 to
  0.08 A/mV at its steepest. Against it the old gains have a gain margin
  of 0.5 to 0.7, so they ring, at 4.9 to 5.2 s; the new ones 2.6 to 3.2,
  with 70 to 90° of phase margin. The drive 1.5 A needs drifts about
  3.5 mV a minute, which they follow about 0.01 A behind. The fit, the
  margins and the simulations are in `.agents/log/2026-12-17-softer-pid.md`;
  the same fitted discharge is replayed in `tests/test_cathode_loop_1217.py`.
- **At the slower sampling choices** (checked 2026-12-18). The loop's sample
  time is the sampling times `STEP`: 0.05 s at 0.01 s, 0.3 s at 0.1 s, 1 s
  at 1 s, where each row is also the mean of five conversions. A row that
  comes a hair early leaves the step to the next row, so in practice the
  loop steps every 0.3 or 0.4 s, and every 1 or 2 s. Against the same
  fitted discharge, at 0.1 s it keeps nearly all its margin (gain margin
  2.3 to 2.8); at 1 s it still holds every fitted state, within 0.03 A of
  1.5 A, but the margin is thin (1.6 to 2.2: a discharge 1.6 to 2.3 times
  steeper than fitted would ring, every 7 to 8 s) and it is twice as slow
  to recover. At 10 s it swings. Plasma runs belong at 0.1 or 0.01 s.
- **The drive moves at most 5 mV/s while the loop regulates**
  (`DRIVE_SLEW_MV_PER_S`, 4.36.0). It keeps a moment from moving the drive
  far: at 18:17:42 that evening one missed read and an arc took Ip to
  0.4 A for under a second, the old loop answered with 61 mV in one step,
  and the discharge swung between the supply's limit and 0.3 A for twenty
  seconds; at 5 mV/s the same arc moves the drive about 7 mV. While the
  slew holds the drive back the integral grows no further than the drive
  it allowed, and is never moved the other way. A step after a stalled
  read makes up for one second at most (one sample time, if longer). The
  walk with no discharge and the takeover are not slewed.
- Setpoint from the GUI or a browser; feedback from the Hall-effect sensor
  on channel 0, with the `Ip` zero subtracted.
- Actuator: MCP4725 DAC behind galvanic I²C isolator (Apr 2026).
- **Engaging takes over from the drive already held.** Going from off to a
  setpoint starts the loop's clock and sets its integral so that the first
  command equals the manual drive the cathode holds; from there it moves at
  the integral's pace, 5 mV/s per ampere of error. The main thread tells
  the reader the manual value (`set_manual_drive`), which is also what the
  file records in `PresetV_cathode` while the cathode is held by hand.
- **A cold start begins at 1000 mV.** Engaged with the cathode off, or held
  below that, the loop starts there. This is the old loop's fixed base
  (Kawabata-kun's empirical floor), kept as the cold start only.
- **With no discharge the loop walks; it does not regulate** (4.25.0; owner
  decision 2026-10-02: "Since PID could light a cold plasma, that means we
  should try and improve it"). While the current is below 0.1 A the drive
  goes up at 25 mV/s, whatever the setpoint, and never past 1900 mV; at
  that ceiling it holds and says so in red. The integral is kept where a
  regulating step would carry on from the drive reached, so when the
  plasma lights the loop takes over with only its proportional answer to
  the current appearing (10 mV per ampere, at no more than the slew). A PI
  loop on an unlit source
  integrates an error that tells it nothing: its pace was the setpoint's,
  and nothing stopped it short of the supply's own voltage setting.
- **An arc is not the plasma going out.** The loop counts the discharge
  unlit only after the current has stayed below 0.1 A for two seconds; the
  0.2 to 0.3 s dropouts of an arc are held through: for those two seconds
  the loop keeps its drive and its integral, and neither integrates nor
  answers a current that says nothing (4.30.0; before, the grace wound
  lost hydrogen discharges up by about 170 mV).
- **A plasma that goes out keeps the drive it was lit at** (4.30.0, queezz
  2026-11-13: "PID keeps its drive"). The ceiling for that engagement
  becomes the larger of `Unlit Ceiling mV` and the last drive it regulated
  a discharge at, so a hydrogen discharge lost at 2200 mV is held at
  2200 mV with "discharge lost; holding the cathode at 2200 mV" in the Log,
  and one lost below the ceiling is walked up to it as before. Until then
  every lost discharge was cut to the 1900 mV ceiling at once, below
  anything hydrogen lights at (three times on 2026-11-13).
- **Only a discharge substantially there sets the drive that is kept**
  (after the review of 2026-11-13). A step counts when the current is at
  least half the setpoint
  (`KEEP_DRIVE_FROM_SETPOINT` in `devices/adc.py`), or the drive the loop
  engaged lit at. A weak or flickering discharge is still regulated on, and
  its wound-up drive is never kept: the review of 2026-11-13 had a
  0.15 A flicker at a 1.5 A setpoint held at 4149 mV once it went out, and
  a minute at 0.3 A held at 4887 mV, for as long as the PID stayed on.
  Whether the loop should wind up at all while it regulates a weak
  discharge is a separate question, with queezz.
- **With the supply's own output off the loop holds** (4.36.0). While the
  Kikusui's telemetry last read its output off, the loop keeps its drive,
  as through an arc, and says so once in red ("cathode supply output off;
  holding the drive at N mV, not walking it up"); when the supply reads on
  again it holds a further 5 s while the filament heats (`REHEAT_S`) unless
  a discharge lights first, then goes on as for a discharge gone out. On
  2026-12-17 at 18:40:15 the
  output went off with the PID on, the loop saw no discharge and walked
  the drive from 1520 mV to its 1900 mV ceiling, ready to put about 16 A
  into a cold filament for the five minutes until the PID was turned off.
  The main thread passes the state on (`set_supply_output`) only while the
  telemetry is fresh: a LAN that goes quiet leaves the last word standing,
  and a rig with no link never holds.
- The five numbers are the `Plasma Current PID` block of `settings.yml`:
  `Cold Start mV`, `Unlit Ramp mV per s`, `Unlit Ceiling mV`, `Lit Above A`
  and `Unlit After s`.
- Changing the setpoint of a running loop moves the setpoint and nothing
  else. The Log carries a line per engagement with the starting drive, and
  one each time the loop changes between walking, holding at the ceiling
  and regulating.
- The integral stops at the limits. It does not know when the Kikusui is
  regulating voltage instead of current (its own voltage setting, 7.80 V on
  2026-10-02), where the command has no effect.

Until 4.23.0 this was a `simple_pid.PID` whose clock ran from the last
time anything touched it: its first step integrated the error over the
whole manual stretch before, on top of the 1000 mV base. On 2026-10-02
three engagements started at 1728, 1759 and 1000 mV; the third put the
plasma out.

## Membrane heater PID

**Dormant.** Code exists in `MAX6675.temperature_control()`.
Hand-rolled: integral-clamped (`if integral < -0.5: integral = 0`),
asymmetric (only positive `e` drives output). Gains `Kp=3.5, Ki=0.06, Kd=0`.
Output is on-time fraction of a 10 ms cycle, software-PWMed against an SSR.

The measurement and PID have migrated to a Windows machine with NI hardware.
Not returning to the Pi; if it returns at all, it will be a dedicated ESP32
unit reporting to an orchestrator.

## GPIO sync signal

GPIO 26 emits a digital sync edge consumed by various external data loggers
(QMS and others). The front-panel LED is a **visual indicator only** — not an
isolation strategy, not opto-isolated triggering. The shared GPIO was always a
wiring convenience.

`QMS_signal` in the CSV is a boolean column logging whether the sync trigger
is currently active during each ADC row.

## Safety stop semantics

```python
# controlunit/main.py
def turn_off_voltages(self):
    self.workers["ADC"]["worker"].set_plasma_current.emit(0)
    self.workers["PlasmaCurrent"]["worker"].output_voltage_signal.emit(0)
    self._mfc_presets = {1: 0, 2: 0}
    self.update_current_values()
    self.workers["MFCs"]["worker"].output_voltage_signal.emit(1, 0)
    self.workers["MFCs"]["worker"].output_voltage_signal.emit(2, 0)
```

`abort_all_threads` → `turn_off_voltages` first, thread termination second.
Plasma setpoint goes to zero before any thread dies.

## Logging

Two parallel append-only paths:

1. **CSV** at `~/work/cudata/cu_<YYYYMMDD_HHMMSS>.csv` with a self-describing
   comment header. Header embeds enough channel metadata that an old CSV can
   be replayed without `settings.yml`.
2. **Event log** at `~/work/cudata/controlunit.log`.

Every ADC row carries commanded presets alongside measured signals:
`PresetV_mfc1`, `PresetV_mfc2`, `PresetV_cathode`, `IGmode`, `IGscale`,
`IGmode_Pu2`, `IGscale_Pu2` (one mode and exponent pair per ionization
gauge, named by the gauge's `Mode Column` and `Scale Column` in
`settings.yml`),
`QMS_signal`.
