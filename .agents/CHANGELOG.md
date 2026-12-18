## 4.39.0 — 2026-12-18

queezz, reading the analysis of the 2026-12-15 ADC fault: "Known issue
for that baratron, and when cold or otherwise offset, it can give voltages
bad for ADC. Needs a hardware safeguard. But software can detect that
issue, all of ADC jumps and cries. We need to suggest then to look at Bd
first, Bu second and hint that they may have drifted (cold or something)
and ADC is spoofed". Not deployed.

- **The Log says when the ADC is spoofed.** One input on a half of the
  board driven below its ground drags every channel on that half (inputs
  0-15 or 16-31) to about -0.3 V at the chip. That is what a loose Bd plug did for
  seventeen minutes on 12-15, and an ion gauge controller switched off
  for six seconds on 10-07. The reader now watches every scan
  (`devices/adc_spoof.py`). When three or more channels of a half are
  below ground in three scans within 5 s, the Log says `ADC spoofed`,
  names the half and the channels it drags, and says to look at Bd first,
  then Bu, adding that a Baratron that has drifted or is cold can put out
  a voltage the ADC cannot take. It reminds every minute, and after 60 s
  without the signature it says `ADC no longer spoofed` with the clock
  times, which are the rows to drop. It changes no reading, row or output.
- `ADC Spoof Suspects: ["Bd", "Bu"]` in `settings.yml`. A rig's own
  settings file without it gets the half's Baratrons, smallest full scale
  first: the same order.
- Replayed over all 1,964,319 rows of `cu_20261214_184707.csv`: one
  episode, 17:04:36 to 17:21:14 on the 15th, and nothing anywhere else.
  The first replay, clearing after 30 s, split the fault's last flicker
  into a second episode; 60 s does not.
- The watch hands its lines back for the reader to emit and keeps no
  reference to it. The first version kept the reader's signal: a
  reference cycle through its QObject, which crashed the full test suite
  in another test's thread when the cycle collector freed it there.

## 4.38.1 — 2026-12-18

Fixes from a two-reviewer code review queezz asked for ("run a full code
review for bugs and seams, fresh subagents"), of 4.35.0's current box and
4.38.0's HV supply. Not deployed. 4.35.0 is on the rig; its fixes reach it
with this.

- **A full disk no longer kills a LAN recorder silently.** 4.38.0's
  rewritten Kikusui loop closed its file first in its `finally`; a close
  that failed (the disk full) skipped the rest, so the snapshot never said
  stopped, the socket stayed open and a queued press was dropped without a
  line. The current box had the same shape. Both now say STOPPED and end
  cleanly.
- **The current box:**
  - a discovery reply with an impossible port (`1e999`, `true`) is passed
    over instead of ending the recorder for the run;
  - a huge number anywhere in a reply is no number;
  - the box's own name, id and firmware reach the Log as ASCII;
  - a full reply that does not move the reading on waits before asking
    again, instead of hundreds of requests a second;
  - a reading is aged by its sample's own time, so the catch-up after an
    outage reads stale, not minutes-old values as live;
  - LOST comes after about ten seconds of silence, as documented, not
    three quick misses.
- **The HV supply:** another instrument on its address ends its polling
  for the run, said once, rather than opening an SCPI connection to it
  (perhaps the cathode supply) every 5 s. `/api/state` names its file only
  once it exists.
- **The page:** the Ibox and HV cards run out to `stale` on their own when
  no answer comes, as the cathode's always did. A box card with no number
  is dimmed. The rig and the page write the HV numbers identically.
- Wording: the idle step-down's Log line names the cathode supply; the
  stop-timeout lines say a Start before the recorder ends will not read it.
  The docs give the discovery's two datagrams, the HV cards' "until the
  program restarts", and the box being read by dummy runs.

## 4.38.0 — 2026-12-18

queezz, in the Mizuno session, relayed here: "In the meantime, I want to
swap HV PSU to our Kikusui. Ask ControlUnit to be ready for another one",
and "Our HV Kikusui is PWR, 650V", a PWR401H by Kikusui's lineup table. Not
deployed, like 4.36.0 and 4.37.0.

- **The target's HV supply is read over the LAN, read only.** A second
  Kikusui recorder (`HVLogger`) reads the PWR401H's voltage, current,
  output state, settings and status words, the cathode's eight queries,
  into `hv_<stamp>.csv` beside the run. Its client cannot write: `OUTP 0`
  and `OUTP 1` are refused before a byte is sent, and Stop all outputs does
  not reach it. It needs `~/.controlunit/kikusui_hv.yml` on the Pi (`host:`,
  and `serial:` once known); without one nothing happens and nothing is
  said.
- **Neither supply is taken for the other.** `*IDN?` must name the PWR401H
  on the HV address and the PWR401L on the cathode's, before anything is
  asked or written; a serial in the HV file must match. An address that
  answers as another instrument is said once in the Log and not recorded.
- **Quiet until it answers.** A supply that is off or not on the LAN
  leaves no file, no line and no card. Once it has answered, the web strip
  gains **HV V** and **HV I** at its end, in a magenta pen, and the Qt
  value browser `Uhv` and `Ihv`. HV I is in mA, and both are written in the
  fewest digits that keep the supply's own answer, because its meter is
  built for amperes and its resolution at 1 to 3 mA is not yet measured.
- **A biased target is work.** queezz, asked whether the HV output should
  count in the rig's state and the idle step-down: "Count it in both".
  While fresh telemetry reads its output on, `HV supply` is a live output:
  the pill and `/api/health` say `outputs live`, a session refuses to pull,
  and fast sampling is not stepped down. A supply out of the LAN's sight
  does not count: switched off, it is unreachable.
- The cathode recorder is unchanged in what it writes and says; its
  Log wording, file prefix and identity check are now class attributes the
  HV recorder overrides. [The HV supply over LAN](../docs/hardware/kikusui-hv.md).

## 4.37.0 — 2026-12-18

queezz, through the pihti-log session, after the rig went on recording at
0.01 s for 72 hours after the 12-17 run: "1GB of mostly useless data! Ah,
the busy students...", and of a slower rate during work, "1s during work is
bad..". He approved the brief: slow the sampling only on an idle rig, and
check 4.36.0's gains at the slower rates. Not deployed, like 4.36.0.

- **Fast sampling steps down on an idle rig.** After half an hour with the
  cathode supply's output read off by fresh telemetry, no output set (gas,
  cathode drive, PID) and no discharge lit, a rate below 1 s becomes the
  overnight 10 s, with a Log line. The rate a person chose comes back within
  a second of the supply's output reading on, an output being set or the
  plasma lighting, with a Log line naming which. Telemetry lost or stale, or
  Ip not read, counts as work: nothing is slowed on missing data. The combo,
  the watchdog and the web view always show the rate in force; the next
  program start, and the next Start after a Stop, use the person's rate.
  `IDLE_AFTER_S` and `IDLE_SAMPLING_S` in `controlunit/idle_sampling.py`.
