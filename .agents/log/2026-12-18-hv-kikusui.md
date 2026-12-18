# The HV supply, a second Kikusui, read only — 2026-12-18, 4.38.0

**Not deployed.** Committed locally on `master` on top of 4.37.0, not
pushed, not pulled to the rig; the rig and the Pi were not touched, and
nothing was ever connected to a real supply. The deploy is queezz's.

## The ask

From the Mizuno session, on queezz's words there the same day: "In the
meantime, I want to swap HV PSU to our Kikusui. Ask ControlUnit to be ready
for another one, and give us clear how-to in PIHTI log on how to enable
Lan. We did that for our cathode heater Kikusui", and "Our HV Kikusui is
PWR, 650V". A second message named it: a PWR401H (0-650 V, 400 W), which
queezz confirmed from Kikusui's lineup table ("H version"). The serial is
not yet known. The students' how-to was written there, in the vault, as
`HowTos/Kikusui HV supply on the LAN.md`.

That session's suggestions, which this repo's rules then decided: an
identity check by model and serial, a file per role so `kikusui.yml` stays
as it is, its own sidecar, read only first, honest mA, DHCP. Its remark
that 665 V (12-17) is above the PWR401H's 650 V is in the docs page.

## What was built

- `controlunit/devices/kikusui.py`:
  - `HVConfig`, the cathode's fields plus an optional `serial`;
    `load_hv_config()` reads `~/.controlunit/kikusui_hv.yml`, None when
    absent.
  - `WrongSupply(ValueError)` for another model, another serial, or a
    reconnection to another unit.
  - `ReadOnlyClient.MODEL` and `_check_identity`; `HVClient` (model
    PWR401H, allowlist the eight queries only, `set_output` refused before
    connecting) and `HVDummyClient`.
  - `KikusuiLogger` got class attributes for its Log label, file prefix,
    schema, thread name and the "manual drive unchanged" clause, and hooks
    (`_client_for`, `_context_row`, `_header_extra`, `_poll_failed`,
    `_connected_words`, `_open_file`). `_run` now opens its file through
    `_open_file`, at Start unless `LAZY_FILE`. The cathode's wording,
    header and columns are byte-for-byte what they were; its 49 tests pass
    unchanged.
  - `HVLogger`: `hv_<stamp>.csv`, schema `controlunit-kikusui-hv/v1`, no
    cathode context columns, the file opened at the first answer, LOST and
    BACK only after that, "HV Kikusui not recorded: <host> answered as
    '<IDN>' (...)" once per run for a wrong instrument, and
    `request_output` refused.
- `controlunit/main.py`: `hv_message` signal, `_start_hv_logging` after
  the current box, `_stop_hv_logging` after it, `_publish_hv` (seen is
  sticky), `_hv_readouts` (`Uhv`, `Ihv` in mA, after everything else in
  the value browser).
- `controlunit/web/status.py`: `HV_PEN` (#e040d0, about 306 degrees, in
  the gap between Ip's violet and Pu's crimson), `short_number`,
  `record_hv`/`_read_hv`, `hv` in `/api/state` (with `error` while not
  fresh, so a person setting it up can see why).
- The page: **HV V** and **HV I** cards at the strip's end, absent until
  seen; `paintHV` in `live.js`, numbers in their shortest form. Not on the
  folded line.

## Choices worth knowing

- **Read only, no presses.** The cathode's two writes were given in so many
  words on 2026-09-15; nothing like that was said for this one, and its
  output is 650 V on the target. Asked of queezz in directions, with Stop
  all outputs.
- **Model fixed in code, serial in the file.** As the cathode's model is.
  Model alone already keeps the two supplies apart (L vs H); the serial
  guards against a lease moving to a second PWR401H.
- **Quiet until it answers**, unlike the cathode's recorder, which opens
  its file at Start: the HV supply is off whenever the target is not
  biased, and queezz's word on the current box ("if it's not running or
  wired, we don't get noisy errors or empty columns") fits it. The one
  exception, a wrong instrument on the address, is said because silence
  would hide a misconfiguration.
- **`hv_` not `kikusui_hv_`.** `data/rig/2026-10-05/analysis/endings.py`
  globs `kikusui_*.csv`.
