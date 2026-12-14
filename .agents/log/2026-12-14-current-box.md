# The current box, read gently — 2026-12-14, 4.35.0

queezz, with the cold-start packet: "Read the post, and integrate the
current box. But gently. So if it's not running or wired, we don't get noisy
errors or empty columns."

The post was the Kawabata project's letter `20261209-632ab0c5-3d73e4`. It
carries queezz's words of 2026-12-09: "I built a curent logger based on my
TC-logger. Need to wire it up on PIHTI, and also in ControlUnit." It asked
for three things:

1. read the box as any LabKeeper box, onto the ADC rows' clock;
2. show it beside Ip on the Control dock and the web page;
3. add it to the channel map with its wire and turns.

The box's contract was read from tclogger (`README.md`, "Current box" and
"LabKeeper"; `docs/labkeeper.md`), from labkeeper-boards
`docs/current-head.md`, and from labkeeper's `discovery.py`. Nothing was
changed in those repositories.

## Built

- **The recorder.** `controlunit/devices/currentbox.py`, `CurrentBoxLogger`,
  works like the Kikusui recorder: its own thread, socket and file, stopped
  after the hardware. It finds the box by UDP discovery (or at a numeric
  `host`) and reads `/api/reading?since=` each second. Its first `since` is
  past the box's ring, so a run's file starts at the run, not eight minutes
  before it. It only reads.
- **Gently.**
  - A box that never answers leaves no Log line, file, card or dock row;
    `/api/state` carries `currentbox.seen: false` and nothing else a page
    would draw.
  - The file opens at the first reading.
  - LOST, BACK, restart, gap and a scale change are one row and one line
    each.
  - A wrong `currentbox.yml` is one line at Start, and acquisition goes on.
- **The clock.** `date` is the Pi's clock: each sample's box time plus the
  offset measured at the reply that carried it (the midpoint of the
  request), so it holds with the box's clock unset.
- **Screens.**
  - The Qt dock: `Ibox` in the free third cell after Uc and Ic, so nothing
    moves.
  - The web: a **Current box** card right after Ip, absent (`data-absent`,
    `hidden`, out of the pill set) until seen, and `Ibox` after Ip on the
    folded line.
  - The emerald pen `CURRENTBOX_PEN` sits in the widest hue gap, far from
    Ip's violet.
- **Docs.**
  - `docs/hardware/current-box.md` (new, in the nav).
  - The channel map gains a "Read over the LAN" section, with the box
    marked **not yet wired**, 2 turns nominal.
  - The threading doc, the web UI doc and the README.

## Verified

- **Gates.** 913 Python tests in one process, plus all 47 of
  `test_qt_acquisition.py` run one per process (see below); 81 node tests,
  6 of them new (`web_currentbox_behavior.cjs`); `mkdocs build --strict`.
  26 new Python tests are in `tests/test_currentbox.py`. `tests/conftest.py`
  stubs discovery for the whole suite, so no test broadcasts on a real LAN.