- **4.36.0's gains at 0.1 s and 1 s sampling**, replayed against the 12-17
  discharge (no code change). At 0.1 s the loop steps every 0.3 to 0.4 s
  and keeps nearly all its margin. At 1 s it steps every 1 to 2 s on
  averaged rows and still holds every fitted state, with a thin margin
  (gain margin 1.6 to 2.2) and slower recovery. At 10 s it swings. Details
  in `.agents/log/2026-12-18-idle-sampling.md`.

## 4.36.0 — 2026-12-17

queezz, after the pihti-log session's analysis of Mizuno's argon/deuterium
run of 2026-12-17 (vault note "Ip oscillations under the PID 2026-12-17"),
asked whether the swing can be fixed in code, and said "Start it". Not
deployed: the deploy is queezz's.

- **A slower PID.** `PID_GAINS` is (10, 5, 0), down from (30, 40, 0). For
  about 40 of that run's 80 minutes Ip swung between 0.72 A and the
  preanode supply's limit every 5 s. Fitted to the recorded drive and Ip,
  the discharge answers after about 1 s of dead time and 1 s of filament
  heating, 0.04 to 0.08 A/mV at its steepest. Against that the old gains
  had a gain margin of 0.5 to 0.7 and ring at 4.9 to 5.2 s, as the rig
  did. The new ones have 2.6 to 3.2 and 70 to 90° of phase margin, hold
  every fitted state within 0.03 A and follow the evening's 3.5 mV/min
  drift. The cost is pace: 20 to 40 s to make up 100 mV.
- **The drive moves at most 5 mV/s while the loop regulates.** The arc of
  18:17:42 (one missed read, then 0.4 A for under a second) moved the old
  loop's drive 61 mV in one step and set the discharge swinging for twenty
  seconds; replayed against the fitted discharge, it now moves the drive
  about 7 mV and Ip is back within 0.1 A in 3 s. The integral does not
  pile up behind the slew. The walk with no discharge and the takeover are
  unchanged.
- **With the cathode supply's own output off, the loop holds its drive.**
  At 18:40:15 the output went off with the PID on, and the loop walked the
  drive from 1520 mV to its 1900 mV ceiling and kept it there for five
  minutes. Now, while the Kikusui's fresh telemetry says its output is
  off, the loop holds and says so in red. When the supply reads on again
  it holds up to 5 s more while the filament heats, then goes on. A LAN
  that goes quiet changes nothing.

## 4.35.0 — 2026-12-14

queezz, passing on the Kawabata project's letter (`20261209-632ab0c5-3d73e4`):
"integrate the current box. But gently. So if it's not running or wired, we
don't get noisy errors or empty columns."

- **The LabKeeper current box is read over the LAN.** At each Start the rig
  looks for it by LabKeeper discovery (UDP `labkeeper?` to port 4189, every
  30 s until one answers), then reads `/api/reading` each second. It only
  reads: it never starts a run on the box or sets its clock.
- **A box that is not there leaves nothing.** No Log line, no file, no
  column, no card, no dock row. `~/.controlunit/currentbox.yml` is optional:
  `wire`, `turns`, a numeric `host`, a `box` id, or `enabled: false`.
- **Its own file.** `current_<stamp>.csv` beside the run, opened at its first
  reading, on the ADC file's clock (each sample's box time moved by the
  measured offset between the two clocks), with the box's own sample number,
  time and raw count. Outages, restarts, gaps and scale changes are one row
  and one Log line each.
- **Beside Ip.** Once the box has answered, a **Current box** card sits right
  after Ip on the Live and Control pages, with `Ibox` on the folded line, and
  `Ibox` fills the free cell on the Control dock. The card's tag names the
  wire, or says `lost`, `stale`, `searching` or `stopped`. While the box's
  entry is on the folded line, its type is 1.5cqi instead of 1.7cqi, so the
  row still fits a 320px phone.

## 4.34.1 — 2026-11-18

- **The Charts row no longer moves.** queezz, with three screenshots of
  4.34.0: "control string now jumps below plasma current, but others go
  below it. No JUMPING UI is my old and strong rule in the fleet!". The
  row stood between the plasma chart and the pressure charts, so folding
  the plasma chart moved it, and its chips came and went, so the others
  slid sideways.
  - The row now heads the charts, above all three.
  - Each chart has a fixed switch: lit while the chart is shown, dimmed
    while it is folded, with `quiet` in a reserved space.
  - Pressing a switch folds or opens its chart where it stands.
  - Through every fold, switch press and quiet fold, the row and every
    switch hold their position and width.

## 4.34.0 — 2026-11-18

queezz, on 4.33.0 at his big screen: "the collapsed bar still eats space,
but now your plots don't fit on my big screen, so they would flow out of our
laptop next to the rig..", then "The plot view size was correct before your
last commits".

- **A folded chart becomes a chip.** It leaves the column and waits in the
  Charts row (until now "Pressure plots"), beside By gauge / By vessel,
  named as its heading names it. A chip shows `quiet` when the page folded
  the chart for a quiet Ip. Pressing the chip opens the chart where it
  stood. A fold now costs no row.
- **Chart heights are back to 4.32.0's:** 220 px for plasma and 200 px for
  the pressure charts, in Operate and Observe. 4.33.0's growth is gone. A
  fit-to-window was tried and dropped: on a 2000x1037 screen it shrank all
  three charts to 147 px, and on a 1366x768 laptop they still did not fit.
- **Monitor measures instead of summing.** It still shares the window
  among the open charts, but now measures the column, so it ends inside
  the window: 1014 of 1037 px and 745 of 768 px, with no scroll.

## 4.33.0 — 2026-11-18

queezz, with a screenshot of the Live tab with two charts folded:
"Collapsed views still consume a lot of vertical spaces there...". Asked
which part, he chose both.

- **A folded chart is a slim line.** A chart's heading is 28 px in both
  states, so it never jumps, and a folded chart leaves a 6 px gap: it costs
  37 px instead of about 52.
- **The open charts take the room.** On a screen 1200 px or wider,
  Operate and Observe share the window's height among the open charts, as
  Monitor does, but never below each chart's declared height. With every
  chart open the page is unchanged; with two folded at 1644x940 the third
  grows from 200 to 441 px. A phone keeps the declared heights.
- **The quiet Ip fold is a real fold.** 4.32.0's quiet fold kept the
  legend under the heading and took 90 px. Now the chart folds itself the
  way a press on its heading does, reading "Ip quiet · last 15 m ...", and
  opens again at the first reading past the floor.
  - That fold is not saved (`data-fold-auto`), and a fold you made is never
    undone.
  - Opening it by hand shows Ip anyway, until a preset.

## 4.32.0 — 2026-11-18

