# Channel Map

The canonical source is `controlunit/settings.yml` — the developer's
deliberate in-code data dictionary, written as a memory aid after long gaps
in work. Channel names, ADC addresses, gains, descriptions, and conversion
function identifiers all live there.

> *"I did that to not remember the modules. So I DID DOCUMENT THERE
> INTENTIONALLY."* — Arseniy

Hardware documentation (board layouts, signal conditioning, pin numberings,
datasheets) lives in the external hub:
[aklab-howto](https://queezz.github.io/aklab-howto/hardware/controlunit/).
Do not expect hardware build notes here.

## ADC signal channels

| Name | Signal | Sensor / notes |
|------|--------|----------------|
| `Ip` | Plasma current | Hall-effect sensor on channel 0, on the preanode supply's wire (owner statement 2026-10-07: "plasma current IS preanode current presently"): `25 * (Ip / Vhall - 0.4961) A`; supply-corrected since 4.22.0, with the existing provisional 5 A/V sensitivity at 5 V. Against that supply's panel it reads about 0.70 (0.60 A for 0.9 A on 2026-10-02, 1.54 for 2.2 A on 2026-10-05, a flat 3.53 A where the supply limited at 5 A on 2026-10-06), so the true sensitivity is nearer 7 A/V until the known-current calibration says the number. The resting ratio was the ideal 0.5 until 4.22.2 (files up to 2026-10-02 read 0.098 A low); each file's header carries the formula it was written with. |
| `Vhall` | Hall supply reference | Channel 1, read immediately after `Ip`, 10 V range (the 5 V range clips at 5.0176 V). Raw volts retained for diagnosis; no additional display or curve. |
| `Pu` | Upstream pressure | Pfeiffer single gauge PKR251 (currently operating in Pirani mode — cold-cathode discharge not igniting) |
| `Pd` | Downstream pressure | Ionization gauge, with `Place: "downstream"` in the settings for the Control dock and the web Gauges card to show beside its short name. Its controller's mode (0 Torr linear, 1 Pa log, or 2 off — the gauge switched off at its controller and declared so on the Control dock or the web Ion gauges card, when the raw volts are kept and `Pd_c` is NaN) and exponent are recorded per row as `IGmode` and `IGscale`, the columns the file has always had. Its on and off follow the PIHTI Diagram's `downstream-ionization-gauge` (`Diagram Element` in the settings; see [below](#gauges-follow-the-diagram)). |
| `Pu2` | Upstream pressure | Second ionization gauge, wired to channel 16 on 2026-09-15, with its own selector on the Control dock and the web Control tab, and `Place: "upstream"` in the settings for both to show beside its short name. Its mode (the same three codes as `Pd`'s) and exponent are recorded per row as `IGmode_Pu2` and `IGscale_Pu2`, appended after the original columns so nothing an old reader counts on moves. Its on and off follow the PIHTI Diagram's `bypass-ionization-gauge`, which the Diagram labels "Upstream ionization gauge". |
| `Bu` | Upstream Baratron | MKS 627, FS = 1 Torr |
| `Bd` | Downstream Baratron | MKS 628B, FS = 0.1 Torr |
| `MFC1` | H₂ flow | 20 SCCM range |
| `MFC2` | O₂ flow | 10 SCCM range |
| `Ci` | Cathode current | **Channel prepared in ADC map and on PCB; never actually measured.** Conversion function exists for consistency. |
| `Cv` | Cathode voltage | Same as `Ci` — prepared but not deployed |
| `T` | Membrane temperature | Now read off-Pi (NI on Windows). Channel definition remains. |
| `QMS_signal` | Sync trigger state | Boolean — logs whether GPIO sync is active during each row |

## When half the board reads below ground

The ADC board is two 16-way multiplexers into one ADS1115: inputs 0-15
(`Ip`, `Vhall`, `Ci`, `Cv`) into its AIN0, inputs 16-31 (`Pu2`, `Bu`, `Bd`,
`Pd`, `Pu`, `MFC2`, `MFC1`) into AIN1, each scaled by 10/49 on the way to
the chip. An input driven more than about 0.3 V below the board's ground at
the chip, about 1.5 V in the rig's own volts, turns the protection on its
half on, and every channel on that half reads wrong together. They are pulled
toward -0.3 V at the chip whichever is selected, so the gain-1 Baratrons
clip at -1.254 V, the MFC readbacks sit at -1.60 V and the ion gauges at
-1.48 V. The other half reads a few tens of millivolts low; `Vhall` low
makes `Ip_c` read high. Neither a reference nor a ground shared by the whole
board would split the channels that way.

It has happened twice:

| When | How long | Cause | Vault note |
| --- | --- | --- | --- |
| 2026-10-07 | six seconds | an ion gauge controller switched off | "Bu dip when the IG controller is switched off 2026-10-07" |
| 2026-12-15 | seventeen minutes, 17:04:36 to 17:21:14 | a loose Bd plug | "ADC upper half clamped by the Bd line 2026-12-15" |

The sampling setting plays no part: every channel is read the same way at
every setting.

The owner, 2026-12-18: "Known issue for that baratron, and when cold or
otherwise offset, it can give voltages bad for ADC. Needs a hardware
safeguard. But software can detect that issue, all of ADC jumps and cries.
We need to suggest then to look at Bd first, Bu second and hint that they
may have drifted (cold or something) and ADC is spoofed".

Since 4.39.0 the reader watches every scan, an averaged period's inner ones
included (`devices/adc_spoof.py`). It only speaks: no reading, row or
output changes.

- **When it fires:** three or more channels of one half are below -0.1 V
  at the chip (-0.49 V at the input) in the same scan, in three scans
  within 5 s.
- **What the Log says:** `ADC spoofed`, which half, the channels it drags,
  and what to look at first. `ADC Spoof Suspects` in the settings names
  those, Bd then Bu; a rig settings file without the key gets the half's
  Baratrons, smallest full scale first, which is the same order. It adds a
  hint that a Baratron that has drifted or is cold can do this, and that
  an ion gauge controller switched off does it for a few seconds.
- **While it lasts:** a reminder every minute.
- **When it ends:** after 60 s without it, `ADC no longer spoofed` with
  the clock times it began and ended, which are the rows to drop.

Replayed over all 1,964,319 rows of `cu_20261214_184707.csv` (12-14 to
12-17), it fired at 17:04:36.5 on the 15th and cleared at 17:22:14, and
nowhere else; that includes `MFC1` reading -1.17 V on its own at 18:19, which is its
own signal.

The safeguard that stops it is hardware: a series resistor on each input of
that half, with Schottky clamps if needed (`.agents/directions.md`).

## Gauges follow the Diagram

queezz, 2026-11-13: "Gauge left off, maybe we sync from the journal? Why
should we turn that off twice??" The audit of the student runs of
2026-10-22 to 11-13 found `Pd` switched off at its controller for 224 h and
`Pu2` for 132 h without being declared off here, so the file kept the
floor's noise as pressure; every one of those switches had been recorded
in the PIHTI Diagram, the vacuum diagram on the same Pi.

An ion gauge with a `Diagram Element` in `settings.yml` (Settings Version
1.8) follows that element's on and off as operators record it there. The
program asks the Diagram's `/elements-state` every 10 s, at the
`pihti-diagram` address of the machine's neighbours file, the one the Lab
board probes:

- **Off in the Diagram**: the gauge is declared Off (mode 2, raw volts
  kept, converted value NaN), with a Log line such as "Pd declared off: the
  Diagram shows the downstream ion gauge off".
- **On in the Diagram**: a gauge that is Off goes back to the mode it read
  in before (Torr when the program never saw it read), "Pd in Torr: the
  Diagram shows the downstream ion gauge on". One already in Torr or Pa is
  left as it is. The mode it read in is kept in `screen.json` while it is
  off, so Pa is Pa again after a restart.
- **Only a change moves it.** The Diagram's word each gauge was last given
  is kept in `screen.json` (beside its mode and range, as `diagram`), and
  the first answer after a launch changes only a gauge whose word changed
  while the program was down. Before the review of 2026-11-13 that first
  answer counted as a change from not knowing, and turned back on a gauge a
  person had declared off by hand while the Diagram still said on. A gauge
  with nothing remembered takes the Diagram's word at launch. After that a
  press on the dock or in a browser holds until the Diagram itself changes
  again. Each gauge in an answer is applied on its own and marked only once
  it was, so one that fails neither stops the others nor is forgotten.
- **No answer changes nothing.** One Log line says the gauges are not
  following the Diagram, and why; one more says when they follow again. A
  mapped element missing from an answer is not read as off (the Diagram
  itself would read it so): a renamed id there must not declare a working
  gauge off here.
- **The signal is the check.** queezz, the same day: "When the diagram says
  the gauge is off, but the signal doesn't change, we should warn." While a
  run records, each recorded switch is held against the gauge's raw volts:
  off is confirmed when they sit within 10 mV of zero for 5 s, on when they
  stay above that as long, in a stretch that begins anywhere from 60 s
  before the switch was seen to 90 s after it (operators record a switch up
  to about a minute either side of flipping it; a controller losing power
  swung to -1.56 V and took about 15 s to settle on 2026-10-07). A stretch
  begun near the end may finish up to 5 s and one sampling period after
  it. A switch the signal does not show leaves one red line, "Pd: the
  Diagram shows the downstream ion gauge off, but Pd still reads 1.53 V, a
  live gauge's signal; is its controller still on, or was another gauge
  recorded?", and the gauge keeps the Diagram's word. The line waits until
  the rows up to that late edge have been delivered (the screen can be
  behind the reader), or, if none come, until the reader would be called
  lost; and it is never written when the newest reading already agrees
  with the Diagram, nor when the window holds fewer than two rows. The
  review of 2026-11-13 found it written for a gauge that reached its floor
  86 s after the record, and for one whose rows were still on their way.
  The signal is never used to decide on or off by itself.
- **The Diagram's own time.** `/elements-state` carries no time, but the
  Diagram's history does (queezz: "The diagram has no timestamp? But it has
  history. So it has time..."). When the states change, the follower also
  asks `/history/events` once and takes each element's latest recorded
  switch: the check's window then counts from the time the operator
  recorded it, and the Log line names it, "Pd declared off: the Diagram
  shows the downstream ion gauge off (recorded 14:43:20 by KAA)". Without
  a history, or with a recorded time later than the notice, or earlier than
  the last answer that still carried the word before (an older switch, from
  a history that has not caught up), it counts from when the change was
  seen here. A history fetched with a change whose answer the main thread
  had not yet taken rides on the next answer rather than being lost. The
  initials are escaped before they reach the Log panel, which renders HTML.

The dummy hardware asks only a Diagram on its own machine (`127.0.0.1`,
`localhost`), never the rig's. See the
[threading notes](../architecture/qt-threading.md) for where the asking runs.

## Hall supply correction (4.22.0)

The reference must measure the supply feeding the Hall sensor, against the
same ADC ground. Queezz connected the PSU voltage on 2026-09-30. The prior
board inspection identifies the neighbouring terminal as channel 1 beside
`Ip` on channel 0; verify those voltages on the rig before deployment.

`Ip` names `Supply Channel`, `Nominal Supply`, `Zero Ratio`, and `Amperes
Per Volt` in settings. The values are 5 V, 0.4961 and 5 A/V; the ratio is
where the sensor was measured to rest with no current on 2026-09-30 and
2026-10-02, the same within 4 mA across both days. This
cancels proportional supply movement in both the zero and the sensitivity;
it does not replace a known-current calibration or correct ground offsets.
The recorded `Ip_c`, existing current readouts, and PID use the same
correction. Raw `Ip` and `Vhall` remain volts, and the CSV header records
the formula. Readers must use named CSV columns, as the new signal changes
column positions. Slow sampling converts the paired means stored in the row.

A missing, non-finite or out-of-range supply (configured limits 4–6 V)
makes `Ip_c` unavailable (`NaN`); the event is logged once and recovery is
logged too. No stale reference or fixed-voltage fallback is substituted.
The PID holds its existing command during that interval. Settings without
a supply channel retain `5 * (Ip - 2.52)`, with optional `Zero Voltage`
and `Amperes Per Volt` overrides. Settings version 1.5 activates the new
canonical map; older local settings need their customizations merged before
reuse. The rig had no local settings file on 2026-09-30.

The [noise investigation](../diagnostics/2026-09-19-hall-sensor-noise.md)
explains why the supply was added. Filters and longer baseline windows are
separate work; reassess noise with the newly wired reference first.

## Read over the LAN

Three instruments are read over the lab network rather than by the ADC.
Each writes its own companion file beside the run's `cu_<stamp>.csv`, on
the same clock; none adds a column to the ADC file.

| Name | Signal | Instrument, wire and file |
|------|--------|---------------------------|
| `Uc`, `Ic` | Cathode supply's own voltage and current | Kikusui PWR401L over SCPI, `kikusui_<stamp>.csv`; see [Kikusui over LAN](kikusui-lan.md). |
| `Ibox` | Current through the current box's Hall head | LabKeeper current box, a LEM HO 6-P with the wire through its aperture, `current_<stamp>.csv`; see [the current box](current-box.md). **Wire: not yet wired** (the anode lead or the pre-anode lead, queezz's choice at the rig). **Turns: 2 nominal**, the box's own assumption; with one turn the rig doubles its amperes when `currentbox.yml` says `turns: 1`. Write the wire and the turns here once it is in. |
| `Uhv`, `Ihv` | HV bias supply's own voltage and current, on the target | Kikusui PWR401H (0-650 V) over SCPI, read only, `hv_<stamp>.csv`; see [the HV supply](kikusui-hv.md). Shown in mA, in the supply's own digits; its resolution at 1-3 mA is not yet measured. |

## DAC outputs

| Device | Signal | Notes |
|--------|--------|-------|
| DAC8532 ch1 | MFC1 (H₂) setpoint voltage | |
| DAC8532 ch2 | MFC2 (O₂) setpoint voltage | |
| MCP4725 | Plasma current (Ip) DAC | Behind galvanic I²C isolator since Apr 2026 |

## Conversion functions

Conversion polynomials are defined in `controlunit/devices/conversions.py`
with LaTeX in docstrings — physics inline with the code that uses it.

The polynomials come from external datasheets. The PKR251 datasheet, for
example, lives in [aklab-howto](https://queezz.github.io/aklab-howto/).

Dispatch is settings-driven: each channel in `settings.yml` carries a
`Conversion Function` key that maps to a function in `conversions.py` via
`AdcChannelProps.set_conversion_function()`. Adding a new instance of an
existing sensor type means editing YAML, not code.

## Settings versioning

The repo carries `controlunit/settings.yml` as canonical schema. The live
rig runs `~/.controlunit/settings.yml` with its own channel map. A
`Settings Version` key prevents silent drift after a schema bump:

```python
# controlunit/readsettings.py
if local_config["Settings Version"] == config["Settings Version"]:
    config = local_config
```