- **Against tclogger's stand-in box** (`tools/standin_box.py --box
  currentbox`, loopback only):
  - found, lost and back, restart;
  - every sample taken during a 25 s outage was recovered from the box's
    ring: 165 of 165, none missing;
  - one turn doubles the box's amperes;
  - the file is ASCII.
- **Scratch instance** (`lab start controlunit-dummy --port 48937`, scratch
  `LAB_*` roots, scratch home with `currentbox.yml` at `host: 127.0.0.1`,
  `wire: anode`; 4187 had no listener before or after):
  - no box, a run recording for 60 s: no Log line, no file, no card, no
    folded entry, no pill;
  - box started mid-run: one "found" line at the next look (00:14:27), the
    card beside Ip reading `anode 0.020 A`;
  - quiet 25 s: `lost —`, dimmed, one LOST and one BACK line;
  - hide and pill work; reload renders the card in place from the first
    paint;
  - Log and Lab tabs, Back and Forward, and Observe, Monitor and Control
    pages render;
  - Stop: `stopped —`;
  - no console errors;
  - rails at 76 px through the whole scroll at 1366x1000 and 1366x700.
- **The one movement.** On a page opened before the box first answered,
  its arrival moves the cards after Ip over one slot and the charts down by
  one card row (51 px at 1366). This happens at most once per program life;
  a page opened after it renders the card in place, and nothing moves at
  the first poll. It is the hardware appearing, like the quiet plasma
  chart opening, and is named here and on the hardware page.
- **Phone fit.**
  - The folded line with the box's entry overran by 8 to 10 px in the
    worst case (every value negative and at the top of its range).
  - While the entry is there, the type is 1.5cqi instead of 1.7cqi. With
    the page's poll paused, the worst case then measured 260 of 275 px at
    320, 309 of 331 at 375 and 321 of 345 at 390.
  - On the 1366 laptop the type is 10.2 px instead of 10.9; a rig with no
    box keeps 1.7cqi.

## Found on the way

- **The Qt acquisition tests crash together on this machine.** Run in one
  process here, `tests/test_qt_acquisition.py` ends in a Windows access
  violation inside `processEvents()`. The 4.34.1 tree does the same, and
  every test passes on its own on both trees. This is not this change's
  doing; it is recorded in directions.
- **A flaky test became frequent.**
  `test_a_slow_kikusui_stop_does_not_block_the_next_run` passed only while
  its assertion ran before the Kikusui recorder refused a same-second file.
  The extra start step made the refusal win (4 of 6 failed). The test now
  lets the second turn before its last Start (6 of 6 pass). The bug itself
  is still the "Same-second restarts overwrite" item in directions.

## Left

- **Wiring and naming the wire.** This is queezz's hands-on work, now an
  owner-work item in directions.
- **Not deployed.** It is not pushed or pulled. The rig was not read: this
  is the home PC.
- **A curve beside Ip.** This is in directions; it waits until the box is
  wired.
- **The vault note.** It waits for the rig to run 4.35.0.
- **The letter.** It is collected, and the reply to the Kawabata project is
  still to send.

agent: claude

## Deployed, 18:47 (a later session, on Katsura main)

queezz: "push new version with Current box to the rig. Rig is working, but
nothing is happening, so you can restart."

- **Gates again, on this machine.** 913 tests, and all 47 of
  `test_qt_acquisition.py` in one process with no crash here; `mkdocs build
  --strict`. Pushed `49070f9..0e555f6`.
- **Before.** `/api/health` "acquiring 11 channels at 0.1 Hz", no outputs,
  `operating.state` measuring. The run was `cu_20261209_181718.csv`
  (297 MB, five days at 10 s), with control held by a student from `.8`
  since 2026-12-09 18:17.
- **Stop.** A script from the Pi's `/tmp` (it removed itself and its cookie
  jar) sent SIGTERM. The Log ends "Control released (acquisition stopped)"
  and "Program closing: SIGTERM ...; the run was stopped first, outputs to
  zero", and the old file's last row is whole. **But the launcher wrote
  "exited with status 139"**, a segmentation fault, where every earlier
  graceful stop wrote 143. It came after the graceful path had finished,
  so the order held. It is in directions under "Reported, not reproduced".
- **Pull.** `pull --ff-only` to `0e555f6`, and `compileall` was clean.
- **Restart.** `x-terminal-emulator -e ~/Desktop/aktest.sh` on `:0`, as
  the desktop shortcut does. It answered as 4.35.0 "idle, not recording",
  and the Log said "Restored from the last run: Pd Torr 1e-6, Pu2 off,
  sampling 10 s".
- **Recording again.** Take over from the Pi, then start. The new run is
  `cu_20261214_184707.csv` at 10 s. The roster holds two entries under
  queezz's name, so the bare name the old recipe used was refused
  (identify 400). The script went on and started the run as `127.0.0.1`.
  - **Second take-over: wrong entry.** It used the entry that matches his
    handle here, one he has never used at the rig. The rig's Log keeps
    that line as it was written.
  - **Third, on his "Start as LAN".** At 20:27, control was taken as the
    entry his own presses carry, through the Pi's LAN address
    `10.249.254.21`.
  - The run went on unbroken (601 samples by then).
- **The box.** `/api/state` gives `currentbox` `seen: False`, `status:
  searching`, no file. The served page carries the card `data-absent
  hidden`. The Log has no box line and `cudata` no `current_` file. That
  is the gentle absence the change promised, on the rig.
- **Kikusui.** Telemetry LOST eleven seconds in: the supply is off.

The rig runs 4.35.0, recording at 10 s, no outputs, searching quietly for a
box that is not yet wired.

agent: claude