- **A quiet Ip steps aside, and the plasma chart folds** (queezz,
  2026-09-07: the current plot with no plasma is "a noisy waste of space";
  2026-11-18: "build it. Number, you now know better"). Ip has a floor,
  settings `Quiet Within: 0.06` (A). While every reading in the window,
  through a 5-point median, stays within 60 mA of zero, its pill reads
  `quiet`. If nothing else on the panel is drawn, the plasma chart gives up
  its drawing area, as it does when its curves are switched off, and in
  Monitor mode its height goes to the pressure charts. The first reading
  past the floor brings it back; a filament current keeps it open; its pill
  shows it anyway. The number is from the quiet record of 11-16: through
  the median, quiet Ip stays within 42 mA zeroed and 57 mA un-zeroed at
  10 Hz (31 mA at 1 s, 22 mA at 10 s), and a discharge starts near 0.12 A.
  The median is there because that record has single Ip readings about
  55 mA low, roughly every 20 s, which are not current. Display only;
  settings version 1.9.

## 4.31.0 — 2026-11-18

- **This run shows the data file's size** (queezz, 2026-11-18: "How about
  showing the file size, not just samples? I need MB, or Kb. In the
  current run."). A Size row under Samples reads `4.6 KB`, `12.3 MB`, in
  the units Explorer and `ls -lh` use (1 KB = 1024 bytes). The main thread
  stats the file just after its own append and hands the number to the
  status record (`/api/state` `run.bytes`), so the size is what is on
  disk, never ahead of it; a failed stat, and the moment before a run's
  first append, read as a dash rather than zero.

## 4.30.1 — 2026-11-16

