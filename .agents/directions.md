# Directions

Open work only. A session records what it did in `.agents/log/`; this file
holds what is still undecided or unbuilt.

## Decisions waiting on queezz

- Should the plasma-current PID's gains be settable from the Control page
  (or from `settings.yml`), or stay a constant in the code? — the owner's
  call, asked 2026-12-17. 4.36.0 lowered `PID_GAINS` in
  `controlunit/devices/adc.py` from (30, 40) to (10, 5) and added a 5 mV/s
  slew (`DRIVE_SLEW_MV_PER_S`), both constants; nothing calls
  `update_pid_coefficients`, and the page was deliberately not given them.
  Stakes: settable gains let a run be retuned without a deploy, and let
  anyone at the Control tab (students, under the name and the lab's word)
  set the loop ringing or wind it hard; a constant needs a commit and a
  pull for every change. Recommendation: keep them constants until a run
  on 4.36.0 has been read; if they move, `settings.yml` beside the walk's
  five numbers first (a reviewed change, read at Start), the page only
  with bounds and a Log line per change. Safe default: constants, as now.

- Should the idle step-down's half hour and its 10 s be settable (from the
  page or `settings.yml`), or stay constants? — the owner's call, asked
  2026-12-18 with the guard (4.37.0, `IDLE_AFTER_S` and `IDLE_SAMPLING_S`
  in `controlunit/idle_sampling.py`; the half hour was the pihti-log
  session's suggestion, not his). Stakes: a leak check or a pump-down
  watched at 0.1 s with every output off is idle by the guard's
  definition, and is stepped down after the half hour; the person can set
  the rate again, and gets another half hour. Settable would let a run
  lengthen it; a constant needs a commit. Recommendation: constants until
  a few weeks of the rig's Log show how often the step-down lands on
  someone; then `settings.yml`. Safe default: constants, as now.

- When the cathode supply's own output goes off with the PID on, should the
  loop hold its drive (4.36.0) or turn itself off and drop the drive to
  zero? — the owner's call, asked 2026-12-17. 4.36.0 holds, and says so in
  red. Holding keeps the drive the discharge last had, so the loop goes on
  from there when the output comes back; but the output coming back then
  puts that drive's current (about 13 A at 1520 mV) into a cold filament
  at once, as turning the output on at a manual drive always has. Turning
  the loop off would make the supply's own press the end of the PID, and
  is a main-thread change (the screen and the web must show it off).
  Safe default: hold, as built.
  The same question has a second half, the PID's telemetry-loss policy,
  which `AGENTS.md` (2026-09-14) left as separate work. 4.36.0 acts only on
  a fresh reading, and the last word stands through a LAN loss.
  - If the supply goes off at its mains, or its LAN drops, before a fresh
    "off" poll lands, the loop is not held and walks to its ceiling, as in
    4.35.0. On 12-17 the "off" came 17 s before the loss, so that evening
    would have been caught.
  - If the LAN is lost while held, the hold lasts until the link reads the
    output on again, even if someone turns it on at the panel.
  The review of 4.36.0 suggested blocking only the walk (not the
  regulation of a lit discharge) while a configured link is not fresh.
  Safe default: as built.

- Should the Live tab's Plasma preset keep an ion gauge beside the two
  Baratrons, or is the current plus the Baratrons the right set? — the
  owner's call. 4.6.0 shipped two presets over the per-curve switches and
  this session chose their curve lists, because the design did not name
  them: **Vacuum** shows Pu, Pd, Bu and Bd and hides the current chart, and
  **Plasma** shows Ip, Bu and Bd and hides both ion gauges — on the reading
  that during a discharge the chamber sits at a pressure the Baratrons read
  while the ion gauges are off scale or switched off.
  Stakes: only which curves are on screen after one press; a wrong list
  costs an extra press and never a measurement.
  Recommendation: run a discharge once with Plasma pressed and say whether
  you missed the downstream gauge Pd.
  Safe default: the lists stand as they are. Either way it is one line in
  `PRESETS` in `controlunit/web/server.py`.

- Should the PID's unlit ceiling rise from 1900 mV to about 2150 mV, or
  follow the last drive that lit the source by hand? — the owner's call.
  The ceiling is the most the loop may give an unlit filament (settings
  key `Unlit Ceiling mV`, 1900). It came from your argon runs, where
  1800–1830 mV lights the source. Kawabata's hydrogen on 2026-10-05 and
  10-06 lit by hand at 2030–2100 mV (17.2–17.5 A on the Kikusui) and not
  below; under the PID the loop sat at 1900 mV (16.5–16.9 A) beneath a
  plasma that needed more, and flipped between lit and "no discharge at
  the ceiling" six times in four minutes on 10-06 at 18:00.
  Stakes: too low and hydrogen cannot be lit or held by the PID at all;
  too high and a filament with no gas or no anode voltage is driven
  harder than anyone would by hand, blind.
  Recommendation: 2150 mV, which is 17.7 A, inside the 17–20 A the good
  hydrogen runs of 2024–2026 used; and when the PID is engaged from a
  held manual drive that has a discharge under it, let that drive stand
  as the ceiling for the engagement, so the loop never pulls a lit
  hydrogen plasma down to an argon number.
  Safe default: 1900 mV stands; hydrogen is lit by hand and the PID is
  engaged only after it is lit, as Kawabata did at 18:00.
  New evidence, 2026-11-13 (audit of the student runs, vault note
  "Student runs audit 2026-10-22 to 11-13"): hydrogen held at 1.50 A
  needed 2168–2270 mV (18.3–20.0 A), so 2150 mV would also be too low.
  Three times the discharge went out at 2170–2230 mV, the loop integrated
  for its 2 s grace and then cut the drive to 1900 mV at once, and the Log
  advised checking gas and the anode supplies, which were fine. The
  second half of the recommendation (a lit engagement keeps its drive as
  the ceiling) is built in 4.30.0 on queezz's word ("PID keeps its
  drive", 2026-11-13). What stays open is only the number for an
  engagement that has not yet lit: 1900 mV, or higher for hydrogen.

- Should the HV supply (the PWR401H on the target, 4.38.0) get output
  presses like the cathode's, and should Stop all outputs reach it? — the
  owner's call, asked 2026-12-18. 4.38.0 reads it and cannot write to it:
  its allowlist is the eight queries, and Stop all outputs leaves it as it
  is. Stakes: an Off press would let a browser or the rig's screen open a
  650 V output on the target from where the run is watched; folded into
  Stop all outputs it would also drop the bias in every emergency stop,
  which may not be what a target experiment wants. Recommendation: read
  only until a few runs have been read; then, if asked, Off alone as an
  ungated safety press, kept out of Stop all outputs unless he says so.
  Safe default: read only, as built.

- Should a session asked to stop the program still refuse while only the
  HV supply's output is on? — the owner's call, asked 2026-12-18. AGENTS.md
  has a session refuse a stop "while an output is live", because a killed
  process leaves the DACs holding; since 4.38.0 the HV supply's output
  read on is a live output, but this program cannot zero it and a stop
  leaves it as it was. Stakes: refusing keeps a session from stopping the
  program during a target experiment; allowing would let it stop the
  recording of one. Recommendation: keep refusing; it errs toward not
  interrupting a run. Safe default: refuse, as the rule now reads.

## Work only queezz can do

- Deploy 4.36.0, the slower PID, and read the first run on it — owner
  work pending (`.agents/log/2026-12-17-softer-pid.md`). Committed
  locally, not pushed or pulled; 4.37.0 (the idle step-down of fast
  sampling, `.agents/log/2026-12-18-idle-sampling.md`) sits on top and
  goes with it, and 4.38.0 and 4.38.1 (the HV supply, read only, inert without
  `kikusui_hv.yml`; `.agents/log/2026-12-18-hv-kikusui.md`) on that, and
  4.39.0 (the spoofed-ADC warning, `.agents/log/2026-12-18-adc-spoof.md`)
  on top; master is pushed up to 4.38.1. After the deploy, the rig's Log should show one
  "ADC sampling 0.01 s -> 10 s" line half an hour after a run's outputs
  are off, and a "back to" line when the next run's supply comes on. With it, the students' test from the
  vault note "Ip oscillations under the PID 2026-12-17": when Ip swings,
  set Cathode to Manual at the middle of the swing for 30 s. If Ip
  settles, the loop was the cause and 4.36.0 answers it; if it swings at a
  fixed drive, the discharge oscillates by itself and no gains are the
  whole answer. Done when: a run on 4.36.0 with the PID on has been read
  for swings, the pace to the setpoint and the Log's lines, and the Manual
  test has been done once.

- Wire the LabKeeper current box on PIHTI, then tell the rig which wire it
  is on and how many turns — owner work pending. 4.35.0 reads the box as
  soon as it answers on the lab network: no file is needed for that (see
  `docs/hardware/current-box.md`). The wire is your choice at the rig: on
  the anode lead the box records the anode current no file has today; on
  the pre-anode lead it is the known current `Ip` has never been calibrated
  against (Kawabata project's letter `20261209-632ab0c5-3d73e4`). Then, on
  the Pi, `~/.controlunit/currentbox.yml` gets two lines, for example
  `wire: anode` and `turns: 2` (with one turn, `turns: 1` doubles the box's
  amperes), and a session writes the same two facts into
  `docs/hardware/channel-map.md`, "Read over the LAN". If the box's WiFi
  does not share the Pi's network, a `host:` line with its numeric address
  replaces the broadcast. The rig runs 4.35.0 since 2026-12-14 18:47 and
  is already looking for the box.
  Done when: a run's Log on the rig says "Current box ... found" with the
  wire named, and `current_<stamp>.csv` stands beside that run's
  `cu_<stamp>.csv`.

- Put a series resistor in each input of the board's upper half (16-31),
  not only the ion gauge lines, so no one line can drag the rest — owner
  work pending. A second cause since: on 2026-12-15, 17:04:36 to 17:21:14,
  a loose Bd plug clamped the whole upper half at -0.3 V for seventeen
  minutes (vault note "ADC upper half clamped by the Bd line 2026-12-15").
  queezz, 2026-12-18: "Known issue for that baratron, and when cold or
  otherwise offset, it can give voltages bad for ADC. Needs a hardware
  safeguard." 4.39.0 only says so in the Log; this stops it. Look too at
  the Bd cable and connector: Bd swings by 0.14 V every 100 s on every
  day of `cu_20261214_184707.csv`, seated or not, which says its common
  or signal return carries something. The October reading follows.
  Read from `cu_20261007_170858.csv` (queezz,
  2026-10-07 17:28: "Turning off the IG made a huge jump in Bu signal"):
  when the upstream IG controller was switched off its output, on
  channel 16, fell to −1.56 V, 1.5 V below the ADS1115's negative limit,
  and at that instant every channel on the board's upper half (Bu, Bd,
  Pd, Pu, MFC1, MFC2 — channels 20 to 30) read 0.66 V low for six
  seconds with the same shape, while channels 0, 1, 7 and 8 did not
  move; the rig logged an I²C read failure at the same second. The
  Baratron itself never moved (Bu raw 0.0007 V before and after); the
  input protection conducting shifts what those sixteen inputs share.
  A 10 kΩ resistor in series with each gauge line limits the clamp
  current to under a milliampere; a Schottky diode from input to ground
  if that is not enough. The vault note "Bu dip when the IG controller
  is switched off 2026-10-07" has the table. The same mechanism is a
  candidate for the arc-and-I²C item below: a line pulled negative by
  an arc.
  Done when: the resistors are in and switching the IG controller off
  with a run going moves no other channel in the file.

- Run the Hall sensor's known-current calibration — owner work pending.
  Which wire is answered (owner statement 2026-10-07, live: "plasma
  current IS preanode current presently"): the sensor is on the preanode
  wire, so `Ip` is the preanode supply's current. Against that supply's
  panel it reads about 0.70 in every comparison on file — 0.60 A against
  0.9 A on 2026-10-02, 1.54 against 2.2 A on 2026-10-05, and a flat 3.53 A
  wherever the supply sat at its 5 A limit on 2026-10-06 — so the
  settings' provisional 5 A per volt is about 7 A per volt in truth, and
  the readout, the PID's setpoint and the charts all read 30 % low until
  the calibration says the exact number. The calibration is step 7 of
  the Hall rework: 0, ±0.5, ±1 and ±2 A, 30 s
  each at 10 Hz, discharge off. The rest of that rework you reported done
  on 2026-09-29 (fleet letter `20260929-2e17d3fd-15bcb4`), and the files
  agree: `Vhall` is recorded on channel 1 since 2026-09-30 and the quiet
  ten minutes exist (2026-10-02 17:02–17:11, sd 9.7 mA against 23 mA
  before).
  Done when: the sensor's part number is written in
  docs/hardware/channel-map.md beside the preanode wire, and a
  calibration file exists with the currents noted by time.
- Put a meter or a scope on the cathode DAC's output at the green plug
  and watch for a step every 7.5 s — owner work pending. The 2026-10-02
  files show the filament current itself stepping by 37 mA (0.24 %) for
  2.5 s out of every 7.5 s under a constant command, and the plasma
  current following by 25 mA. Two causes fit: the DAC's output moving
  with its own 5 V supply (an MCP4725 is a fraction of its supply; 12 mV
  would do it, on the same 7.5 s cycle the Hall sensor showed on the
  Pi's 5 V), or the ground between the box and the Kikusui's control
  input shifting by about 4 mV. The first scales with the drive, the
  second does not, and 2026-10-02 holds only one level. The cheapest
  test needs no scope and no plasma: output on, no gas, two minutes at
  600 mV and two at 1800 mV at 0.1 s, and a session reads the step's
  size at both. (The September files hint at the first cause, but they
  do not count: your ruling of 2026-10-02, AGENTS.md.) A wire from the
  DAC output back to a spare ADC channel would record it in every run; a
  DAC with its own reference would end it.
  Done when: a filament-only file with two drive levels exists, or the
  step is seen at the plug and on the DAC's supply, and the note says
  which cause it is.

- Try the PID's cold start and takeover on a real discharge — owner work
  pending. The rig runs 4.25.0 since 2026-10-03 00:37 (pushed, pulled and
  restarted on your word; the 10 s vacuum log goes on in
  `cu_20261003_003741.csv`). Nothing that drives an output has run on the
  rig in the new code: the takeover from a held drive, the walk from
  1000 mV at 25 mV/s, the 1900 mV ceiling with no discharge, and the
  Kikusui's on/off readback are tested off-rig only. The five numbers are
  in `settings.yml` under `Plasma Current PID`.
  Done when: a run's Log shows "PID engaged at … (the drive already
  held)" and a cold start's "walking the drive up" and "discharge lit",
  and you have said whether the ceiling and the pace suit the source.
  Half done, 2026-11-13: the takeover ran seven times and is smooth
  (16:19:28, 0.16 → 1.5 A in about 12 s). The cold start was never used.
- Add the Mac-reachable address to the Pi's neighbours file — owner work
  pending. On your Mac the Pi's bare name `pihti` does not resolve, while
  `pihti.local` and the numeric address do, so the diagram's Open link on
  the Lab tab did nothing even though its card said `ok`: the chip is what
  the rig reached, the link is what your browser tries. 4.4.0 lets the two
  be different. On the Pi, in `~/.controlunit/neighbours.yml`, add one line
  under `pihti-diagram` beside its `url`:

      open_url: http://pihti.local:5000

  and the same for `pihti-log` if the office PC's name behaves the same way
  from the Mac. Nothing else changes; the rig keeps probing the name it
  already uses.
  Done when: the diagram's Open link on the rig's Lab tab opens the diagram
  from your Mac, and the address printed under that link is the one that
  worked.
- Push the lab's roster to the rig once, from the office PC — owner work
  pending. `scripts\push_roster.ps1` copies the vault's
  `People\operators.json` to the Pi's `~/.controlunit/`. Only once now: from
  4.5.0 the rig refreshes its own copy from PIHTI Log whenever that service
  answers, so this is the first copy on a Pi that has none, and the fallback
  for a day the office PC is unreachable.
  Done when: the Control tab's Acting-as field is a list of names rather
  than a text box, and its heading says "· PIHTI Log" with a time.

- Put the PWR401H on the LAN, then give the Pi its address — owner work
  pending (with the students' how-to in the vault, `HowTos/Kikusui HV
  supply on the LAN.md`). Once it has a DHCP lease, and 4.38.0 is on the
  rig: write `~/.controlunit/kikusui_hv.yml` on the Pi with `host:` (and
  `serial:` once read off the label or the Log), then Stop and Start
  acquisition (`docs/hardware/kikusui-hv.md`). Done when: a run's Log has
  "HV Kikusui telemetry connected (ok): KIKUSUI,PWR401H,..." and an
  `hv_<stamp>.csv` beside it; then read the steps between distinct
  `current_a` values at 1-3 mA, and write the resolution into
  `docs/hardware/kikusui-hv.md`.

- Bu reads about -3.1 mTorr at base, an unadjusted zero (Mizuno session's
  analysis of 2026-12-17; queezz: "Bu at base pressure is ZERO, not
  adjusted") — owner work pending, at the gauge. The page already marks a
  negative Bu "below zero" and offers Zero Bu, which moves only the
  display; recorded `Bu` stays raw, so an analysis of a fill adds the
  offset back. Done when: the gauge's own zero is set at base pressure,
  or queezz says a recorded offset should be written beside the runs.

## Ready to build

- Stop the three LAN recorders together, not one after another.
  `terminate_existing_threads` joins the Kikusui, the current box and the
  HV supply in turn, each for up to `timeout_s + 0.5`: about 4.5 s on the
  main thread when all three are mid-timeout (review of 2026-12-18). Set
  all three stopping first, then join. Done when: a test with three
  recorders each blocked in a read stops in about one timeout.

- From the audit of the student runs, 2026-10-22 to 11-13 (2026-11-13;
  vault note "Student runs audit 2026-10-22 to 11-13" has the times and
  numbers). Software items still open. 4.30.0 shipped the PID's drive,
  Hold/Off, the remembered gauges and sampling, the false "Reader lost",
  the gauges following the Diagram with a signal check, the Ip warning
  with the filament off, the Kikusui's settings, the Pi's health, the exit
  reason and the logged refusals.
  - **Should the PID have a ceiling while a discharge is lit, and at what
    drive (for example 2400–2500 mV, above hydrogen's 2170–2270 mV)?** —
    the owner's call. While a discharge reads above 0.1 A but stays below
    the setpoint, the loop winds the drive toward the DAC's 5000 mV
    (a 0.3 A discharge against 1.5 A took 2000 mV to 4887 mV in 60 s in
    the review's test). That was so before 4.30.0; 4.30.0 only stopped a
    lost discharge from being held at such a drive. 4.36.0 slows the wind
    to at most 5 mV/s (the same test now ends near 2300 mV after 60 s), but
    it still has no end short of the DAC's top.
    Stakes: none, and a weak discharge can drive the filament far past
    what anyone would by hand (11-13's hand pulses reached 24.5 A at
    2800 mV); too low, and hydrogen cannot be held.
    Recommendation: 2500 mV, a settings key beside `Unlit Ceiling mV`.
    Safe default: no lit ceiling, as now.
  - **The PID at 5 or 10 s sampling.** The loop steps once a row, so at
    10 s sampling it steps every 10 s against a discharge that answers in
    about 2 s. Against the steep state of 2026-12-17 even 4.36.0's gains
    swing it then (a review's simulation: 0.8 to 2.35 A), though far less
    than the old ones. Plasma runs use 0.1 or 0.01 s. Options are to
    refuse or warn when the PID is engaged at a sampling of 5 s or more,
    or to step the loop on its own clock. Found 2026-12-17; not built.
    Checked at 0.1 s and 1 s on 2026-12-18
    (`.agents/log/2026-12-18-idle-sampling.md`): 0.1 s keeps nearly all
    the margin; 1 s holds every fitted state but with a gain margin of
    1.6 to 2.2 instead of 2.6 to 3.1, so a discharge twice as steep as
    12-17's would ring there and not at 0.01 s. The cleaner option, for
    queezz to decide: the loop steps on its own fixed clock (say every
    0.1 s, on the latest conversion), apart from the rate rows are
    logged at, so the logging rate never sets the control rate; at 1 s
    and 10 s that needs a conversion more often than the averaged row.
    Not built: nothing failed at 0.1 or 1 s to call for it.
  - **A row a hair early skips a step.** `CathodeLoop` steps only when
    the time since its last step reaches its sample time, which at 0.1 s
    and 1 s sampling is a whole number of row intervals; read jitter
    leaves more than half of those a few milliseconds short, so the loop
    steps every 0.3 or 0.4 s, and every 1 or 2 s (in the replay, 60 % of
    the steps are the longer ones). The replay shows no harm from it: the
    margins come out the same with even steps (2026-12-18). A tolerance of half a row would make
    the steps even. Found 2026-12-18; not built.
  - **A new rate waits for the period in force to end.** The reader takes
    a new sampling time when its current period ends, so after the idle
    step-down gives a fast rate back (4.37.0) the first fast row can come
    up to ten seconds later. A person setting 0.01 s from 10 s by hand
    has always waited the same. Ending an averaged period early when the
    rate changes would remove the wait. Found 2026-12-18; not built.
  - **The walk makes up a stalled read in one step.** `CathodeLoop.ramp`
    uses the whole time since its last step, so a 20 s stalled read while
    unlit moves the drive up to 500 mV at once, though never past its
    ceiling. Regulating steps are capped at a second's slew since 4.36.0;
    the walk could be capped the same way. Found 2026-12-17; not built.
  - **Same-second restarts overwrite.** File names carry the second, and
    `create_file` opens the ADC file with "w": a Stop and Start inside one
    second would overwrite the run just closed, and the Kikusui recorder
    refuses its file and stops (seen as a rare test flake). Add a suffix
    when the name exists. 4.35.0 made the flake frequent: an extra step at
    every Start let the refusal land before
    `test_a_slow_kikusui_stop_does_not_block_the_next_run` looked, so that
    test now lets the second turn before its last Start. The current box's
    file is opened the same way and refuses the same way.
  - **The cathode's recorded drive can lag a press.** After Off or Hold the
    DAC is protected (4.30.0), but the reader may still overwrite its own
    `control_voltage` just after the main thread sets it, so one row's
    `PresetV_cathode` and the next engagement's start drive can carry the
    loop's last value. A lock, or the main thread owning that value.
  - **Read which status bit is CC and which CV.** The Kikusui's
    `oper_cond` is recorded raw since 4.30.0 (the manual could not be
    read). The first run where the supply holds its voltage setting (as at
    7.797 V on 2026-10-02) shows the bit; then decode it in the sidecar and
    the Log, and the loop can hold its integral while the supply is in CV.
  - **Baratrons cannot be declared off.** Bd has been unplugged since
    10-26 and records about −3e-6 Torr; the Diagram follower covers the
    ion gauges only.
  - **Ip pinned near 2.38 A is not "lit".** On 11-13 Ip read a flat 2.38 A
    for 30 s with the cathode drive at 0 mV (15:25:27–15:25:54), and the
    loop called the plateau a lit discharge (15:25:05) and once engaged on
    it (16:38:30). Treat a flat reading at that plateau as "at a limit",
    neither lit nor regulable. The cause is hardware or measurement and is
    with queezz.
  - **Readings at the ADC rail are marked.** Bu and Bd clip at ±1.254 V
    (`Gain: 1`): 8.1 h and 3.9 h in the period, recorded as readings.
    Whether to change the gain is queezz's.
  - **Names in the Log can be stale.** The name cookie lasts 30 days on a
    shared PC: on 11-11 one browser took control as one person and stopped
    as another 10 s later. Ask for the name again at Take over, or shorten
    the cookie.

- Find the Kikusui by its name at each connection (2026-11-16). The supply
  now takes its address by DHCP (`10.249.254.28`, name
  `PWR401L-00874.local`), and a moved lease today means an edit to the
  Pi's `~/.controlunit/kikusui.yml` and a Stop and Start. The link takes
  only a numeric address so that a lookup can never stall a stop. Resolve
  the name once, on the recorder's own thread, at each connect, with a
  short deadline, and fall back to the last address that answered; the
  output-off press keeps using that last address and never waits on a
  lookup. Done when a moved lease is picked up at the next reconnect with
  no edit on the Pi. See `2026-11-16-kikusui-address.md` and the "Its
  address" section of `docs/hardware/kikusui-lan.md`.

- The Kikusui output-off press gives up after one second on a flapping
  LAN (2026-10-05 16:02, twice: "Kikusui output OFF FAILED: Telemetry
  query deadline exceeded", in a two-hour stretch with 57 "telemetry
  LOST" messages). The press shares `timeout_s` (1.0) with a telemetry
  sample, and the budget covers connect, `*IDN?`, `OUTP 0` and the
  readback. Off is the safety press (owner decision 2026-09-15), so it
  should keep trying — fresh connections for several seconds, say five,
  logging each attempt, and only then report the failure — and the log
  should say whether `OUTP 0` was sent before the deadline, which today
  it cannot. The DAC drive is already cut regardless. The same two days
  also show the LAN itself: on 10-05 the recorder had an answer for 84 %
  of its polls; on 10-06, 7 losses in three hours. Worth a line in the
  diagnostics when it is built. Files: `data/rig/2026-10-05/`. Seen
  again 2026-10-07 by queezz himself ("Kikusui output button in WebUI
  not working"): the supply's LAN was lost from 17:08:59, his two
  presses at 17:31 timed out, and the link came back only when he
  power-cycled the supply at 18:02 ("LAN LED turned from red to green").
  So two things: the press must say in words that the LAN is dead and
  what to do at the rack (built in 4.29.0), and the Kikusui's own LAN
  interface drops and stays down until a power cycle — a note for the
  hardware page, and a reason the retry should not run forever.

- From the 2026-10-02 argon run (queezz's journal of that day, and
  docs/diagnostics/2026-10-02-ar-plasma-pid-run.md for every number).
  Shipped the same evening, 4.22.2 to 4.25.0: the hang, the Hall zero
  ratio, the PID's takeover and cold start, the manual drive in
  `PresetV_cathode`, the output readback, the takeover field, the PID's
  command on the card, the blinking Cathode cards, the hour of plot, and
  the Settings group dissolved (Sampling and QMS sync on the status line,
  Ion gauges a rail card of its own), and the PID's walk and ceiling with
  no discharge (owner decision 2026-10-02: the loop may light a cold
  plasma, "we should try and improve it"). The rest of the 4.19 design further
  down — the Window choice on the charts' toolbar, the slim Monitor strip,
  the labels with subscripts — is still unbuilt, and PIHTI Log's approved
  panel (letter `20260915-7d7f0cb5-fa5d91`: cathode Ic, Vc and Ip
  together; upstream Pu, Pu2, Bu; downstream Pd, Bd, quieter; picture
  `docs/controlunit-panel-example.svg` in its repository) is the
  reference for the readouts' grouping when that is taken up. What is
  still open from that day:
  - **The 7.80 V is the Kikusui's own voltage setting, and the loop cannot
    see it.** Queezz, 2026-10-02: "is it real? ... it looks arbitrary, I'd
    say it must be 10". It is a setting, not a limit of the supply (a
    PWR401L is 40 V, 40 A, 400 W): on 2026-10-02 the measured voltage sat
    at 7.797 V three times for up to 25 s while the current floated, which
    is the supply regulating voltage instead of current; on 2026-09-30 at
    17:27 a read-only query answered `VOLT?` 5 V, so it has been changed
    at the panel since. Nothing in the files says who set 7.8 or why. It
    is also the only thing that ever capped the filament: with the DAC
    asking for more current than 7.80 V can push, the supply holds the
    voltage. From 4.25.0 the loop has its own ceiling while unlit; with a
    discharge it still has none below the DAC's 5000 mV. Two things would
    close this: the recorder reading the supply's settings and its
    CC/CV state beside the measurements (read-only queries, but the link's
    rule names exactly four, so that is his to allow), and the loop
    holding its integral while the supply reports CV. Raising the setting
    to 10 V is his at the panel; at 10 V a hot filament would take about
    20 A, 200 W against today's 115 W.
    Out of date, 2026-11-13: the setting has been raised since (when and
    by whom is in no file). On 11-13 hand pulses at 2800 mV drove the
    filament to 24.5 A, 12.9 V, about 320 W, above 20 A for 249 s, so
    nothing below the DAC's 5000 mV caps it now. Read by the link on
    2026-11-16 (17:37, its first reading of the settings): **17 V, 18 A**.
  - The recorder writes the file from the main thread still. 4.22.3 makes
    a delivery cheap and writes before it draws, so a slow window no
    longer delays the record; writing from the reader's own thread would
    make that true by construction, and touches the thread ownership
    docs/architecture/qt-threading.md lays down. Not needed today.
- Kikusui follow-up after the first read-only recorder (owner decision
  2026-09-14): collect ordinary manual discharges and bakes before fixing PID
  or setting filament-condition alarm thresholds. 4.15.0 records a separate
  timestamped Kikusui CSV, including manual command, with explicit LAN-loss
  rows and recovery. Setup is in docs/hardware/kikusui-lan.md. Deployed
  2026-09-15: the Pi's checkout is at 4.18.0 (4.17.1 fixed a stale
  recorder reference that blocked every later Start after one slow stop);
  its `kikusui.yml` names the supply. First manual discharge recorded
  2026-09-15 (`cu_20260915_184419.csv` and its sidecar): the owner's
  assessment, "full manual gas and cathode ... Very good plasma, 15 min.
  Constant current" — 18:54 to 19:10, 0.77–0.79 A on the Hall sensor,
  the supply flat at about 16.5 A and 7.7 V, drive and gas untouched.
  That was called the baseline the PID rebuild starts from; it is not
  one any more (owner ruling 2026-10-02: the September runs had the
  preanode grounding and are not measurements — AGENTS.md). The baseline
  is the 2026-10-02 run. The cable/address are
  established in the lab record and read-only SCPI was verified with
  output off.
  4.17.0 publishes fresh Kikusui V/I in Qt, full WebUI cards and a separate
  `/api/state` `kikusui` object. Later: retire
  the unwired analog placeholders with a versioned data contract, and make
  PID engage on an already ignited discharge with a smooth handover from
  manual filament current (shipped 4.23.0, with the elapsed-manual-time
  integral, the 1000 mV offset and the manual command in the CSV). Do not
  silently redefine the old ADC columns; define a telemetry-dependent PID's
  loss/hold/off response before implementation.
  Filament monitoring should compare measured V/I and VI at matched operating
  conditions, with a healthy baseline and no automatic thinning diagnosis.
  Evidence: docs/diagnostics/2026-09-14-run-and-kikusui.md.

- The PID rebuild, for the week queezz is away (his ask, 2026-09-15:
  "What about my PID? Can it pick up from running plasma?" — today it
  cannot: enabling it after a manual stretch neither resets its clock nor
  starts from the held drive, its integral arrives saturated and the
  first command is 5500 mV, which on 2026-09-14 put the plasma out; and
  "for the PID, we need to log the success/failure, a way to improve the
  tuning ... if it's not painful, maybe we do it anyways. Cause plasma
  changes, things change"). One packet, a backend build with no UI law
  to route through beyond the two buttons it already has:
  - Bumpless pickup on a lit discharge: shipped in 4.23.0 (the
    integrator preset to the held drive, the clock started at engage, the
    integral stopped at the limits, the 1000 mV offset gone, hand-back
    leaving the drive where the loop put it). The rest of this bullet is
    settled the other way (owner decision 2026-10-02): the loop may light
    a cold plasma, and 4.25.0 gives it a walk and a ceiling for it. The
    old text, for the record: engage is refused, with its reason in the log and on the page, while
    Ip is below an ignition threshold (a number queezz sets; a safe
    default well above the -0.33 A off-plasma baseline plus its noise),
    so the loop never tries to light the plasma. Hand-back to Manual
    leaves the drive where the loop last put it.
  - The held quantity is a choice, not a rebuild: plasma current as now
    (Ip from the ADC), or the cathode current, or the cathode power U·I
    from the Kikusui reading — item (a) above is his to settle by trying
    them. In the two Kikusui modes a stale or lost telemetry holds the
    last output and says so, never drives on a stale number (the
    telemetry-loss policy the Kikusui item asked for).
  - A tuning log, always on, as cheap as the Kikusui sidecar: one file
    beside each run, `pid_<stamp>.csv`, one row per loop step — time,
    mode, held quantity, setpoint, measured, error, P, I and D terms, raw
    and clamped output in mV, and one row for every engage, hand-back and
    refusal with its reason. Gains and period in the header. Nothing in
    the ADC file changes.
  - Tests drive the loop offline with a recorded run (the 2026-09-14 file
    reproduces the 5500 mV) and prove the first command after engage
    equals the held drive.
  Evidence for the defects: docs/diagnostics/2026-09-14-run-and-kikusui.md.

- Coordinate a PIHTI Log action to attach all known ControlUnit parameters as
  an immutable instant snapshot, a table and optionally a picture; a clearly
  labelled short averaging window is an option, not a fixed owner choice.
  Request posted on the owner's explicit word, 2026-09-14, as
  `20260914-86630ead-525f3f` to `code/pihti-log`. The Kikusui snapshot now rides in
  `/api/state` under `kikusui` (4.17.0),
  with independent freshness; never present legacy Ci/Cv as PSU measurements.

- A Telegram reporter for the rig (queezz, 2026-09-15: "Can we add a
  telegram bit with a status report?"). Shape: a small separate process
  on the Pi, `scripts/controlunit_telegram.py`, registered with the Pi's
  lab helm and started beside the rig's program, that reads `/api/health`,
  `/api/state` and `/api/log` exactly as a browser does and talks to the
  Telegram Bot API over HTTPS. It never sets anything on the rig and
  never touches a worker, so it cannot disturb a run. It pushes events —
  run started/stopped with the file name, reader lost/back, Kikusui
  lost/back, outputs live/off, rig unreachable/back — and answers
  `/status` with the health line plus one compact readout line (the
  folded readouts row's numbers: Ip, the pressures, Uc, Ic) and `/log`
  with the last lines; an optional nightly line at a set time. Bot token
  and chat id in `~/.controlunit/telegram.yml` on the Pi, never git; only
  the chat id it is given ever hears it. Tests against a fake Bot API.
- Cameras on the rig (queezz, 2026-09-15: "I'll add a usb cam or two for
  looking at the rack and at the plasma window. So we can add those to
  Webui and telegram. Picture of the rig with data..."). When the
  cameras are on the Pi (his hardware; no task here until they are):
  - The rig's program grabs a still from each named camera on request,
    never a stream through the acquisition process: `GET
    /api/camera/<name>.jpg`, a fresh JPEG at most every few seconds,
    cached between, cameras named in a machine-local
    `~/.controlunit/cameras.yml` (device path, name, e.g. `rack`,
    `window`); absent file, no cameras, nothing else changes. The grab
    runs off the main thread and a camera that fails answers 503 with a
    word, never a stale picture as a fresh one.
  - The Live tab gets a Cameras card (folds like every card) showing the
    stills with their time, refreshed on the state poll's cadence; in
    Monitor they may sit beside the charts.
  - The Telegram reporter answers `/photo` (and `/photo window`) with the
    still and the compact readout line stamped on it — the rig's picture
    with its numbers — and attaches one to the run-started and
    plasma-lost events.
- Create the Telegram bot and name the chat — owner work pending. With
  BotFather make the bot and take its token; open a chat with it (or add
  it to the lab group) and give the chat id; put both in
  `~/.controlunit/telegram.yml` on the Pi as `token:` and `chat_id:`.
  Done when: that file exists on the Pi and the reporter's first
  `/status` answer arrives in the chat.

- A command line for the rig, over the web API it already has (queezz,
  2026-09-09: "Do you have cli to drive the ControlUnit? I think not. I
  think that'd be useful for tests and diagnosis"). Nothing exists today:
  the only ways in are the rig's screen and a browser. Every setter is
  already a `POST /api/...` gated by the Remote switch, the operator lock
  and the lab's word, and `/api/state`, `/api/series` and `/api/log`
  carry everything a browser reads — so a CLI is a thin client of those,
  never a second path into the workers. Shape: `controlunit-cli state`,
  `watch` (state and new log lines as they arrive, for a session
  watching him drive), `log --since`, and the setters (`gas 1 1500`,
  `plasma 0.5`, `cathode 1900`, `off`, `zero Ip`, `start`, `stop`),
  each printing the rig's own applied/refused answer; the name and the
  lab's word from a machine-local file, never git. Off-rig it drives the
  dummy instance, which is what the tests want. Not urgent beside the
  mobile view: "Good mobile view is best. But still, some cli is good."
  The use he named on 2026-09-15: from a remote session on his phone,
  through the office PC (which is on the lab LAN and reaches the rig; no
  VPN needed for the rig), "check the state of the rig and the log", "set
  the sampling to slow 10s for overnights if I forget", "or just listen
  to what's up" — so `watch` is the first command to build, then `state`,
  `log --since` and `sampling`. A session sets anything only on his
  direct word (AGENTS.md), and only while the rig's Remote switch is on,
  so an evening he may want to reach from home is an evening to leave
  that switch on.
- Put upstream pressure Pu beside the gas controls on a phone during manual
  Ar let-in (owner request 2026-09-09). Operate still stacks readouts below
  the controls. The 4.12.2 mobile pass makes gas lines fold independently
  and removes the mode selector overlay; colocating Pu remains open.

- The owner accepted the fused Control layout on 2026-09-09. The five
  follow-up corrections ship in 4.7.1 (see the dated log): aligned navigation,
  open gauges, group colors, useful empty-plot hints and clear saved identity
  and access. These and the earlier fused-layout/Bu work in the brief below
  are implemented. Remaining requests in that brief still need review.

- The 4.18.0 review (queezz, 2026-09-15, first run on the restarted rig,
  with six screenshots; "Don't just jump on to it. Log it, analyze the UI
  and design improved version, then build it"). His words, then the
  design this session drew from them, which is what gets built next.

  What he saw:
  - "Big is somewhat smaller than small. The cards and all. It's very
    inconsistent." "in big it got a bit better, but that text overshadowing
    numbers? Big means BIG NUMBERS first. And recognizable."
  - "I restarted acquisition, and I had to press 1e-6 for pu2 for it to
    take affect, but it was already selected. So it's a UI lie." (A real
    defect: Start pushed only the first gauge's settings into the new
    worker. Fixed in 4.18.1, pull pending an idle rig.)
  - "the IGs controls bundled with 'settings' is bad. Moreover, the
    sampling time and the 'QMS sync' which is my LED + signal out I use
    for marking experiments sometimes, take too much. I guess we can make
    it tiny, recognizable, and put it somewhere near the 'measuring' and
    'live' at the top. Visible, not intrusive, easy to find and change."
  - On Window: "It's copied from qt GUI, and it's somewhat ok to use, but
    I can't help but feel a bit uneasy about this in WebUI. Feels wrong."
  - On a chart with every curve off (the stub with "Click a pill to show
    a curve"): "we now have two states for 'collapsed'. And I think it's
    useful to hide a curve in a plot, but collapsed plot should be, well,
    collapsed. So the pill of a curve selects/deselects a line to be
    plotted or not, and a card collapse is its own. We already have that."
  - "Kikusui readouts. Why separate? It's a control panel, maybe we don't
    separate that. Well, it is special, but it is the Cathode voltage
    current. That it happens to be kikusui and read differently is
    irrelevant for operation. Operation means we can see as much as I
    connect via hardware to our GUI/WebUI control panel."
  - "I like the size and style of the Kikusui, though. feels better and
    bigger and more readable then, well, my first complaint, the 'big' in
    the main numbers panel."

  The design (this session, 2026-09-15; built as 4.19.0 unless he cuts at
  it first):
  - One readout card for every measured value, drawn as a panel meter
    (his sketch, 2026-09-15): the name small in the top-left corner with
    a state tag after it, the unit small in the bottom-right corner, both
    placed on the card's border and out of the flow, and the digits alone
    across the middle — sign always shown, mantissa large, a small "×10⁻"
    and then the exponent digit at the mantissa's full height ("Like
    5.00E-3, but nicer"). "big" sizes the digits from the card's width;
    "small" is the same card scaled down to about three rem. The "below
    zero" tag is dropped (owner decision 2026-09-15: "We have a sign for
    it"); "zeroed" and the cathode cards' freshness tags stay.
  - The Kikusui voltage and current join the strip as two more cards,
    Cathode V and Cathode I, in the cathode's own colour, with the same
    freshness rule they have now (stale, unavailable or stopped shows a
    dash and the tag says why). The separate Kikusui panel goes; the
    folded row carries eight values.
  - (Built in 4.24.0, 2026-10-02.) Sampling and QMS sync leave the rail. They stand on the status line
    beside the measuring and live pills as two small controls: Sampling as
    one compact segmented pill of its four times, QMS sync as one pill
    with a sliding thumb (the house's two-state control). Gated exactly as
    before (Remote, the lab's word, the operator lock; sampling needs a
    run). The Settings fold dissolves; Gauges becomes its own rail card
    titled "Ion gauges", its blocks headed "Upstream · Pu2" and
    "Downstream · Pd" (owner decision 2026-09-15: "Pu2 is ok for a short
    name, but in the gauges card... Ion Gauges: upstream/downstream is
    better"; the short name stays beside so it matches the readout cards),
    each gauge's place named once in settings.yml and read from there by
    the web card and the rig's own dock rows.
    The anchors #sec-sync, #sec-acquisition, #sec-gauge keep landing.
  - The Window card leaves the rail too: one compact choice, "last 5 m",
    on the Pressure plots toolbar line beside By gauge / By vessel, the
    same eight spans, remembered as now. Whether the WebUI should instead
    zoom by dragging on a chart is his call, below.
  - A chart whose curves are all off keeps its canvas and axes, empty,
    with its pills; the hint sentence goes. Folding is the one way a
    chart collapses.
  - The Cathode card carries the supply's OUTPUT lamp (queezz, 2026-09-15:
    "Make it good size green circle, as on the physical PSU. So it's 'in
    sync'. Green when on, grayed a bit when off"): a large circle on the
    card's heading line, green while the Kikusui telemetry is fresh and
    says output on, grey while it says off, and dim with no colour while
    the telemetry is stale, stopped or not configured, with the word
    beside it. It is a lamp: it reads the supply and presses nothing.
  - Nothing here changes what is recorded.

- Design directions from queezz, 2026-09-15, during the first 4.18.0 run
  with the Kikusui recording live (1.078 V, 5.050 A, output on, beside a
  599 mV manual drive) — "write it down while I'm on it":

  a) The plasma PID's variable. His words: "I need PID for keeping cathode
     current constant... I think. Or maybe the power. Cause filament
     thinning out results in less current at the same voltage.. ah.. well,
     less electrons, so plasma current drops. So if we simplify PID from
     keeping plasma current constant to keeping cathode power constant,
     most likely the plasma current will follow and stay constant. We can
     test some of it out. I need to work out which one it is. Yeah, power
     ~ U^2/R, R ~ L/A... and rho depends on the temp... so maybe power
     it is." Not a build order yet: which quantity the loop holds —
     cathode current, cathode power, or plasma current as now — is his to
     work out, and the Kikusui record is what he works it out from. What
     software can do meanwhile: keep recording U and I at 2 Hz beside
     every manual discharge, and offer both I and U·I as candidate
     process variables when the PID is rebuilt (the directions item on
     PID handover above already says the loop engages on an established
     discharge and never at ignition).
  b) The cathode current joins the plasma current chart: "so it'll be
     obvious when plasma is on. Data would be there for post processing,
     but this way it's obvious what's happening. Is it the Hall sensor
     drifting or the plasma died." Build: the Kikusui current as a second
     curve on the Plasma current panel, in the cathode colour, with its
     own legend pill, on its own axis or scale where amperes of filament
     current would swamp a plasma current of tenths — its samples carry
     their own timestamps at 2 Hz from the sidecar, so the web ring
     records them as their own series beside the ADC rows and `/api/series`
     serves them by name. Nothing recorded changes; the sidecar file stays
     the record. Queued after the 4.19.0 readouts and rail work.
  c) A letter to the PIHTI Diagram about its plotter: "to update the
     plotter properly. To include new data, and to manage it properly and
     maybe arrange lines and log/lin as we already do here. And of course
     export all data. Since cathode current now lives in a separate file."
     What the letter carries: the ADC file's new columns (`Pu2`, `Pu2_c`,
     `IGmode_Pu2`, `IGscale_Pu2`), the separate `kikusui_<stamp>.csv`
     beside each `cu_<stamp>.csv` with its own `date` column and 2 Hz
     cadence (schema `controlunit-kikusui/v1`, fields in
     docs/hardware/kikusui-lan.md), the ask that its plotter draw both
     files on one time axis with per-curve switches and log/lin as this
     Live tab does, and that its export carry every column of both files.
     Posted 2026-09-15 evening as `20260915-ec9708ab-ef1123` to
     `code/2024-interactive-diagram`, on his "does the diagram know about
     the new data"; it also carries the consult-not-overwrite shape and
     the coming `<name>_off` marks. A reply is welcome, nothing blocks.
  d) Backup of the rig's data to the NAS, the share now named: "We would
     backup to \\10.249.254.52\Public\Kuzmin\<pihti-data> (or similar).
     But I need to ask for credentials, I always forget." This answers the
     first of the NAS item's questions below (the address and share); the
     others stand (push from the Pi or pull from the office PC, how often,
     marking a finished run). Credentials are never in git: a machine-local
     file on whichever side does the copying.
- Ask the NAS's keeper for credentials for `\\10.249.254.52\Public\Kuzmin`
  — owner work pending. Nothing about the backup can be built or tried
  until the copying machine can open that share.
  Done when: the share opens from the Pi (or the office PC, whichever
  will copy) with a saved credential, and the credential lives in a
  machine-local file named in the NAS item, never in git.

- The two ion gauges are shown as IGu and IGd, and the file explains
  itself (queezz, 2026-09-15: "now yes, we have two of Pu. One is Pirani,
  another is IG. So we can say IGu IGd. And.. I don't want to change the
  saved files header because of this... But we can always make a good
  header comment explaining which one is which, what units, and all that,
  the provenance"). Build, after the 4.19.0 readouts slice:
  - A display name per channel in settings.yml (`Label`), read once and
    set in type (queezz: "Pu2 is a terrible UI. Like we have no
    typography, no superscripts.."): the label is written plainly with an
    underscore before the subscript — `I_p`, `P_u` for the Pirani, `IG_u`,
    `IG_d`, `B_u`, `B_d` — and every screen renders the part after the
    underscore as a real subscript, the web page with `<sub>` markup and
    the rig's Qt labels with rich text; the plain form is what the file
    header and any typed reference use. Everywhere a person reads a
    channel name — the readout cards and the folded row, the legend pills
    and chart titles ("Upstream · P_u + IG_u + B_u", typeset), the Ion
    gauges card ("Upstream · IG_u"), the rig's dock rows and value
    browser — shows the label. Everywhere a machine reads
    one — the CSV columns (`Pu2`, `Pu2_c`, `IGmode_Pu2`, `IGscale_Pu2`,
    `Pd`, ...), `/api/state` and `/api/series` keys, `/api/gauge` bodies,
    the browser's remembered choices — keeps the channel name. Nothing
    recorded changes and no column is renamed.
  - The ADC file's comment header grows a provenance block, one line per
    signal column: channel name, label, what it is (the settings'
    Description), ADC channel and gain, conversion function and unit, and
    for an ion gauge the two columns that carry its mode and exponent —
    plus one line saying the Kikusui sidecar's file name pattern and that
    it carries the cathode supply's own measurements on its own clock.
    The `# Columns` and `# Signals` lines stay exactly as they are so
    every old reader still works; a test reads a written header back.
    The descriptions in settings.yml are corrected on the way: `Pu` is
    "Pfeiffer PKR251 full-range gauge, upstream; its Penning stage does
    not ignite, so it reads as a Pirani" (queezz, 2026-09-15), not the
    misspelt "Pfeffer Single Gauge".
  - PIHTI Log and the Diagram are told by letter, because their tables
    and plots will want the labels too.

- A device can be declared off, so the record knows a number is nonsense
  (queezz, 2026-09-15, after turning every PSU off with the rig still
  logging: "the rig still searches for it. We need a toggle. Thing off.
  Also for IGs. So we don't collect nonsense signal. Or at least know when
  it is from the log file, without looking at pihti-vacuum"; asked again
  2026-10-07: "I need a toggle in ControlUnit for IGs to be off"). The
  ion gauges' half shipped in 4.29.0: Off is a third mode beside Torr
  and Pa on the dock and the web card, the row's mode column carries 2
  with the converted value NaN, the card and the curve say off, and
  `/api/state` carries the mode. Left of the design:
  - The cathode supply's own "off" is the Kikusui lamp and its telemetry
    (stopped, stale, unavailable say themselves); the plasma power
    supplies (anode, preanode) are not read by the rig at all, so an
    "off" for them waits on their being read. The flow between the two
    web views runs from the Diagram to ControlUnit (queezz, 2026-09-15:
    "we can rather ping control from diagram to check upon values,
    pressures and on/off… And tell what the control actually sees");
    ControlUnit consults the Diagram's state as advice and never
    overwrites it. Letter to the Diagram sent 2026-10-07
    (`20261007-677c6c98-ca9550`) saying the gauge mark exists.
  - Heuristics suggest, the operator decides (queezz, 2026-09-15: "An
    off IG unit usually reads low values.. we note those, and suggest").
    An ion gauge whose raw volts sit near the floor for a minute gets a
    "looks off?" note beside its readout and a log line, never an
    automatic off mark; today's file has the example (Pu2 raw 0.0003–
    0.0009 V from 18:49:55 while the plasma ran, converting to 3e-10
    Torr). The same shape for "time to zero the Baratrons": a note when
    a Baratron reads steady and negative, or when the chamber is known
    to be far below its range, suggesting Zero, never pressing it.
  - Validity floors per channel, the first one given: Bd is meaningful
    above 1e-5 Torr and reads its offset below that — tonight's −0.8
    mTorr is a chamber near 1e-9 Torr, far under what it can read
    ("historically we know when that one works. Above 1e-5"). Below its
    floor a channel's readout says so in its tag and its curve steps out
    of the way, the way a flat curve already does; the number is still
    recorded. The other floors (Ip without plasma, Bu) are still his to
    name in the noise-floor item below.
  - Declared off, the Kikusui recorder stops polling and writes one
    `status=off` row (no LAN-lost warnings, no retries every 5 s); an ion
    gauge declared off keeps its raw volts in the file but its converted
    column is written as NaN, its readout reads "off", and its curve is
    not drawn. Every change is one event line in the log with the time.
  - The ADC file learns it: one more appended metadata column per
    instrument, `<name>_off` (0/1) — appended after the existing columns,
    never inserted — so a reader of the file alone knows which stretches
    to discard. PIHTI Log and the Diagram are told by letter with the
    other column news.
  - The toggles rest on "on" at Start; a rig started with an instrument
    already off should say so within the first minute (a warning when a
    gauge reads at its floor for a minute, later).
- Sessions may stop and start the rig's program only when queezz asks
  directly in the chat, never on their own (owner decision 2026-09-15,
  live; now in AGENTS.md). Asked, a session refuses while an output is
  live, and until the graceful stop below exists it stops the program
  only when the outputs are already at zero.
- A stop the process cannot skip, and the program as a process (design
  for the question above; no UI law involved beyond the existing Stop):
  - On SIGTERM (and SIGINT) the program runs the same path Stop does —
    outputs to zero, recorders closed, workers joined, hardware first —
    before it exits; a test sends the signal to a dummy-hardware instance
    and reads the DAC setters' last commands. `POST /api/stop-all` already
    exists for the outputs; a `POST /api/quit` behind the same gates asks
    the program to stop that way, so a session's "stop" is a request the
    program honours, never a kill.
  - `scripts/run_controlunit.sh` becomes a systemd user unit on the Pi
    under the desktop session (DISPLAY set; PyQt needs the display it
    already has, nothing more), registered with the Pi's own lab helm, so
    start/stop/restart/status are commands with a log over SSH; the
    desktop shortcut stays and calls the same unit. A dead program can
    then be restarted by a watchdog with the same graceful path.
  - Splitting acquisition from the Qt window into a headless service the
    window and the web view both attach to is the larger step; not
    needed for this and not proposed now.

- The Kikusui output-off press (owner decision 2026-09-15, live: "Kikusui
  has LAN now, I want the one-off signal button in our control. Then we
  turn that one off no matter the dac voltage"). This crosses the
  2026-09-14 read-only rule for the Kikusui link, which existed so the
  recorder could never drive the supply; he was told and holds course.
  Widened the same night ("Off and on. Why not? Then we have full
  cathode control when powered"): the crossing is exactly two writes,
  `OUTP 0` and `OUTP 1`, never a setpoint; the client's allowlist grows
  by those two and a test holds it there. Off is a safety press, always
  allowed; on is a setter, behind the Remote switch, the lab's word and
  the operator lock, and refused while the supply is not answering, so a
  blind on is never sent. Build:
  - `KikusuiLogger` takes an "output off" request on its own thread,
    sends `OUTP 0` between polls on the socket it already owns, reads
    `OUTP?` back and logs "Kikusui output OFF (confirmed)" or the failure;
    with no recorder running (no acquisition) a one-shot connection does
    the same. LAN lost: the press fails loudly and says so; the DAC
    drive is turned off regardless, as today.
  - The press is a safety press, so it is always allowed, like Stop all
    outputs — no Remote switch, no name, no lab's word — and Stop all
    outputs sends it too. On the web Cathode card the OUTPUT lamp is the
    button: green when the telemetry says on, grey when off, dim when
    unknown; pressing it turns the output off and nothing else. On the
    rig's Cathode dock a plain "output off" button beside Off.
  - `POST /api/cathode-output` `{"on": false|true}`; the web lamp is a
    toggle (off never disabled, on gated) and the rig's dock has both
    buttons. AGENTS.md's "Kikusui measurement first" paragraph gets the
    dated amendment.
  Ready to build after the cathode-curve slice (same files).

- Should the time window stay a set of fixed spans (now a compact choice
  on the charts' toolbar) or become direct: drag across a chart to zoom,
  double-press to go back to live? — the owner's call. He said the fixed
  spans, copied from the Qt window, "feel wrong" in a browser without
  saying what would feel right.
  Stakes: only how the eye chooses a span; nothing recorded changes.
  Recommendation: keep the fixed spans on the toolbar for now and try
  drag-to-zoom on one chart in a later release, because a phone thumb
  drags badly and the spans still have to exist for it.
  Safe default: the compact fixed spans stand.

- The 4.6.0 review (queezz, 2026-09-08, first look at the restarted rig;
  "log this and design, don't dev" — he is taking the design to GPT too,
  so this item is the brief and the record, not a build order). What he
  saw, in his words, then a proposal.

  Defects and complaints:
  - "Bu is not visible. There's data, but it's not showing." The 4.5.0
    rule that a flat curve steps out of the way hides a channel that has
    data; the legend reads `Bu flat` and he reads it as gone.
  - "log/lin in a card far from the plots is bad. We have space in the
    plot cards." The Lines card's two scale rows belong on the charts.
  - "View card. Don't need tiny explainer text. And the card reads
    crowded. There are two jobs, but they read as one with 5 options."
  - "Window has 'full...' explained. Only that. No need. Also full
    doesn't work. Which is fine-ish." (Full still shows what the ring
    gave; the browser's own history is not reaching the window cut.)
  - Control: "The name selector and password are inside Operation. Bad.
    We have rails for that. Main window is for operation."
  - "On this page has no meaning on my big screen. Maybe on mobile or
    maybe on a laptop. Not here, definitely."
  - "General layout reads as broken. There are numbers and names trying
    to organize. And they fail. They just crowd the page, hide the work
    surface."
  - "Start/Stop are big buttons. They warn before stopping. But they
    should be loud. STOP is stop! Not a casual button. Not a tiny pill.
    Same with the start. Don't have to be huge. But they have to be
    special and visible at a glance. Not 'where do I stop this thing???'
    Stop all outputs is crying in the mean time. Maybe stop/start are
    bigger on that rail? Stop all outputs should get quieter."
  - "The top bar is full width, while the view is not. Maybe not the
    best UX."
  - "There's still no mixed mode to control and see the current values
    and plots. And why not? Especially on a big monitor???"

  What the screenshot shows behind those words: the left rail holds one
  card, Stop all outputs, and nothing else; the gate (switch, holder,
  reason, Take over), Start and Stop, the name and the lab's word all
  live inside the faceplate's own column, above and below the setters;
  the readings stand in four separate cards to the right of it; the
  right rail is the index. So the page has a control rail with no
  controls in it and a work surface carrying the controls that belong
  in the rail.

  Proposal (a session's design, for him and GPT to cut at):
  - Every switched-on curve is drawn, always. A panel with two curves of
    different size gets a second y axis on the right in the second pen's
    colour, so Bu and Bd both read; "flat" as a state goes away.
  - The log | lin switch moves into each chart's legend row, beside its
    curve switches (the WEBUI.md amendment of 2026-09-07 already allows a
    chart's own controls in its legend). The Lines card keeps only the
    median, retitled Median; no aside text anywhere in the rail.
  - View becomes two plain rows with their own labels and no aside:
    "Show  All | Vacuum | Plasma" and "Screen  Normal | Monitor |
    Operate"; or two cards if a row cannot stay on one line.
  - Window: drop the aside; either make Full cut the browser's own
    history (the 4.1.0 promise) or remove the button.
  - Operate, the mixed mode, for the big monitor: the Control faceplate
    as a wide left column, the five readouts and the three charts on the
    right, the gate and the name in a narrow rail beyond them; on a
    laptop the same DOM stacks. Reached from the Screen row and from the
    Control tab.
  - Control: the main column is the faceplate only, groups titled in
    plain words with no numbers, no index card at any width above the
    rail breakpoint (keep it as a fold on phones only). The left rail is
    the gate (switch, holder, one reason), then Start and Stop as one
    pair of large bordered buttons — Stop in the stop colour, Start in
    the live colour, both full-width and unmissable — then the name and
    the lab's word, then Stop all outputs as a quiet full-width bordered
    button with red text, no fill.
  - The tab bar's contents align to the page's own max width so the
    brand sits over the left rail and nothing spans past the content;
    the bar's background may still run edge to edge.

- The alarm when the reader is lost, and raising the dead (owner
  decision 2026-09-07, "Hold and alarm!"). The first part shipped in
  4.11.0: the reader retries a failed I²C read instead of dying, the main
  thread logs "Reader lost" when samples stop and "Reader back" with the
  gap, and the launcher keeps the program's error output beside the data.
  What is still open: the rig's own alarm — blink the indicator LED the
  rig already has (or a new one; queezz has an easy spot to wire it) and
  buzz the display's buzzer, briefly, not continuously; the web view's
  alarm — a visible blink on the page when the data chip goes `stale` and
  spoken words through the browser's own speech synthesis ("reader lost
  on the rig"), no server-side audio; a Restart reader press (queezz,
  2026-09-07: "an option to undead the dead reader mid flight"), on the
  rig's control dock and the Control tab's Acquisition group, that spawns
  a fresh ADC worker while the DAC workers and every output stay exactly
  as they are, and keeps writing the same data file with one log line
  marking the gap — the watchdog's "Reader lost" is what makes that press
  meaningful, and the retry inside the reader is what should make it
  rare; and, later, the plasma box thermocouple (queezz, 2026-09-07): it
  is not on the Pi at all — the MAX6675 worker in the code was the old
  membrane heater's — and reading it needs a thermocouple amplifier
  module wired in first, his hardware work. Once it reads, two warnings
  join the same alarm: "no thermocouple signal" and "temperature rising",
  the second against a slope over a few minutes rather than a threshold.
- What upsets the I²C bus when the plasma arcs (queezz, 2026-09-09: "I
  need to look inside RasPi for some voltage/heating issues. Cause things
  break when we have plasma"). Measured that evening: the Pi's own supply
  is clean — `vcgencmd get_throttled` reads `0x0` twelve days after boot,
  so no under-voltage or throttling ever, core at 50 °C, and the kernel
  log carries no I²C line at all. So the fault is on the I²C wires, not
  the Pi's power: both deaths of 2026-09-09 (18:20:36 and 18:27:27) came
  while the preanode was dumping current to ground and Ip was jumping by
  amperes, and the ADC board (ADS1115 at 0x49 with its PCA9554 multiplexer
  at 0x3E) and the cathode DAC (MCP4725 at 0x60) share bus 1. Since 4.11.0
  a fault there is a logged retry rather than a death, and the stderr file
  will carry the exception's own words next time. Hardware side, his: a
  ground path for the arc that does not run through the Pi's ground, and
  shorter or shielded I²C leads to the two boards.

- A diagnostics tab for the ADC and the DACs (queezz, 2026-09-07: "it'd be
  nice to have a diagnostic tab for ADC/DAC. ADC one showing all channels"):
  every ADC channel as its raw voltage beside its converted value, the two
  DAC outputs as held, and a raw-voltage switch on Live for a channel under
  diagnosis (his other ask that day: "an option to show raw voltages for
  diagnosis"). Needs the ring to carry raw volts beside converted values
  (`_publish_step` has both; the CSV already writes both columns).
- Control and the plots side by side, the second step of the Control tab's
  density (queezz, 2026-09-07: "Ideally control plus plots should live side
  by side. Like in the GUI. For real operation. But that's maybe too
  crowded"). 4.6.0 built the first step — every press in one 384px faceplate
  with its readings beside it — and shipped Monitor mode, so the machinery
  the second step needs already exists: a mode in the address, the rails as
  edge drawers, and `MODES` in `controlunit/web/server.py` takes a third
  entry. The shape: `?mode=control` on the Control tab, the faceplate in its
  fixed narrow column and the Live charts filling the rest, rails in the
  drawer.
  What is measured, so nobody re-measures it: with both rails away the
  reading column is 1225px of a 1280px window, which is the faceplate's
  384px and 827px of charts. The faceplate itself is 840px tall, against
  644px of usable height at 1280×700 and 844px at 1280×900 — so the mode
  fixes the width and not the height, and on a short window the faceplate
  still scrolls beside the charts. Two things would have to be settled
  first: whether the charts in that mode are the Live tab's three or a
  chosen one, and whether the faceplate scrolls on its own or with the page.
  It also wants the plotting code on the Control page, which today only
  Live loads.
- Why "at a glance at 1280×700" was not reached on Control, for whoever
  wants the last of it: the faceplate is 840px of presses against 644px of
  window. What is left to cut is structural, not cosmetic — the gauge and
  baseline groups behind a disclosure (about 180px, at the cost of hiding
  controls), or dropping the left rail on Control so the faceplate's groups
  can run two-up (about 360px, at the cost of the reading column's left edge
  jumping between tabs, which the house's rail law warns against). Both are
  worth queezz's eye before anyone builds them; neither is worth doing
  quietly.
- Findings of the 2026-09-15 evening analysis (docs/diagnostics/
  2026-09-15-plasma-run-and-noise.md; vault note "Plasma run and noise
  2026-09-15"), each with what it asks of the code:
  - The ADC file's `PresetV_cathode`, `PresetV_mfc1` and `PresetV_mfc2`
    were 0 in all 24,708 rows of the plasma run: the manual cathode drive
    reaches the record only through the Kikusui sidecar's
    `commanded_cathode_mv`, and the gas was opened outside ControlUnit.
    The manual drive writes `PresetV_cathode` from 4.23.0; the file header
    should still say what those columns carry.
  - Ip noise is the instrument's, not the plasma's: sd 0.018 A quiet and
    0.021 A at 0.79 A. Two lines on Ip only: 0.1333 Hz (7.5 s, 13–18 mA,
    present before the Kikusui was configured) and 3.3333 Hz = fs/3
    (lag-3/6/9 autocorrelation 0.72/0.60/0.52). A 3-sample boxcar puts an
    exact zero on fs/3 where a 3-median does not; 21 samples (1 s) for the
    rest; Bu and Pu want 11; Bd cannot usefully be filtered (a 109 s
    wander and a −0.8 mTorr standing offset). Whether fs/3 is the read
    schedule needs a run at another sampling rate. This is the filter
    build the noise-study item asked for. Superseded on 2026-09-19 by the
    Hall item under Ready to build: the fs/3 line follows the sample count
    (the batch of three), the 0.133 Hz line is 7.500 s of clock time, and
    three notches do at 0.1 s what the 21-sample mean did at 1 s.
  - The "1 A by the PSU" is not in any file: the Kikusui read 16.5 A
    (filament heating current); the discharge supply's own readout is a
    separate instrument ControlUnit does not log. Ip followed filament
    power (97 W → 0.12 A, 105 W → 0.26 A, 116 W → 0.42 A, ignition at
    18:54:14 in two samples), gas moving 0.7 % across the staircase —
    evidence for his item (a) on holding power. Inside the settled
    discharge Ip and Ic are uncorrelated (r = 0.006).
  - Off states are not self-evident in the analogue channels. Correction
    from queezz the same night: the ion gauge controllers were on all
    evening ("Imagining things. IGs are on"), so Pd's steady 1e-8 Torr is
    a live downstream reading and the 3e-10 Torr stretch on Pu2 is not an
    off state but whatever its controller put out then; the analysis read
    both as off and was wrong. What did switch off was the Kikusui, and
    the file shows it only late: `output_on=1` for 98 s after the drive
    went to 0 mV, then `unavailable` from 19:11:58. So the instrument-off
    flag must be operator-set or read from the controller — the toggles
    item above stands as designed, and the file alone still cannot tell.
  - Bu went electrically noisy 19:20:50–19:23:50 (sd 1.4e-4 Torr,
    negative excursions) with nothing logged; one 0.35 s gap in the main
    run; zero tracebacks.
- Confirm each instrument's valid range, minimum and maximum, from its
  manual and from real data, and keep the numbers in one place (queezz,
  2026-09-15: "The min max should be confirmed for our units from the
  manual and actual data. I forget!"). One table, in `settings.yml` beside
  each channel (`Valid Range: [low, high]` in the channel's own unit) and
  echoed in docs/hardware/channel-map.md and the file's provenance
  header, which the readout tags, the curve-steps-aside rule and any
  "looks off?" heuristic all read from. To confirm, per channel:
  - Bu: MKS 627, 1 Torr full scale; Bd: MKS 628B, 0.1 Torr full scale —
    the usable fraction of full scale from the MKS manual (the Baratron
    pages are in the vault's Hardware folder or the explainers' hardware
    write-ups), against the data: Bd's own behaviour says above 1e-5
    Torr, Bu's is to be read off a pump-down.
  - Pu: Pfeiffer PKR251 full-range gauge reading as a Pirani (the Penning
    stage does not ignite): the Pirani part's range from the PKR251
    datasheet (the explainers hold it), against what it read tonight
    (1.2e-5 Torr at a chamber near 1e-9 — that is its floor, not the
    pressure).
  - Pd and Pu2: the ion gauge controllers' model and range from the
    vault's Hardware notes, and what each reads against the Baratrons
    when the chamber is in both instruments' range.
  - Ip: the Hall sensor's model and range (settings say 5 A per volt
    about 2.52 V), against the 0.8 A plasma of tonight and the noise
    measured (docs/diagnostics/2026-09-15-plasma-run-and-noise.md).
  - Uc and Ic: the Kikusui PWR401L's own limits from the manual scans in
    the vault (`Hardware/Equipment/Kikusui Power Supplies.md`).
  A session can do the reading; where a manual is a scan, say which page
  the number came from. Result: the table, and a short note in the vault
  under Hardware saying where each number came from.
- Should the live Ip go through the September notches now (3-sample mean
  and three notches at 7.5 s, docs/diagnostics/2026-09-19 and
  2026-11-18)? — the owner's call. Since the 11-11 breakout the noise they
  remove is small: a live reading goes from 8.6 to about 5 mA at 0.1 s
  delay, against 22.9 to 9 mA in September.
  Stakes: the PID's input and the readout get 40 % less noise; a filter
  changes what the loop sees, so it is a versioned build with the raw
  readings still recorded.
  Recommendation: for the PID's input only, when the PID is next worked on.
  Safe default: no filter, as now.
- Sync the rig's data to the NAS (queezz, 2026-09-07: "we need later to
  build the sync to NAS feature. But not today"). The record is
  `~/work/cudata` on the Pi — one CSV per run, 1324 files today, plus
  `controlunit.log` — and nothing copies it anywhere. Needs from queezz
  before the first line: the NAS address and share, whether the Pi pushes
  (a timed `rsync` from the Pi, credentials in a machine-local file, never
  in git) or the office PC pulls, how often, and whether a finished run
  should be marked so a half-written file is never taken. The web view
  would then say on the Lab or Control tab when the last sync ran and
  whether it succeeded, one line, never a second state vocabulary.
- The upstream ion gauge shipped in 4.18.0 as `Pu2` on channel 16 (queezz,
  2026-09-15). Three of its four questions were answered by taking the
  downstream gauge's answers, and stay open only until the first file
  records them: is `Pu2` the name you want, is its controller the same
  0–10 V linear-times-exponent kind with a Pa log mode, and does the
  Pfeiffer `Pu` stay beside it — the owner's call. Each is one line in
  `settings.yml` and the docs today; after the first run, a rename is a
  new column name a reader has to know about.
- Rig code issues found 2026-09-04, ranked in the log entry of that night:
  the ADC gain button is a no-op; a 9-hour offset hard-coded in the plot
  axis; the "two workers done" count against three workers. (The run held
  in memory was fixed in 4.22.3 and the PID period following a sampling
  change in 4.23.0.) None is urgent at 0.1 Hz. Two more
  from 2026-09-07 for the hardware side, not this code: Bu swings wildly
  below its detection floor (queezz's guess, the MeanWell supply) and Ip
  wants an RC filter on its ADC input; the browser's median smoothing is
  the display-side stopgap.

- The current box's current as a curve beside `Ip` on the Plasma current
  chart. 4.35.0 shows it as a readout only. A curve would make the
  calibration comparison a glance, but its legend pill would have to arrive
  with the box without moving the chart's axis buttons. Build it once the
  box is wired and its first runs show it is wanted.
- On this home PC (powerq), `tests/test_qt_acquisition.py` crashes Python
  with a Windows access violation inside `qt_app.processEvents()` when its
  tests run in one process (first at
  `test_hold_hands_the_cathode_to_the_hand_at_the_loop_s_drive`). The
  4.34.1 tree does the same, and every test passes run on its own
  (2026-12-14, 47 of 47 both trees). Until it is found, run that file one
  test per process on this machine; the rest of the suite runs together.

## Reported, not reproduced

- The program crashed (status 139, a segmentation fault) after its graceful
  stop on 2026-12-14 18:46:58. The 4.34.1 program had run five days. Its
  Log's last line is the stop's own: "the run was stopped first, outputs to
  zero". So the order held, and the crash came in the teardown after it.
  Every earlier graceful stop on the rig wrote 143. The only other trace in
  that life's stderr is a pyqtgraph dock drop that failed
  (`DockDrop.dropEvent`: `'NoneType' object has no attribute 'moveDock'`).
  A dock dropped where pyqtgraph had no area may have left it holding a
  dead one. That is a guess, not a finding. If a stop ends in 139 again,
  check that life's stderr for the same drop. A drag of a dock to the
  window's edge, then a stop, may reproduce it off-rig.

- The Pirani reads below the rig's own Pu (queezz, 2026-10-07 17:43:
  "The pfeiffer reads 7.7e-4, while our ADC shows 8.5e-4. And all are
  below the baratron. I trust Bu more that this pirani"). One more pair
  of numbers for the Pu conversion item below.

- Clicking the page logo produced an error before acquisition was started,
  and did not after (queezz, 2026-09-04, against 0.5.0 on the rig). Not
  reproduced off-rig: loading `/` before acquisition answers 200 on 0.6.0, and
  the logo now leads to Live rather than Lab. If it recurs, the browser's
  console line or the rig's terminal output is the evidence needed.

## Settled, kept here only until the next session reads them

- 4.11.0 (2026-09-09): "logging stopped" reproduced by queezz twice in
  one evening and read from the rig's records: the data file stops mid-row
  with no "stopped" line, the PID inside the dead reader stops moving the
  DAC, and Stop/Start brings both back — the same shape as Mizuno-kun's
  four "data logging interrupted" of 2026-08-19/20, which this closes. The
  reader now retries a failed read and logs it once, a row that cannot be
  recorded is dropped, a stuck conversion raises, the main thread logs
  "Reader lost"/"Reader back", and the launcher keeps stderr beside the
  data. The cathode has two modes on the rig's Cathode dock and the web
  Control tab: PID in amperes and Manual in millivolts, each turning the
  other off; the Settings dock's "Output voltage" row moved there. AGENTS.md
  names the neighbours: "see the pihti log" means the vault's journal file.
- 4.6.0 (2026-09-08): the Live tab has a Monitor mode — `?mode=monitor` in
  the address, the tab bar and both rails away, the charts across the whole
  window (673px of reading column becomes 1225px), the two status pills
  where they were, and the rails back as edge drawers in the diagram's own
  shape, with Escape leaving the drawer first and the mode second; a Vacuum
  and a Plasma preset over the per-curve switches, remembered per browser,
  changing what is drawn and nothing that is recorded, with a panel whose
  curves are all off keeping its legend; the Live rail's Scales and
  Smoothing merged into one Lines card to make room, at 604 === 604 with no
  slack left; and the Control tab's presses gathered into one 384px
  faceplate with their readings beside it, taking the page from 1248px to
  1024px at 1280×1000. The name and the lab's word stand outside the block
  the gate disables, because they are how the gate is opened.
- Finding PIHTI Log (order 2026-09-04, answered): "the IPs are quite
  static-ish for years on our Optical Lab VLAN. So writing it down." The
  Pi's `neighbours.yml` names the office PC as `AK-office.local`; if that
  name ever stops answering from the Pi, the address goes in that file by
  hand, exactly as the order says.
- Who may set from a browser (order 2026-09-04, answered): "stop the flow
  is fine. How about a password, but not for security... to avoid 'Oh, I
  found this webui, let's push some buttons'." Built as the roster: a name
  from the lab's list, the same list PIHTI Log reads, plus, since the
  evening, the lab's word typed once per browser (owner decision
  2026-09-07, live: "a fence one can walk over. Fence is enough").
- lab-cli removed the controlunit entry from its registry (its notes of
  2026-09-04, read 2026-09-07): the rig launches itself, so Lab never
  launched it and never could. Nothing here waits on lab-cli any more; a
  version for the rig on the office PC is the fleet map's to show, not
  Lab's.
- PIHTI Log's letter `20260904-39c8138b-140030` (read 2026-09-07): the
  health and neighbours shape accepted; its one ask, the first date the
  Pi's logger ran the ampere code, answered by letter 2026-09-07 — the run
  file `cu_20260905_105520.csv`, started 2026-09-05 10:55 under 4.0.0, is
  the first; every file before that date is millivolts.
- 4.2.0 (2026-09-07, evening): the lab's word `plasmabox` as a fence in
  front of setting ("not security, just a fence one can walk over"), in
  `~/.controlunit/fence.txt` on the Pi; and the Lab tab as the diagram's
  Services board with the three siblings' shared state meanings (PIHTI
  Log's letter `20260907-d526b38c-482393`, answered by
  `20260907-d1c08989-87a3b7`).
- 4.5.0 (2026-09-07, night): the Lab board's own numbers are the diagram's
  and the journal's — 16rem rails, 260px cards, a 14px gap — so all three
  break at the same window widths (two across and one below at 1280, three
  across from about 1415, which his Mac has), with the fact labels beside
  their values again; the rig says whether it is stopped, measuring only, or
  holding gas or the cathode, in `/api/health`'s detail, in `/api/state`, on
  the Live tab's own pills and in the check `AGENTS.md` now writes into the
  Pi-update recipe; the lab's names refresh themselves from PIHTI Log's
  `/api/roster` behind the neighbour probe, keeping the last copy when it
  does not answer, with the push script kept as the fallback; and every
  chart carries the switches for its own curves, with a switched-off, empty
  or flat curve saying so and stepping out of the axis's way. Letters
  `20260907-f9a313ab` and `20260907-95bde394` collected; notes
  `20260907-2e0205ef` and `20260907-6f353ea0` logged and acted on.
- 4.4.0 (2026-09-07): PIHTI Log's Mac audit and three owner directions of
  that day, all shipped — the Live charts no longer grow on a Retina screen
  (a panel's layout height and its drawing buffer are two attributes now);
  an idle rig is `ok`, with `degraded` kept for a run that stopped
  delivering samples and for dummy hardware; the Lab tab is the trio board,
  three cards across in one order on every machine, this program's card
  third; `neighbours.yml` may carry an `open_url` a browser can reach
  beside the `url` the rig probes; the Log's Retained and Shown are two
  labelled counts; and colliding roster names carry their username.
  Letters `20260907-023785d0`, `20260907-50ccf555`, `20260907-86d2c305`
  and `20260907-43cf71f7`, collected and answered.
- 4.2.1 (2026-09-07, night): the board in the diagram's 0.8.0 shape —
  start rows in plain words with the command behind a toggle that
  survives refresh, ControlUnit's own card starting from the rig's screen
  and never `lab controlunit`, the right rail a glance list of the six
  chips with a More press (letters `20260907-e7d85b5b-507a68` and
  `20260907-ad4abb91-ba7f13`, answered). The Pi's `neighbours.yml` wants a
  `start_how` line per neighbour, plain words, when queezz says.
- The quit button coming back ten seconds after Stop (queezz, 2026-09-07)
  was the ADC worker sleeping a whole sampling period before reading its
  abort flag; from 4.1.0 a worker's sleep wakes within a tenth of a second
  of an abort.
- Stopping acquisition no longer forces the Remote switch off (4.1.0): a
  browser may stop and start a run, so the switch stays as the person at
  the rig set it, and it is still the only place Remote is turned on. The
  operator lock is still released on stop.
- 4.0.1 (2026-09-05): setting from a browser is gated by the switch on the
  rig and the operator lock, and by nothing else; switch labels no longer
  clip; no tab prints its own name as a heading.
- Version 4.0.0 (owner decision 2026-09-04): the major number names an era,
  told in `docs/history.md`; `pyproject.toml` declares the package and the
  fleet reads its version from there.
- Sampling at 0.1 Hz on the rig is deliberate for long overnight runs
  (queezz, 2026-09-04); the web view's stale line follows the sampling
  time, so at 10 s it is 50 s.

- Diagnose and correct the ADC sampling cadence: the September 10 run requested 0.1 s but averaged 0.175640 s, with 46 intervals above 0.3 s and five above 0.4 s. The fast path waits a full period before doing acquisition work; slow successful reads also escape exception logging. Measure stage durations and overruns before attributing burst delays to hardware or GUI load. Evidence: docs/diagnostics/2026-09-10-plasma-reader.md, Timing follow-up.


- ADC timing follow-up implemented locally in 4.13.0: deadline scheduling, typed batch buffers, vectorized plotting, elapsed ready polling and stage summaries. Off-device benchmark and fault tests pass; obtain comparable rig timing before declaring 10 Hz resolved. Rig timing obtained, 2026-10-22 to 11-13: mean interval 100.1 ms, 0.14 % above 150 ms, only I²C retries above 0.3 s, so the cadence is resolved on the rig. Remaining concern: queued tail/run identity at shutdown (the unbounded history was fixed in 4.22.3). See docs/diagnostics/2026-09-10-adc-timing-optimization.md.
