# A slower PID, slewed, that holds with the supply off — 2026-12-17, 4.36.0

**Not deployed.** Committed locally on `master`, not pushed, not pulled to
the rig; the rig, the Pi and ControlUnit there were not touched. The deploy
is queezz's decision: students run the rig.

The ask came from a pihti-log session on queezz's word. He had asked it to
help a student understand the Ip swing of Mizuno's argon/deuterium boron
sputtering run of 2026-12-17 (vault note `Experiments/Troubleshooting/Ip
oscillations under the PID 2026-12-17.md`), asked whether it can be fixed
in code, and said "Start it". The brief was to soften the PID with
evidence, add a slew limit, stop the loop walking up with the supply's
output off, and not make the gains settable from the page.

## What the run showed (read-only, from the earlier session)

ControlUnit 4.35.0, PID on Ip at 1.50 A from 17:20 to 18:46. For about 40 of
80 minutes (17:21–17:49, 17:58–18:07, 18:37–18:40) Ip sat at 0.72 A, rose
to 2.4 A in about a second, sat there and fell back, every 4.6 to 5.5 s.
2.4 A on the Hall scale is the preanode supply at its current limit. The
drive was a ±45 mV triangle whose slopes are the integral term on those two
levels. The other 40 minutes the same gains held 1.50 A: the discharge
changes state. The rows, the Kikusui file and the log are in the
git-ignored `data/rig/2026-12-17/`.

## The fit

The new scripts are in `data/rig/2026-12-17/analysis/` (git-ignored,
Dropbox): `plant.py` (model, a small Nelder–Mead, as the venv has no
scipy), `fit_plant.py`, `sim.py`, `margins.py`, `phase.py`, `recover.py`
and `arc.py`.

Model, fitted open loop, with the recorded drive in and the recorded Ip
out, on a 0.05 s grid:

    drive --dead time L--> first-order lag T --> x
    Ip = lo + (hi - lo) * logistic((x - x0) / w)

| minute | T (s) | L (s) | x0 (mV) | w (mV) | steepest (A/mV) | R² |
| --- | --- | --- | --- | --- | --- | --- |
| 17:30 | 0.97 | 1.17 | 1745.5 | 6.49 | 0.066 | 0.988 |
| 17:40 | 0.97 | 1.09 | 1698.5 | 7.06 | 0.059 | 0.985 |
| 18:00 | 1.59 | 0.98 | 1581.9 | 4.63 | 0.084 | 0.991 |
| 18:38 | 0.57 | 1.31 | 1435.2 | 9.45 | 0.042 | 0.922 |

About 1 s of dead time and 1 s of lag, which looks like the filament
heating, though the parts were not measured apart. The raw rows show the
same thing: Ip keeps rising for a second after the drive has turned down.

## What the simulations showed

The loop is stepped as the reader steps it at 0.01 s sampling, with 0.01 A
of noise on Ip.

- **Today's gains (30, 40) reproduce the swing.** In all four fitted
  states they settle into a floor-to-limit cycle with a period of 4.8 to
  5.6 s and 73 to 105 mV of drive peak to peak; the rig showed 4.6 to
  5.5 s and about 90 mV. The fit never saw the period. Linear analysis at
  the curve's steepest point agrees: gain margin 0.52 to 0.69 (below 1 is
  unstable), phase margin −33 to −64°, ringing at 4.9 to 5.2 s.
- **(10, 5) holds every fitted state.** Ip sd 0.01 to 0.03 A, worst 0.03 to
  0.13 A off the setpoint (the larger figure with the operating point
  wandering). Gain margin 2.6 to 3.2, phase margin 70 to 90°. In
  simulation it still holds a discharge 2.7 to 3.3 times steeper than each
  fitted state; the old gains held only one 0.56 to 0.74 times as steep.
  This also bounds the calm half of the evening: the old gains held it, so
  its curve was 1.4 to 1.8 times gentler or more, if its lag was the same.
- **Drift.** With the drive 1.5 A needs falling 3.5 mV/min, (10, 5) follows
  it about 0.01 A behind (in theory drift/Ki, 0.058/5).
- **The arc of 18:17:42**, replayed as one 0.66 s missed read followed by
  0.37 A for 0.75 s, in a state half as steep as 18:00 that the old gains
  can hold. Old gains: the drive moves about 100 mV, Ip goes 0.9 to 2.4 A,
  and it settles after 30 to 50 s. The rig did much the same: 61 mV in one
  step, about 110 mV in all, 0.3 to 2.4 A, about 20 s. New gains with the
  slew: the drive moves 7 mV, Ip stays within 1.45 to 1.65 A, and it is
  back within 0.1 A in 2.5 s. Without the slew the new gains move it
  19 mV and take about 7 s.
- **A change of state** (the drive needed jumps at once): ±20 mV is back
  within 0.1 A in 10 to 11 s, and +50 mV in 21 s. The old gains never
  settle in the steep state.
