# Fast sampling stepped down on an idle rig, and 4.36.0's gains at the slower rates — 2026-12-18, 4.37.0

**Not deployed.** Committed locally on `master` on top of 4.36.0, not
pushed, not pulled to the rig; the rig, the Pi and ControlUnit there were
not touched. The deploy of both is queezz's decision.

The ask came from the pihti-log session on queezz's word. The rig had gone
on recording at 0.01 s for 72 hours after the 12-17 run
(`cu_20261214_184707.csv`, 978 MB, 12-14 18:47 to 12-17 20:18). His words:
"And the rig ran 0.01s sampling for 72 hours! 1GB of mostly useless data!
Ah, the busy students...". When that session proposed dropping fast
sampling back to 1 s after a while, he answered "1s during work is bad..",
and approved its brief ("Yes, send it"): check (10, 5) with the slew at the
PID steps the slower sampling choices give, without a workaround if it
fails; and slow the sampling only on an idle rig, never during work, giving
the operator's rate back the moment work starts.

## 1. 4.36.0's gains at 0.1 s and 1 s sampling

### How the loop steps at each rate

The reader calls the loop on every row; the loop steps when the time since
its last step reaches its sample time, `sampling * STEP`
(`DeviceThread.set_sampling_time`, `ADC.set_sampling_time`):

| sampling | rows | loop sample time | what a step sees |
| --- | --- | --- | --- |
| 0.01 s | every ~0.053 s (the reader cannot go faster; rig, 12-17) | 0.05 s | every row, one conversion |
| 0.1 s | every 0.1 s | 0.3 s | every 3rd or 4th row, one conversion |
| 1 s | every 1 s | 1 s | every 1st or 2nd row, the mean of five conversions 0.2 s apart |
| 10 s | every 10 s | 10 s | every row or two, the mean of fifty |

At 0.1 s and 1 s the sample time is a whole number of row intervals, and
the read time's jitter (39 ms mean, ±8 ms, from the rig's own 12-17 timing
lines) leaves more than half of them a few milliseconds short, so the step
falls to the next row. In the replay 60 % of steps are the longer ones
(0.4 s, 2 s). It makes no difference to the margins (below), so it was left
alone and written into directions.

### The replay

`data/rig/2026-12-17/analysis/slowstep.py` (git-ignored, beside the data).
The repository's own `CathodeLoop` with `PID_GAINS` and the 5 mV/s slew,
against the discharge fitted to the four swinging minutes of 12-17 (dead
time, lag, logistic; `.agents/log/2026-12-17-softer-pid.md`), run on a
0.01 s clock of its own. Rows and conversions are timed as the reader times
them, with the read jitter above. Judged on the true current, not the
recorded rows, because a 1 s mean would hide a swing. The linear margins
take the discrete PI, the hold, the discharge and the row's mean exactly,
and ignore aliasing.

| | 0.01 s | 0.1 s | 1 s | 10 s |
| --- | --- | --- | --- | --- |
| gain margin, the four states | 2.6–3.1 | 2.3–2.8 | 1.6–2.2 | 0.5–1.1 |
| phase margin | 70–90° | 67–89° | 43–81° | — |
| worst \|Ip − 1.5 A\| held, the four states | 0.007 A | 0.012 A | 0.016 A | swings, up to 0.9 A off, every 34–38 s |
| steepest still held, × each fitted state (simulated) | 3.3× (18:00) | 2.4–3.1× | 1.6–2.3× | — |
| −3.5 mV/min drift: mean / worst error | +0.012 / 0.018 A | +0.012 / 0.025 A | +0.012 / 0.033 A | — |
| +20 / −20 / +50 mV shift, back within 0.1 A | 10 / 9 / 20 s | 10 / 8 / 19 s | 10 / 20 / 21 s | 87 s / never / never |
| the 18:17:42 arc: drive moved, settled | 7 mV, 2.4–3.0 s | 8 mV, 3.1–5.3 s | 9 mV, 5.1–11.2 s | 42–58 mV, never |