- The Pi-health Log lines are ASCII ("Pi health: 56.5 C, power fine, 77 GB
  free"). The rig runs in a Latin-1 locale (en_AU), and 4.30.0's degree
  sign reached `controlunit.log` on its first start as one byte no UTF-8
  reader accepts.

## 4.30.0 — 2026-11-13

From the audit of three weeks of student runs (vault note "Student runs
audit 2026-10-22 to 11-13"; queezz: "Just go through the list and fix the
big obvious problems").

- **A plasma that goes out under the PID keeps the drive it was lit at**
  (queezz's choice: "PID keeps its drive"). On 11-13 three hydrogen
  discharges went out at 2170–2230 mV; each time the loop integrated a
  current that said nothing for its 2 s grace (to 2342–2381 mV), then cut
  the drive to the 1900 mV unlit ceiling, below anything hydrogen lights
  at, and advised checking the gas and the anode supplies. Now the grace
  holds the drive and the integral, and a lost discharge is held at its
  last lit drive ("discharge lost; holding the cathode at N mV") until it
  lights again or the PID is turned off. One lost below the ceiling (argon,
  1800–1830 mV) is walked up to the ceiling as before; an engagement that
  never lit is unchanged.
- **Two ways off on the Cathode card: Hold and Off.** "PID off" also
  zeroed the drive and said nothing about it; twice on 11-13 it put out a
  discharge the loop had just brought to 1.5 A. Hold turns the PID off
  and keeps the loop's present drive as Manual (the card turns to Manual
  once the rig accepts it); Off is the old press, drive to 0 mV, the word
  the Manual row's Off already means. `POST /api/plasma-current
  {"hold": true}`. The PID row now has the Manual row's shape, so its
  three presses stand on the field's line.
- **The gauges and the sampling survive a program restart.** The 11-11
  16:47 restart came back at Torr 1e-3 for both gauges and forgot Pu2 was
  declared off (18 s of Pd_c at 1.5e-3 Torr against about 1.5e-7). Each
  gauge's mode and range and the sampling the run used are kept in
  `~/.controlunit/screen.json` (`controlunit/screen_memory.py`, schema
  `controlunit-screen/v1`, written in one step) and put back at launch:
  "Restored from the last run: Pd Torr 1e-7, Pu2 off, sampling 10 s". A
  missing or bad file falls back to settings.yml with one line saying so.
  Outputs are never kept.
- **A gauge press on the rig's own dock writes a Log line**, in the
  browser's words ("Pd range -7", "Pu2 declared off"); only browser
  presses did before (six silent changes on 11-02 and 11-11).
- **No false "Reader lost" on a sampling change.** From 10 s to 0.1 s the
  watchdog judged at once by the short line while the reader slept out its
  old 10 s (10-23 15:48:51; the file had no gap). It now judges by the
  longer time until a sample taken at the new one arrives.
- **The ion gauges follow the PIHTI Diagram's on and off** (queezz: "Why
  should we turn that off twice??"). Students left Pd off for 224 h and Pu2
  for 132 h without declaring it here, while every switch was recorded in
  the Diagram. A daemon thread asks the Diagram's `/elements-state` every
  10 s at the neighbours file's `pihti-diagram` address
  (`controlunit/diagram_follower.py`, `Diagram Element` per gauge in
  settings.yml, Settings Version 1.8); off declares the gauge Off, on puts
  back its reading mode, only when the Diagram's word changes. On a change
  the history (`/history/events`) is asked once, so the Log line says when
  and who: "Pd declared off: the Diagram shows the downstream ion gauge off
  (recorded 14:43:20 by KAA)". Silence changes nothing and is said once.
- **A recorded switch is checked against the gauge's own volts** (queezz:
  "When the diagram says the gauge is off, but the signal doesn't change,
  we should warn"): from 60 s before to 90 s after the recorded time the
  raw signal must sit at its 10 mV floor for 5 s (off) or above it (on), or
  one red line says it does not. The signal never decides on or off alone.
- **Ip with the filament off warns** (queezz: "it's a SUS"): Ip above Lit
  Above (0.1 A) for 3 s while the filament is off (the Kikusui's fresh
  reading under 1 A or its output off; the cathode drive at 0 mV when the
  telemetry is not fresh, since running the filament on the supply's own
  knob is a normal mode) gives one red line that tells a wrong zero from
  real current by the preanode supply's panel, and one when it ends. In
  three weeks of files it would have fired once: 11-13 15:25:27, 27 s at
  2.38 A with the drive at zero.
- **The Kikusui link reads the supply's settings and status words** (owner
  decision in AGENTS.md: "Sure, read that"): `VOLT?`, `CURR?`,
  `STAT:OPER:COND?` and `STAT:QUES:COND?` each poll, four new sidecar
  columns (schema `controlunit-kikusui/v2`), and a Log line with the
  settings at a run's start and whenever one changes. The status words are
  kept raw: which bit is CC and which CV is still to be read off a run.
  Writes are still only `OUTP 0` and `OUTP 1`.
- **The Pi's own health in the Log** (`controlunit/pi_health.py`): every
  5 min on its own thread, under-voltage and throttling flags, CPU
  temperature and free disk; a line at start and on each change; the
  latest in `/api/health` as `pi`.
- **Why the program ended is the Log's last line**: the Quit button, the
  window closed, SIGTERM, SIGHUP (the terminal closed) or SIGINT. Each
  signal stops the run through Stop, outputs to zero, before the program
  ends, and closing the program's own window during a run stops the run
  first (a browser closing does nothing to the rig). Once ending has begun,
  a second SIGTERM or SIGINT ends it at once.
- **An uncaught error is held and alarmed, not fatal.** Before, PyQt
  aborted the process on an exception escaping a slot, leaving the DACs
  holding with nothing recording. Now one red Log line names it ("Uncaught
  error: …; outputs held, the program carries on"), once a minute at most,
  and the program goes on: queezz's standing "Hold and alarm!" for a dead
  reader (2026-09-07), applied here after the review of 2026-11-13 caught a
  first version that stopped the run (and would have put a discharge out
  over a broken plot). An error in a hardware worker's slot reaches the Log
  the same way. The launcher no
  longer `exec`s the program, outlives a terminal close, and writes
  "# <date> exited with status N" to the stderr file.
- **Refused web presses are logged** on the main thread, at most one line
  a minute per kind: "Refused from 10.249.254.8 (Kawabata Rei): plasma
  current 1.50 A - Kawabata Rei does not hold control (Kuzmin Arseniy
  does)". The lab's word is never written.
- The Hall-supply line names the PID only while the PID runs (on 11-11 it
  said "PID output held" with no PID on and no plasma).
- **Fixed after a two-reviewer pass over this release (2026-11-13)**:
  - The kept drive of a lost discharge records only steps where the
    discharge was at least half the setpoint: a weak or flickering one
    wound the drive to 4149–4887 mV and a loss then held it there.
  - A loop command already in flight no longer re-drives the cathode after
    Off, Hold, a manual Set or Stop all outputs (it could end at 2200 mV
    with the PID off).
  - The Kikusui settings read survives a LAN blip (gives up only after
    three unreadable answers in a row), an overflowing reply no longer
    stops the recorder, and one poll's queries share one deadline.
  - The Diagram's first answer after a restart no longer undoes a gauge
    declared off by hand; each gauge's last seen Diagram word and its
    reading mode (Torr or Pa) are kept in `screen.json`.
  - The signal check waits for late rows and a settle at the window's end,
    and never warns when the newest reading already agrees.
  - The Ip warning says nothing while a configured Kikusui link is not
    fresh, skips NaN rows, and its end line's duration is right on a JST
    clock; refusals are rate-limited by kind, not by the typed name; the
    Pi's low-disk line has hysteresis; several guards on the closing and
    logging paths.

## 4.29.2 — 2026-11-13

- By gauge / By vessel can be pressed without control. The switch only
  regroups this browser's pressure plots, but it stood inside the setter
  block since 4.9.0, so the gate switched it off for anyone watching a run
  someone else holds (queezz, watching a student's run: "I should be able
  to adjust what and how I see without taking over"). It was an open item
  since a browser check on 2026-09-10. A test now holds every view-only
  control (grouping, axis scales, plasma scale, readout size, drawers, curve
  switches) outside `.sets`. The setters stay gated as before, the Zero
  buttons among them: Ip's zero is subtracted from the current the PID
  regulates.

## 4.29.1 — 2026-10-21

Two fixes from the rig's own logs.

- The rig's Log panel no longer stalls the program. Every line used to be
  added by reading the whole panel back as HTML and setting it again, and
  PyQt holds the interpreter while Qt does that, so the ADC reader stood
  still too: 5 s a line at first, about 90 s a line two days into a run,
  until a row was recorded every three minutes and the program looked hung.
  A line is now added at the end, and the panel keeps its newest 200
  lines (`MainApp.LOG_PANEL_LINES`; queezz: "100 or 200 is more than
  enough. The qt side is there for redundancy and history, not for current
  use. We switched to the Webui."). The web Log is where the log is read,
  and `controlunit.log` is the record. The routine 30-second `ADC timing:` and `ADC
  delivery:` summaries (about 5800 lines a day) are kept in the file and
  the web Log word for word as before and left off the panel; an overrun
  still goes to the panel.
- Stop and Start run with the sampling time the screen shows (queezz: "the
  restart from WebUI, it should remember settings, not run with whatever is
  default and invisible"). On 2026-10-19 10 s was chosen from a browser,
  then Stop and Start: the new reader took settings.yml's 0.1 s while the
  Settings dock, the watchdog and the web view all said 10 s, and two days
  were recorded at 0.1 s. Every Start now gives the new reader the dock's
  sampling time, as it already gave every gauge its mode and range, before
  its thread starts, and says `Started with sampling 10 s` in the Log. The
  dock's combo starts at settings.yml's value. Outputs are not settings:
  gas, the cathode drive, the PID and the supply's output start at zero and
  off after a restart, exactly as before.
- The Kikusui sidecar writes one `unavailable` row per outage, its first,
  instead of one per retry. The supply is switched off whenever it is not
  in use, so a pump-down filled the file with rows of nothing (queezz: "A
  perfect noise"). The recorder still checks every 5 s. The Log says LOST
  only after three missed polls in a row (about ten seconds), naming the
  supply being off as the likely reason, and BACK when it answers again; a
  shorter blip is one row in the file and nothing in the Log, where
  2026-10-19 had ten LOST/BACK pairs in two minutes.

## 4.29.0 — 2026-10-07

From a diagnostic run on the rig the same evening.

- Readout cards hide in Monitor too (queezz, 2026-10-07: "The Monitor mode
  needs signal cards selector as all others do."). The three modes share
  one hidden set: a press hides a card in Monitor as elsewhere, and its
  pill stands at the end of the readouts there as well.
- The Operate/Observe/Monitor switch is one segmented track with a thumb
  that slides under the chosen mode, the house's two-state switch made
  three-state (queezz: "Also mode buttons are same as gauges and all else
  in monitor, bad."). It keeps its homes: the tab bar on a desktop, the
  status line in Monitor, the Menu on a phone, where it spans the panel.
- The Cathode card no longer changes width (queezz: "The current card keeps
  changing width. Due to current readouts, no doubt."). Ip reads to the
  milliampere in fixed notation (`0.416 A`, `-0.005 A`) instead of turning
  into `-4.72e-3` near zero, and the line wraps inside the card instead of
  pushing it past the rail.
- An ion gauge can be declared **Off**, beside Torr and Pa, on the rig's
  Control dock and on the web Ion gauges card (queezz: "I need a toggle in
  ControlUnit for IGs to be off. So when I turn a gauge off and click in CU
  it off, it should be known that the signal on that channel is noise.").
  Every row then records mode `2` in that gauge's mode column, keeps the
  raw volts and records the pressure as NaN; the data file's header says
  so. The Log says `Pu2 declared off`. On the Live page the card reads `—`
  tagged `off` and the curve is not drawn; on the rig's dock the reading
  says `off`. A reading that is not a number now reaches the browser as
  null, where it used to be written as `NaN`, which no browser can parse.
- A press on the supply's output that fails says why, in words a person at
  the rack can act on (queezz: "Kikusui output button in WebUI not
  working"; the supply's LAN had been dead from 17:08 until he
  power-cycled it at 18:02). When the LAN did not answer, the Log and the
  pressing page both say `Kikusui output OFF FAILED: the supply's LAN did
  not answer (lost since 17:08). Press OUTPUT on the supply, or power-cycle
  it to bring its LAN back; the DAC drive is unchanged.` The page used to
  say "done" and leave the failure to the Log.

## 4.28.0 — 2026-10-07

- Window, Median, fast polling and Show are four small controls that are
  always out (queezz, 2026-10-07: "Don't we have space somewhere on the
  top bar-ish for keeping 4 display pills there permanently? normal/fast
  is a toggle. And we don't need big descriptors.. Some small one or an
  icon would do, I think."). Each is named by a small icon — a clock, a
  smoothed wave, a lightning bolt, an eye — with the word in its tooltip.
  On a desktop in Operate and Observe they stand in the tab bar before the
  Operate/Observe/Monitor switch; in Monitor and on a phone they stand on
  the status line.
- Polling is one press: pressed is fast, pressed again is normal.
- The Display card in the right rail is gone with its folded line; the
  four controls are in one place only. Remembered choices carry over.
- Monitor's drawer button says **Gauges**, which is what the right rail
  holds there now (Ion gauges and This run; Display left it), and the
  rail's own label is "Access and gauges".

## 4.27.0 — 2026-10-07

- A press on a readout card hides it, in Operate and Observe (queezz,
  2026-10-07: "when operating, I wanted a click to toggle the big digit
  screens for gauges and ADC readings. For some regimes I only need 2-3,
  so others get in the way on mobile."). A hidden card comes back as a
  pill in its own pen at the end of the readouts, named as the folded row
  names it (`Pu`, `Uc`, `Ic`); pressing the pill shows the card again in
  its own place. The choice is remembered in this browser with the rest
  of the view.
- Monitor shows every card and no pills, and a press there does nothing.
  The folded row keeps every value either way; nothing recorded changes
  and nothing is asked of the rig.

## 4.26.0 — 2026-10-07

- One slim line heads the Live page in every mode (queezz, 2026-10-07:
  "Observe and monitor waste a lot of top bar space by showing there...
  nothing!"). The pills, the status sentence, Sampling, QMS sync and the
  Operate/Observe/Monitor switch share it; in Monitor so do Window, Median,
  Display and Full screen. It used to be four rows before the first number
  in Monitor. The switch no longer floats over the page: in Monitor it is
  the line's last item; in Operate and Observe on a desktop it docks into
  the tab bar's right end, a row already on the screen (at 1280 px the
  line wrapped to two rows with it); on a phone it still rides in the Menu
  in Operate and Observe.
- Pressing Torr or Pa in Monitor's drawer sent the page back to Operate:
  the gauge buttons carry a `data-mode` of their own and the view-mode
  binding was a bare `[data-mode]`. It binds the switch's own buttons now.
- Display is one card in the right rail, its heading owning four plain
  rows, Window, Median, Polling and Show, instead of a heading over four
  separate cards ("the display items are hidden uncomfortably there").
  Folded, its line says what it shows, such as `1 h · median 5 · Plasma`.
  This run is one card the same way.
- Sampling, Window, Median and Show are pulldowns ("we don't have to make
  all the buttons for all the samplings. We can use a pulldown selector").
  Sampling shows the time the rig holds, a time set at the rig that is not
  on offer included, and is gated like the buttons it replaces. Show reads
  `custom` while the curves are picked by hand. Remembered choices carry
  over.

## 4.25.0 — 2026-10-02

- The PID lights a cold plasma on purpose now, not by accident (queezz,
  2026-10-02: "Since PID could light a cold plasma, that means we should
  try and improve it"). With no discharge it does not regulate, it walks:
  from 1000 mV up at 25 mV/s, the pace of the one clean cold start of that
  day, whatever setpoint was asked for. Before, the pace was the integral
  of an error that says nothing while the source is unlit, so a higher
  setpoint walked faster.
- It never walks past 1900 mV without a discharge. At the ceiling it
  holds, and the Log says so in red. Before, nothing stopped it short of
  the supply's own voltage setting.
- When the plasma lights, the loop takes over from the drive it reached.
  An arc's 0.2 to 0.3 s dropout is not taken for the plasma going out; a
  plasma that stays out for two seconds brings the drive down to the
  ceiling, and the loop lights it again from there.
- The five numbers are in `settings.yml` under `Plasma Current PID`
  (settings 1.7). The Log says each time the loop changes between
  walking, holding at the ceiling and regulating.

## 4.24.0 — 2026-10-02

- The Settings group is gone (queezz, 2026-10-02: "the right rail on the
  controlunit is very long when I want to access something simple like IG,
  or sampling. I say we get rid of the settings group as it is. It hides
  controls from me"). Sampling and QMS sync stand on the status line beside
  the measuring and live pills, small, as he drew them on 2026-09-15:
  Sampling as its four times in a row, QMS sync as a sliding two-state
  switch whose name lights green while the line is on. The ion gauges are
  a rail card of their own, directly under Operator and access.
- Nothing was copied: the same buttons, gates and anchors moved, so
  `#sec-acquisition`, `#sec-sync` and `#sec-gauge` still land. Observe
  hides all three, Monitor keeps them.
- A status sentence arriving or leaving moves neither the two setters nor
  the readouts under them.

## 4.23.2 — 2026-10-02

- Taking over no longer starts from a stale field. The gas, cathode Drive
  and PID setpoint fields follow what the rig holds until their reader
  edits them, and every draft is dropped when control changes hands. On
  2026-10-02 a laptop took control from a phone, stepped down from the 0
  its Drive field had held since page load, and put the plasma out
  (queezz: "Need to address this issue when taking over").
- With the PID holding the cathode, its command is shown beside the
  setpoint, and the Drive field reads it, so Manual carries on from where
  the loop was ("there is no signal voltage exposed from PID run").
- The Cathode V and I cards and the output lamp no longer blink. A reading
  that goes missing is held unchanged for ten seconds, then the cards turn
  grey with a dash and the reason ("We should not blink, and we shouldn't
  change state. But we can gray those Kikusui panels when there is no
  response for a reasonable time"). The supply had answered every poll of
  that run; the page was giving a reading up 1.5 s after a 1 s poll.
- An hour and more at 0.1 s stays on the charts: past 20,000 points the
  browser thins the older half instead of dropping it ("1 hour plot cuts
  of data").
- The freshness pill says how far the rig's screen is behind its reader,
  when it is.

## 4.23.1 — 2026-10-02

- Switching the Kikusui's output waits for the supply's own answer to
  agree before it reports. The readback was asked the instant after the
  write, while the supply was still switching, so every press was logged
  as "ON sent, readback 0" or "OFF sent, readback 1"; it now asks again
  for up to 0.6 s and says "(confirmed)" when the supply agrees, and a
  mismatch only when it lasts.

## 4.23.0 — 2026-10-02

- The plasma-current PID takes over from the drive the cathode already
  holds. Its first command used to be 1000 mV plus forty times the error
  times the seconds since anybody last touched the loop: on 2026-10-02 the
  three engagements started at 1728, 1759 and 1000 mV, and the third put
  the plasma out (queezz: "Manual to PID failed this time"). Engaging now
  starts the loop's clock and sets its integral so the first command is the
  manual drive, then moves at the integral's pace.
- Engaged with the cathode off, the loop starts at 1000 mV and walks up
  from there, the one cold start of 2026-10-02 that lit without overshoot.
- The Log carries a line per engagement with the starting drive. Changing
  the setpoint of a running loop does not restart it. The loop's step
  follows a mid-run change of sampling time.
- The file records the manual cathode drive in `PresetV_cathode`, which
  read 0 through every manual stretch before. Setting a manual value no
  longer writes 0 to the DAC for an instant first.
- The loop is this program's own forty lines (`cathode_loop.py`), tested
  against the three engagements; `simple-pid` is no longer a dependency.
  Gains are unchanged (30 mV/A, 40 mV/A·s); the range is 0–5000 mV, all of
  the DAC, where it was 1000–5500.

## 4.22.3 — 2026-10-02

- A long fast run no longer chokes the program. The whole run used to be
  copied at every delivery, so a delivery cost as much as the run was long:
  two days into the 0.1 s run of 2026-09-30 the main thread was 25 hours
  behind, the window and the web view had stopped answering, and the rows
  waiting behind it were lost when it was killed (queezz, 2026-10-02:
  "ControlUnit really hangs"). The window now remembers a run in a bounded
  store filled in place, 200,000 rows at most with the older half thinned
  when full, so a delivery costs the same at any length (1.5 ms measured
  off-rig at 1,000 rows and at 180,000).
- The file is written before anything is drawn.
- A delivery that arrives more than 2 s late is not redrawn, so the thread
  catches up; the Log says so once each way, `/api/state` carries the lag
  as `data.behind`, and `/api/health` is `degraded` with "screen N s behind
  the reader" while it lasts. Before, every surface said `live` over
  readings a day old.

## 4.22.2 — 2026-10-02

- The Hall sensor's resting point is 0.4961 of its supply, as measured on
  2026-09-30 and 2026-10-02, instead of the ideal 0.5 (owner decision
  2026-10-02, "Update settings"). An un-zeroed plasma current now reads
  about 0 A with no discharge where it read -0.098 A, and a PID setpoint is
  the Hall current. Each file's header carries the formula it was written
  with; files up to 2026-10-02 are 0.098 A low. Settings version 1.6.

## 4.22.1 — 2026-09-30

- Remote starts enabled, as requested by queezz. Local still blocks browser
  setters and releases control. Operator, lab-word and command-specific
  gates remain in place; acquisition does not start automatically.

## 4.22.0 — 2026-09-30

- Correct plasma current using the Hall sensor's measured supply: channel 1
  (Vhall) is read beside Ip on channel 0, with a 10 V range for PSU
  headroom. The existing current display, CSV and PID use the paired ratio;
  no voltage readout is added. Both raw voltages and the conversion formula
  are recorded. Invalid references make current unavailable and hold PID
  commands, with loss/recovery logged. The 5 A/V scale remains provisional
  pending known-current calibration. Settings version is now 1.5.

## 4.21.0 — 2026-09-15

- The Kikusui's output can be switched off and on from the rig's Cathode dock and from the web Cathode card's lamp, the link's only two writes ever: `OUTP 0` and `OUTP 1`, held to that by a test, sent by the recorder's own thread between polls (or a one-shot connection when nothing is recording), confirmed by reading the state back, logged, and written as a row in the sidecar (owner decision 2026-09-15: "I want the one-off signal button in our control", then "Off and on. Why not? Then we have full cathode control when powered"). Off is a safety press, always allowed, and Stop all outputs sends it too; on is gated like every setter and refused while the supply is not answering. The lamp is green with the output on, grey off, dim while the telemetry is not fresh. AGENTS.md carries the dated amendment to the read-only rule.

## 4.20.0 — 2026-09-15

- The cathode supply's current is a curve on the Plasma current chart, `Ic`, in the cathode's orange on its own right-hand axis in amperes, with its own legend pill, on in the All and Plasma presets (queezz: "add cathode current to the current plot. So it'll be obvious when plasma is on... Is it the Hall sensor drifting or the plasma died"). Its points ride the sidecar's own timestamps in a second ring beside the ADC samples; a stale snapshot never repeats a point, and sample counts stay the ADC's.
- The Plasma current chart's legend carries a scale choice — auto, 0–1 A, 0–3 A — remembered per browser, so a steady discharge reads as a line and not as its noise (queezz: "plasma current when constant shows the noise instead of 0-1 or 0-3 A. Need some axis control").
- The cathode's colour is one constant, read by the server, the main thread and the stylesheet alike.

## 4.19.5 — 2026-09-15

- On the rig's screen Pu2 takes its place in the value browser's small row beside Pu and Pd, and the cathode supply's measured volts and amperes join that row as Uc and Ic in the cathode's orange (dashes while the telemetry is not fresh, a SIM mark on dummy data); the two Kikusui lines leave the Cathode dock, so the Scales dock beneath is no longer clipped. The two gauge rows are one row.

## 4.19.4 — 2026-09-15

- The rig's gauge rows are mouse-sized: 12 pt names and Torr/Pa boxes, 13 pt exponent spinners 34 px tall ("I built that for touch at first, but we never use touch"). The value browser is tall enough for its large row and its small row without a scrollbar.

## 4.19.3 — 2026-09-15

- The rig's three leading values go back to the size three have always fitted across the browser; six wrapped them and hid the gauges' row ("punished GUI"). The gauges stay small beneath.

## 4.19.2 — 2026-09-15

- On the rig's own screen the Hall sensor current and the two Baratrons lead the value browser and are written large; the two gauges, which have controllers of their own in the rack, follow small (queezz: "They have no displays but the ControlUnit").

## 4.19.1 — 2026-09-15

- The rig's own value browser spells out the five signals it has always fitted, three to a row, and not Pu2: with six the text wrapped and scrolled off the small screen (queezz: "we don't have to put ALL the signals in that tiny display on GUI. When I face the controlunit, I can see the IG block and read the value. But WebUI gets it all"). Pu2 is still plotted and recorded.

## 4.19.0 — 2026-09-15

- Every readout on the Live and Control tabs is a panel meter, drawn from queezz's own sketch: the name and its state tag small in the top-left corner, the unit small in the bottom-right, and the digits alone across the middle — sign always shown, mantissa large, a small "×10-" and the exponent digit at full height ("Like 5.00E-3, but nicer"). Small and big are the same card at two sizes; big sizes its digits from the card's width, so big is always bigger than small, at every width.
- The cathode supply's measured voltage and current are two more cards of the same strip, Cathode V and Cathode I, in an orange no other pen wears ("Why separate? ... it is the Cathode voltage current"); their tag says how the supply is answering (output on/off, SIM, stale, not recording...). The separate Kikusui panel is gone; the folded row carries Uc and Ic beside the six.
- The "below zero" tag is gone: the sign says it (queezz: "I know the - from +, don't I?"). "zeroed" stays.
- No plus sign on a positive number: a negative carries its minus and a positive a blank of the same width, so digits never shift and no pressure reads like a warning (queezz: "No sign means +, no?"). The digits stand centred and tall in the card, the corner texts in the margins. The Cathode control card, the two cathode readouts and any cathode curve share one orange.

## 4.18.2 — 2026-09-15

- The web Control tab's gauge card is "Ion gauges", its blocks headed "Upstream · Pu2" and "Downstream · Pd" (queezz: "Pu2 is ok for a short name, but in the gauges card... upstream/downstream is better"); each gauge's place is a `Place` key on its channel in settings.yml. The rig's dock rows keep the short name alone ("Waste of space, that!").
- Every painted switch on the rig's Control dock draws itself at the size its column gives it, so LOCAL no longer arrives as ".OCAL"; a press counts only inside the painted switch.

## 4.18.1 — 2026-09-15

- A freshly started run took only the first gauge's mode and exponent from the selectors; the upstream gauge Pu2 ran at the worker's resting 1e-3 while the page showed 1e-6, a thousand times high until its range was pressed again (queezz: "it was already selected. So it's a UI lie"). Start now pushes every gauge's pair. A test starts a run with both selectors moved and reads the worker's settings back.

## 4.18.0 — 2026-09-15

- A second ionization gauge, `Pu2`, upstream on ADC channel 16 (queezz, 2026-09-15: "I've connected upstream IG to channel 16"), with its own Torr/Pa mode and exponent selector beside the downstream gauge's on the rig's Control dock and in the web Control tab's Gauges group, and its own curve on the ion-gauge chart, in the readouts strip and in the All and Vacuum presets.
- Each ionization gauge now records its own mode and exponent in the data file: `Pd` in `IGmode` and `IGscale` exactly as before, `Pu2` in two new columns `IGmode_Pu2` and `IGscale_Pu2` appended after the original ones. `settings.yml` names each gauge's columns (`Mode Column`, `Scale Column`) and is at Settings Version 1.4; the worker builds rows from the column list instead of fixed positions.
- The Remote switch on the rig's Control dock painted itself at the size it wished for, not the size its column gave it, so at the dock's usual width LOCAL reached the screen as ".OCAL" (queezz, 2026-09-15: "fix the remote/local button"). Every switch now draws its track, its sliding part and its word from the widget's real size, shrinking or narrowing the word before ever clipping it, and answers only to presses inside itself; five tests hold each switch's words inside it at the dock's width.
- `/api/gauge` takes a `gauge` name; a body without one still means `Pd`. `/api/state` carries every gauge's pair under `setpoints.gauges`, with `ig_mode` and `ig_range` still the first gauge's.

## 4.17.1 — 2026-09-15

- A Kikusui recorder whose stop outlived its 1.5 s wait left its reference behind, so every later Start of that GUI session refused with "previous logger is still stopping" although the thread had ended moments later. Start now checks whether that thread is actually alive and clears the stale reference when it is not. Recording, LAN loss and shutdown order are unchanged.

## 4.17.0 — 2026-09-14

- Give measured Kikusui filament voltage and current full WebUI readout cards in all three modes, with small/big sizing, an independently remembered fold and recording/output status. Remove the unwired analog Cv placeholder from the manual cathode measured-voltage display.
- Publish a separate Kikusui snapshot through the main-thread status record. Its freshness ages independently of ADC data; missing/stale measurements are withheld, and the browser expires readings even if a request hangs or the Pi stops answering. Recording and manual-drive behavior are unchanged.

## 4.16.0 — 2026-09-14

- Show Kikusui measured voltage/current and recording/output status below the Cathode panel's manual controls. The main thread reads a locked copy of flushed telemetry every 500 ms; unavailable, stale and stopped records never leave old measurements looking live.
- Verified six read-only polls from the Pi to the supply with output off (2.8–3.3 ms per voltage/current/output poll). Deployment and an operator-run discharge/bake remain pending while the rig is acquiring.

## 4.15.0 — 2026-09-14

- Optionally log Kikusui filament voltage, current and output-enable state at 2 Hz beside each ADC run in a separately timestamped `kikusui_*.csv`. Include software cathode command, PID target, identity and query time, so ordinary manual discharges and bakes can establish baselines before PID work.
- LAN timeout, malformed response or disconnect writes an unavailable row, warns once per outage and retries without changing manual drive or blocking ADC acquisition. Reconnect sends queries only and verifies instrument identity. Shutdown interrupts reads/waits after hardware shutdown.
- Machine-local configuration is opt-in; dummy hardware cannot contact a real supply. PID behaviour, ADC columns and live readouts remain unchanged in this first recording stage.

## 4.14.1 — 2026-09-14

- Monitor on a phone had no way out: 4.14.0 moved the mode switch into the top bar's Menu, and Monitor hides the top bar ("Observe trapped me. No tri-state toggle anywhere"). The switch now docks into Monitor's own strip beside Display and Full screen on a phone, into the Menu in Operate and Observe, and stays in the header at wider widths; one element, moved, never copied. Escape walks back one mode at a time to Operate. A test fails if any mode ever renders no mode switch again.

## 4.14.0 — 2026-09-14

- Every card on Live folds to one row that still shows its numbers, each independently, remembered per browser: Gas flow, Cathode, the readouts strip, each chart, and the right rail's groups. Start/Stop never folds (queezz: "I can simply scroll down, they are not in the way"). The header is pixel-identical folded or open; the fold mark is a chevron at the row's right end, one CSS rule. On a phone the left rail goes from about 900 px to 200 px with gas and cathode folded.
- Folded readouts are the five values in their colours on one line, no label and no size switch; folded charts are their title, Zero and span; gas lines inside Gas flow are one row each with Applied and Measured said once.
- Big readouts are one row per card, name beside the number, about half the height.
- Stop all outputs leaves the left rail: it lives at the foot of Operator and access, and in the phone's Menu together with the Operate | Observe | Monitor switch, which no longer takes a fixed row on the phone.

## 4.13.0 — 2026-09-10

- ADC sampling follows monotonic deadlines, including processing in the requested period. Overruns skip and count missed slots without fabricating rows or catch-up bursts.
- Prepare one typed DataFrame per batch, retain numeric history types, and vectorize plot timestamps. Off-device three-row preparation fell from 20.8 to 0.84 ms; rig timing still needs validation.
- Log bounded timing summaries for ADC stages and main-thread delivery, including slow successful reads and the slowest channel. Ready-bit polling yields and uses an elapsed timeout.
- Emit completed buffered rows at worker Stop; discard partial scans and averages. Initial batch size follows configured sampling. Application-exit queue flushing remains a separate lifecycle issue.
- Save the ADC investigation and add an off-device reproducible benchmark. No rig deployment in this session.

## 4.12.2 — 2026-09-10

- Phone navigation puts Log and Lab behind Menu; the view-mode selector starts the page and scrolls away instead of covering the readings.
- H₂ and O₂ fold independently, remember their folds, and keep applied/measured feedback visible. Draft values survive closing and reopening.
- Fully collapsed phone plots keep only the title and curve switches, about 71 px high. The curve press restores the plot controls.
- Reloading an Access deep link now lands its heading below the header.
- Recorded the September 10 plasma run analysis: 20,257 complete rows through a deliberate Stop, no reported ADC failures or recoveries. Continued acquisition is confirmed; a retry rescue and the earlier I²C fault hypothesis are not established by this run.

## 4.12.1 — 2026-09-10

- The Cathode group's heading is one line, "Cathode" with a PID | Manual switch beside it: one pill with a sliding thumb, not two buttons linked in code (queezz, 2026-09-10: "for toggles I like visual toggles"). Built as a reusable component for the page's other two-state choices.
- Settings in the right rail is open by default and still folds, remembered per browser ("I don't like IGs hidden by default").
- The "Reading this page" card is gone; its sentences live in the Web View docs ("the towel of explanation text belongs in docs or in pihti-log, not in a card of control UI").

## 4.12.0 — 2026-09-10

- The left rail is the real control: Start/Stop, Gas flow, Cathode, Stop all outputs. QMS sync, Sampling and Gauges moved into a folded Settings group in the right rail, after Display, folded by default and remembered per browser (queezz, 2026-09-10: "I don't use those often"). Observe hides it; Monitor reaches it through the right-rail drawer. Deep links to the moved sections still land and open the fold.

## 4.11.2 — 2026-09-10

- Small readouts are small: a card is one compact row of name, number and unit with nothing reserved beneath, about half its former height; big keeps the large figure. "as measured" is gone.
- A readout is always a number: a Baratron below zero shows its signed value in the value's own size, with a small "below zero" tag beside the name instead of words in the number's place and a residual line. A held baseline shows a "zeroed" tag the same way. No card changes height between polls. The detection-limit paragraph under the Baratron chart is gone; the reasoning lives in the docs.

## 4.11.1 — 2026-09-10

- The web view no longer prints a line per request to stderr: on the rig, 4.11.0's new stderr file was filling with the browser's polls at one line every two seconds. Werkzeug's request log is set to warnings only; a real error still reaches the file.

## 4.11.0 — 2026-09-09

- The ADC reader survives a board that stops answering: a failed I²C read is logged once, retried every half second and logged again every 30 s until the board answers, instead of ending the thread silently; a row that cannot be recorded is dropped and the loop goes on; a conversion that never finishes raises instead of spinning forever. The main thread says "Reader lost" in the log when samples stop for twice the stale line, and "Reader back" with the gap when they resume. The launcher keeps the program's error output in `~/work/cudata/controlunit.stderr.log`.
- Two ways to drive the cathode, side by side on the rig's Cathode dock and on the web Control tab: the plasma current PID in amperes, and a Manual drive in millivolts held on the cathode DAC with the PID off. Setting either turns the other off. The manual drive used to be the Settings dock's "Output voltage" and was not on the web at all. `POST /api/cathode` takes `{"mv": 0..5000}` or `{"off": true}`.
- AGENTS.md names the rig's neighbours and where their records are read: PIHTI Log is the Obsidian vault's journal file.

## 4.10.0 — 2026-09-09

- Mass-flow drafts support direct typing and ±1000/100/10/1 mV buttons. Set applies the draft; larger red applied values and separate measured values stay tied to rig feedback.

## 4.9.0 — 2026-09-09

- Pair pressure curves by vessel: Pu + Bu and Pd + Bd, with independent log/linear axes, remembered grouping, and baseline controls beside their curves. Original gauge grouping remains available.

# Changelog

## 4.8.6 — 2026-09-09

- Compact status, command feedback and readout size into one wrapping header above the readings, removing the reserved blank feedback row.

## 4.8.5 — 2026-09-09

- Keep the mode switch at a stable top position instead of the distant bottom edge.
- Use the full viewport width in Monitor and divide available plot height between active panels.
- Default Monitor to big readouts with its own saved size preference.
- Bring Window and Median directly onto Monitor, reusing the existing controls.
- Remove the duplicate Poll label.

## 4.8.4 — 2026-09-09

- Use ControlUnit as the home tab and remove the duplicate Live link.

## 4.8.3 — 2026-09-09

- Label negative Baratron readings Below zero and retain signed residuals.
- Distinguish nonpositive log exclusions from missing data; break lines across excluded samples and avoid an arbitrary empty log axis.
- State that the detection limit is not characterized; do not fabricate a cutoff from full scale or visible noise.

## 4.8.2 — 2026-09-09

- Allow gauge mode/range preparation before acquisition, retaining Remote, access and operator gates. Publish the prepared setting immediately and apply it when ADC acquisition starts.

## 4.8.1 — 2026-09-09

- Anchor the Operate/Observe/Monitor switch at the bottom center with fixed button widths, so changing modes never moves the next target.

## 4.8.0 — 2026-09-09

- Unify Live and Control under Live with Operate, Observe and Monitor modes.
- Keep mode buttons beside readouts and preserve plot history and display preferences when switching.
- Retain `/control` as an Operate alias and old normal-mode bookmarks as Observe.
- Monitor provides a Display drawer; Observe and Monitor hide hardware setters.

## 4.7.2 — 2026-09-09

- Place small/big beside readouts on Control, Live and Monitor.
- Give QMS sync a dedicated status/control card near Run.
- Move baseline zero buttons into their corresponding Control plot headers.
- Separate sampling, gas, plasma and gauge controls into spaced, tinted cards; enlarge sampling choices.

## 4.7.1 — 2026-09-09

- Bound top navigation to the workspace width on every tab.
- Show gauge controls by default; add gas/plasma/gauge color hints and
  shorter output feedback labels.
- Give collapsed charts a hint to click their curve pills.
- Keep the selected operator visible and match normalized roster options
  to the saved identity while preserving full display names.
- Show Access saved and a Change action instead of prompting again.

## 4.7.0 — 2026-09-09

- Fuse operation controls, held/measured output feedback, live readouts and
  trends on Control. Reuse Live's rendering and a single state poll.
- Keep display choices in the right rail; expand operator/access, gauge
  settings and run details when needed. Preserve Live and Monitor.
- Let a deliberate curve restoration override flat-curve suppression;
  presets restore automatic behavior. Preserve nonpositive log handling.
- Open expandable sections when following or reloading their deep links.

## 4.6.1 — 2026-09-08

- Put each pressure chart's log/linear switches beside its curve pills.
- Give Start and Stop prominent, stable positions at the top of the Control
  rail; move control ownership, operator name and the lab's word into that rail.
- Keep the main setter panel compact, with plain group names. Keep Stop all
  outputs available as a separate outlined action.
- Preserve readout sizing, smoothing, presets, Monitor mode and curve suppression.
- Repair the existing GitHub test workflow's checkout import command.