- **Pace.** A discharge 100 mV short of its drive reaches the setpoint in
  35 to 38 s in the model (it sits at the 0.72 A floor, so the error is
  only 0.78 A), and 50 mV short in 21 s. The old loop took 3 to 6 s and
  then swung. After the cold start at 17:20:30 the old loop took the drive
  from 1738 to 1890 mV in about 20 s; at 5 mV/s that climb takes about
  30 s.

## Gains chosen, and why

**Kp 10 mV/A, Ki 5 mV/(A·s)**: the brief's suggested start, and the
numbers support it.

- (5, 5) is the close alternative. It has more gain margin (4 to 5, so it
  tolerates a steeper discharge) and recovers from a change of state 1 to
  3 s sooner, but has 11 to 13° less phase margin (58 to 79°). Both
  tolerate about 2.6 s of extra delay. If a run on 4.36.0 still rings,
  halving Kp to 5 is the next step.
- (10, 3) has more of both margins but takes twice as long over a change
  of state (18 s for 20 mV).
- (15, 5) and (20, 10) come down to gain margins of 1.3 to 2.3.
- A gain margin near 3 means the discharge can get three times steeper
  than the worst state seen before this loop rings.

**Slew 5 mV/s** (`DRIVE_SLEW_MV_PER_S`). It adds no small-signal margin:
the steepest discharge (10, 5) holds is the same with it or without it
(w 1.45 against 1.50 mV). Its job is to keep a moment from moving the drive
far: an arc, a missed read, the proportional answer to Ip flipping.

- At 2 mV/s, a change of state takes 18 s.
- At 10 mV/s, an arc moves the drive 13 mV.
- At 5 mV/s, an arc moves it 7 mV and a change of state takes 11 s.

In steady regulation it never binds: Ip moves by about 0.013 A per row,
about 0.13 mV of proportional answer against 0.25 mV of slew per step.

## What changed in the code

- `controlunit/devices/cathode_loop.py`: `CathodeLoop(..., slew=None)`. A
  regulating step moves the drive by at most `slew` × elapsed. Elapsed is
  capped at one second, or one sample time where that is longer, so a
  step after a stalled read cannot make up the whole gap. While the slew
  holds the drive back, the integral grows no further than the drive it
  allowed and is never moved the other way.
  - The first version froze the integral outright. That made the drive
    move at about half the slew whenever Ki·e was faster than the slew,
    and the weak-discharge test caught it.
  - With the rule as built, an arc's proportional kick neither winds the
    integral nor comes back as a kick of the other sign: the drive returns
    exactly to where it was.
  - `engage`, `ramp` and `hold` are unchanged.