The "steepest still held" row is the simulated gain margin: the narrowest
logistic each rate still holds at 1.5 A without leaving 0.4 A of it more
than 2 % of the time. With every step even (the loop's sample time 3 %
short of the rows), the 18:00 state gives 1.65 mV at 0.1 s and 2.74 mV at
1 s, against 1.67 and 2.79 mV with the skipped steps.

**So:** at 0.1 s the loop keeps nearly all its margin. At 1 s it still
holds every fitted state, but the margin is thin: a discharge twice as
steep as 18:00's, which 0.01 s and 0.1 s both hold, rings at 1 s, every
7 to 8 s (0.95 to 2.17 A), and a −20 mV change takes twice as long to recover. That is
queezz's "1s during work is bad", in numbers. At 10 s it swings, as the
existing directions item said.

No workaround was added: nothing failed at 0.1 s or 1 s. The cleaner
option, a loop that steps on its own fixed clock apart from the logging
rate, is in `directions.md` for queezz, beside the old item on the PID at
5 or 10 s sampling, with the skipped steps as a small item of its own.

The replay is pinned in `tests/test_cathode_loop_1217.py` (`replay_at`,
11 tests): every state held within 0.05 A at 0.1 s and 1 s, starting 8 mV
off; a discharge twice as steep as 18:00's held at 0.1 s and swinging at
1 s; the arc moving the drive under 10 mV and settled within 8 s at 0.1 s
and 15 s at 1 s.

## 2. The idle step-down

`controlunit/idle_sampling.py` decides; the main thread reads the rig and
applies (`MainApp._check_idle_sampling`, on a 1 s `QTimer`,
`IDLE_CHECK_MS`).

- **Idle** is all of: the Kikusui's own output read off by fresh telemetry
  (`_cathode_output_state() == 0`); no output holding anything, as the web
  record has them (`live_outputs`: gas 1 and 2, the cathode drive, the PID
  setpoint); and the last delivered Ip, after its zero, read and not above
  `_lit_above()`. Anything not known is work: telemetry lost, stale or
  never configured, a reader called lost, Ip not read. On a rig with no
  supply link the rate is never stepped down. The rig's Kikusui file of
  12-17 has one gap over 2 s in 9690 rows (the stale line is 2 s), so a
  healthy link will not make the guard flap.
- **The half hour** (`IDLE_AFTER_S = 1800`) counts from the last of those
  to become true and starts again whenever a person chooses a rate: the
  Set button, a browser's sampling, or a Start. Other presses (a gauge's
  mode, a zero) do not count. The half hour was the brief's suggestion.
- **Down:** a rate below `STEP_DOWN_BELOW_S = 1 s` goes to
  `IDLE_SAMPLING_S = 10 s`, the rig's overnight rate (directions, settled
  2026-09-04; queezz 2026-09-15, "set the sampling to slow 10s for
  overnights if I forget"). 1 s and 10 s are left alone. Log:
  `ADC sampling 0.01 s -> 10 s: the rig has been idle for 30 min (supply
  output off, no plasma, no output set). 0.01 s comes back as soon as the
  supply's output is on, an output is set or the plasma lights`.
- **Back:** at the first look that finds work, the rate last chosen, with
  `ADC sampling back to 0.01 s, the rate last chosen: <why>`, the why being
  "the cathode supply's output is on", "outputs live: gas flow H2" (the
  record's H₂ written as H2: the Log is ASCII), "the plasma is lit (Ip
  N A)", or one of the not-knowing reasons.
- **The screen:** both go through `_apply_sampling`, the path a person's Set
  now uses too, so the dock's combo, `self.sampling`, the watchdog's
  allowance for the change and the web record always say the rate in
  force. The screen memory keeps the person's rate (`IdleSampling.remembered`),
  never the guard's 10 s, so a program start comes back at it.