- **Shortest digits, in mA.** The target draws 1-3 mA from a meter built
  for amperes; the resolution is unmeasured. The screens never add digits;
  a fixed format would.
- **Not in `outputs live` or idle sampling.** Both read only what this
  program drives or the cathode supply; whether the HV's output should
  count is asked in directions.

## Counted in both (the same day)

Asked whether the HV output should count as "outputs live" and as work for
the idle step-down, queezz: "Count it in both". One change does both:
`live_outputs` (`controlunit/web/status.py`) names `HV supply` after the
four driven outputs while `hv` is fresh and reads `output_on: 1`, and
`MainApp._idle_busy` already asks `live_outputs`. Only a fresh reading of
on counts, unlike the cathode supply, where not knowing is work: the HV
supply is switched off when unused, so out of sight is nearly always off,
and counting it would keep a rig with it powered down at fast sampling for
good. AGENTS.md's pull rule now names it. The idle Log line says "supply
outputs off" and "a supply's output" rather than the cathode's alone. Four
more tests in `tests/test_kikusui_hv.py`. Kept in 4.38.0: nothing of it had
left this machine.

## Checks

- `tests/test_kikusui_hv.py` (27): the config; nothing written (the
  socket sees no byte for `OUTP 0`, `OUTP 1`, `VOLT 650`, `*RST` or a
  press); a PWR401L refused on the HV client and a PWR401H refused on the
  cathode's, before a press; the serial; the file against a loopback fake
  PWR401H; a supply that never answers (no file, no line); a PWR401L on
  the HV address (one line, no file, only `*IDN?` sent); outage after the
  first answer; a supply off from Start; the web state; the cards' place
  and absence; the value browser rows; the start's three quiet or
  one-line endings.
- `tests/web_hv_behavior.cjs` (6) for `paintHV`.
- Card counts in `tests/test_web_page.py` 9 -> 11.
- Gates: see the commit. Not checked in a browser: no live run was made
  this time (the dummy stands in with zeros, and the cards' place and
  absence are held by the page tests).

## Also passed on

The Mizuno session's note from its 12-17 analysis: Bu read -3.19 and
-2.99 mTorr at base, an unadjusted zero (queezz: "Bu at base pressure is
ZERO, not adjusted"). Written into directions as owner work at the gauge;
the page already marks a negative Bu "below zero" and offers Zero Bu for
the display.

## The review, and 4.38.1

queezz: "run a full code review for bugs and seams, fresh subagents. Fable
and Opus? Different roles?" Two fresh agents over 0e555f6, f43fc32 and
e6f867c, read only: Opus line by line for bugs, Fable for the seams between
recorder thread, main thread, web state, page, rig state and docs. Opus ran
the cathode recorder before and after the refactor against one scripted
SCPI server: every Log line, header, row and wire command identical.

Fixed in 4.38.1 (CHANGELOG has the list): the `finally` that closed the
file first (Opus, the one real regression of the refactor, and the same in
the box), the box's overflow in discovery and in `_finite`, non-ASCII box
names in the Log, the full-reply loop that did not move on, catch-up
samples shown as live, LOST after three quick misses, the HV recorder
reconnecting to a wrong instrument every 5 s, the HV file named before it
existed, no page-side expiry on the Ibox and HV cards, an undimmed box card
with no number, and the Python and page number formats disagreeing far
from the rig's range. Tests for each in `tests/test_currentbox.py`,
`tests/test_kikusui_hv.py` and the two `.cjs` files.

Left, and why:
- Same-second second Start: the box and HV files are opened "x" and the
  recorder says STOPPED; the older ADC-file collision, already in
  directions.
- Stop joins the three LAN recorders one after another, up to about 4.5 s
  on the main thread at worst: in directions.
- A session asked to stop the program now refuses while the HV output is
  on, though the program cannot zero it: queezz's rule, asked in
  directions rather than changed.
- The Program closing line's "outputs to zero" does not name the HV
  supply, which is left as it was; wording, left.
- The hide/show pills read `Uhv`/`Ihv` beside cards named "HV V"/"HV I",
  as the cathode's read `Uc`/`Ic` beside "Cathode V"/"Cathode I".
- The box has no dummy-hardware gate: intended, now said in the docs and
  at the start.