- `controlunit/devices/adc.py`:
  - `PID_GAINS = (10.0, 5.0, 0.0)` and `DRIVE_SLEW_MV_PER_S = 5.0`, passed
    to the loop.
  - The new signal `set_supply_output(bool)` (DirectConnection, like the
    setpoint's) sets `_supply_output_off`.
  - While it is set, `plasma_current_control` calls `self.pid.hold`
    instead of the lit/unlit logic, and `_say_loop_state` says once, in
    red: "Plasma current PID: cathode supply output off; holding the drive
    at N mV, not walking it up, until the supply's LAN link reads the
    output on again. Turn the PID off to take the cathode by hand". When
    it clears, the loop holds a further `REHEAT_S` (5 s) while nothing
    reads lit: "cathode supply output on; holding N mV for up to 5 s while
    the filament heats". Then the existing logic takes over. A discharge
    that lit is regulated from the held drive. With nothing lit, the loop
    walks up at 25 mV/s toward the ceiling, or holds a lost discharge's
    drive, as it always has.
  - The lit/unlit clock keeps time through both holds, so a discharge that
    went out with the supply is not called lit when the output returns.
  - The 5 s is a guess. The discharge answers about 2 s late even at
    temperature, and a cold filament is slower. A reviewer's simulation,
    with an ignition model of its own, had the walk begun at once relight
    argon 80 to 140 mV high and sit at the preanode limit for 12 to 30 s.
    With 5 s of hold that came down to 0 to 9 mV (59 mV in the steepest
    state).
- `controlunit/main.py`: `_publish_kikusui` (every 500 ms, and at Start
  and Stop) calls `_tell_reader_supply_output`, which sends the state only
  while `_cathode_output_state()` knows it: status `ok` or `dummy` with
  `output_on` 0 or 1. A lost, stale, unconfigured link or a press's own
  row sends nothing, so the reader keeps the last word, and a rig with no
  link never holds. A LAN that goes quiet changes no output, as the
  recorder's own rule has it.
  - On 12-17 the supply read `output_on=0` at 18:40:15.8, fresh, 17 s
    before its telemetry was lost, so this would have held the drive at
    about 1520 mV.
- Gains settable from the page: not built. The question is in
  `directions.md`, with a second one: whether the loop should hold or turn
  itself off when the supply's output goes off.
- Docs: signal flow, the threading page's flowchart and recorder note, and
  the cathode page. Version 4.36.0. CHANGELOG.

## What the model cannot prove

- **The calm state was not fitted.** The recorded drive barely moved
  there. It is only bounded: the old gains held it.
- **A discharge that flips by itself.** The model is a steep curve that is
  continuous. A discharge that is bistable around 1.5 A, flipping between
  two states with hysteresis, fits the swinging minutes about as well,
  given the lag. No gains would hold it: a slower loop would only make the
  swing slower, at a smaller drive. The students' test decides it: when
  Ip swings, set Cathode to Manual at mid-swing for 30 s. If it settles,
  the loop was the cause and this answers it. If it swings at a fixed
  drive, the gains are not the whole answer, and the next step is the
  preanode supply's current limit or the setpoint relative to it (the
  vault note's item 2).
- **The floor, 0.72 A, and the limit, 2.4 A, are taken as fixed.** What
  sets the floor is not known.
- **Lighting from cold, and hydrogen, are not modelled.** The new pace
  after lighting comes from the arithmetic, not from a fit.
- **An arc is modelled as a dip in Ip** that leaves the discharge where it
  was. A real arc may also move the discharge to another state, which the
  change-of-state runs stand in for.
- **The lag and dead time are lumped.** The Kikusui's response, the DAC
  path and the filament were not measured apart.

## Verified

- `tests/test_cathode_loop.py`, 42 tests:
  - the seven that pinned the old gains' numbers now read `PID_GAINS` and
    `DRIVE_SLEW_MV_PER_S`;
  - new: the slew's pace, the integral not piling up behind it, an arc
    leaving the drive where it was, a stalled read, a slow sample time,
    the reader's loop carrying the slew;
  - new: the supply-off hold (18:40:15 replayed for 330 s, engaging with
    the output off, output on again with the reheat, a repeated off, an
    on that changes nothing, no false "lit" after it, and argon relit
    during the reheat taken from its held drive).
- `tests/test_cathode_loop_1217.py`, 14 new tests: the fitted discharge
  replayed through the real `CathodeLoop`.
  - The old gains swing it floor to limit with a 4.4 to 6.0 s period.
  - The reader's gains hold all four states, and one twice as steep as
    18:00.
  - They follow the drift, recover from ±20 and +50 mV shifts, and the
    arc moves the drive under 10 mV (the old gains move it over 50).
- `tests/test_qt_acquisition.py`: one new test, that only a fresh reading
  reaches the reader.
- A scratch run of the real program on dummy hardware, with the home in
  the scratchpad and a dummy Kikusui whose output starts off. The PID was
  engaged at 1000 mV and held there for 6 s, with the red line. The output
  was then pressed on: the Log said it was holding for the filament, and
  the walk began 5 s later.
- **Two reviewers**, given the code rather than my conclusion, as
  `lessons.md` asks before a change that drives an output.
  - The loop arithmetic: the slew and its anti-windup held in every case
    they tried, among them arcs, the 0/5000 limits, stalled reads of up to
    an hour, the walk lighting, setpoint changes, noise up to 0.3 A and
    sampling at 0.1 to 2 s.
  - The supply-off path: no regression, threads and shutdown order intact,
    all Log text ASCII.
  - Fixed from what they found:
    - the walk begun at once when the output came back (the reheat hold
      above);
    - a false "discharge lit" line on the way out of the hold (the clock
      now keeps time);
    - the red line telling people to turn the output on, which does not
      end the hold while the LAN is lost (now worded for that).
  - Left, in `directions.md` or here:
    - The latch is only as good as the last fresh reading. A supply that
      drops off its mains or LAN before an "off" poll lands is walked, as
      in 4.35.0. That is the PID's telemetry-loss policy, left by
      `AGENTS.md` as separate work, and put to queezz.
    - At 5 or 10 s sampling the loop steps every 5 or 10 s, and against
      the steep state it still swings. It is much less than before, but
      no PI stepped that seldom holds a 2 s discharge. Plasma runs use 0.1
      or 0.01 s.
    - The walk (`ramp`) still makes up a whole stalled read in one step,
      up to its ceiling. This predates the change.
    - A dummy Kikusui starts with its output off, so off-rig the PID holds
      until "output on" is pressed. That is faithful to the rig.
- The gates, after the reviewers' fixes:
  - 940 Python tests in one process;
  - all 48 of `tests/test_qt_acquisition.py`, one per process (run
    together they crash on this machine, as recorded on 2026-12-14);
  - `mkdocs build --strict`.

## Left

- **Deploy**: queezz's. Then read the first run on 4.36.0 for swings, the
  pace to the setpoint and the new Log lines.
- **The students' Manual test at mid-swing**, above. It is in
  `directions.md` with the deploy.
- **Two questions** for queezz in `directions.md`: settable gains, and
  hold or stop when the supply's output goes off.
- **The vault note** has a line under "For the next run" saying what
  changed and that it is not deployed.

agent: claude