- **A Stop while stepped down** puts the person's rate back on the combo,
  with `ADC sampling back to 0.01 s, the rate last chosen, for the next
  Start`, so the next run starts at it.

What it does not do:

- The reader takes a new rate when the period it is in ends. Coming back
  from 10 s, the first fast row can be up to ten seconds after the "back"
  line, as it always has been when a person sets 0.01 s from 10 s. A PID
  engaged in those seconds sees one more 10 s row. In practice the supply's
  output and the gas come on before the PID, and each brings the rate back.
  Ending an averaged period early on a change is in directions, not built.
- It never changes a rate while anything is set, so a run left with gas
  flowing overnight is not stepped down.
- Settable idle time and slow rate: a question for queezz in directions,
  like the gains.

## Tests added

- `tests/test_idle_sampling.py` (19): the constants; down after the half
  hour and once; 1 s and 10 s never; nothing while any work or not-knowing
  is reported; a break or a person's choice restarts the half hour; back at
  the first sign of work, then another half hour; a person's choice while
  stepped down is theirs; the memory keeps the person's rate; a stop gives
  it back.
- `tests/test_qt_acquisition.py` (5 tests, 10 cases), on a real dummy run:
  the guard's Ip is the last delivered row's, after the Ip zero, and none
  before a row arrives or after a stop; 0.01 s steps down after 30 min, the combo, reader, `STEP` and web record
  say 10 s, the Log line is ASCII, the memory keeps 0.01 s, the supply's
  output on brings 0.01 s back at once and the watchdog judges by 10 s
  until a fast row; stale or lost telemetry, gas set, the PID set, a lit
  plasma or Ip not read never step down; a gas setpoint while stepped down
  brings the rate back in plain ASCII words; a stop while stepped down
  starts the next run at the person's rate, and a person's own 10 s is
  remembered as theirs.
- `tests/test_cathode_loop_1217.py`: the slow-step replays above.

## What this cannot prove

Everything in the 4.36.0 handoff's list still stands: one evening's fit,
the calm half not fitted, a discharge that flips by itself, no gas in the
model. Beside it: the row timing at 0.1 s and 1 s is modelled from the
rig's 30-second timing summaries, not from row-level data with the PID on
at those rates; the averaged row's conversions are modelled as instants;
and no run at 1 s with the PID on has been read. The guard was run on
dummy hardware only, its clock the test's; on the rig the half hour, the
"back" line's timing and the screen have not been seen.

## Verified

Gates, 2026-12-18: `970 passed` (everything but `test_qt_acquisition.py`,
in one process); `qt_acquisition: 57 run one per process, 0 not passed`
(run one per process because together they crash on this Windows machine,
as since 2026-12-14), and the 58th, the guard's Ip from delivered rows,
added after that run and passed on its own; `mkdocs build --strict`
built. Off-rig, dummy hardware only.

## Left

- **Deploy** 4.36.0 and 4.37.0: queezz's. Then the rig's Log should show
  one "ADC sampling ... -> 10 s" line half an hour after a run's outputs
  are off, and a "back to" line when the next run's supply comes on.
- **The students' Manual test at mid-swing**, still pending: when Ip
  swings, set Cathode to Manual at the middle of the swing for 30 s
  (vault note "Ip oscillations under the PID 2026-12-17", test 1).
- **Questions** for queezz in `directions.md`: settable idle time and slow
  rate (new), beside settable gains and hold-or-stop from 12-17; the loop
  on its own clock, the skipped steps and the period that runs to its end
  are under "Ready to build".
- **The vault note** has a line in item 5 of "For the next run".

agent: claude

**Correction, later the same day (ADC spoof session).** The file ran at
0.1 s from 12-15 16:38:29 to 12-17 17:22:13 and at 0.01 s only from 17:22:13
to 20:18 (and 22 s on 12-15), not 0.01 s for 72 hours; see
`2026-12-18-adc-spoof.md`. The step-down covers both rates.
