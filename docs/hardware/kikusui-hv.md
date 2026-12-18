# The HV supply over LAN

The target's bias supply moves to the lab's 650 V Kikusui, a **PWR401H**
(PWR-01 series, the H version: 0–650 V, 400 W), and ControlUnit records it
over the LAN beside the cathode's PWR401L. queezz, 2026-12-18, relayed by
the Mizuno session: "I want to swap HV PSU to our Kikusui. Ask ControlUnit
to be ready for another one", and "Our HV Kikusui is PWR, 650V". From
4.38.0 the program is ready for it; nothing changes in a run until the Pi
has the file below.

The panel steps that put a PWR-01 on the LAN are the cathode supply's, in
[Kikusui over LAN](kikusui-lan.md#on-the-supply-once); the students' copy
is in the lab vault, `HowTos/Kikusui HV supply on the LAN.md`. Use DHCP
(CF61 = `110`): see [Its address](kikusui-lan.md#its-address) for what a
hand-typed address did to the cathode supply in November.

**A dark LAN lamp is CF40.** On 2026-12-18 the PWR401H's front LAN lamp
stayed dark while its rear port showed a link (green) and traffic (amber)
and CF61 already read `110`: the interface itself was off. queezz: "It was
C40". CF40 to ON, then apply, as step 2 and 4 of the cathode's steps say.
The lamp then reads as it does on the cathode supply: green on the network,
red an address already taken.

## What ControlUnit does with it

- **It reads, and never writes.** Each poll is the cathode's eight queries:
  `*IDN?`, `MEAS:VOLT?`, `MEAS:CURR?`, `OUTP?`, `VOLT?`, `CURR?`,
  `STAT:OPER:COND?`, `STAT:QUES:COND?`. Its client's allowlist is those
  eight and nothing else, so `OUTP 0` is refused before a byte is sent,
  exactly as `VOLT 10` is on the cathode's. The cathode supply has its two
  output presses because queezz said so for it (2026-09-15); this one has
  had no such word, and its output is 650 V on the target. Stop all outputs
  does not reach it.
- **It is never taken for the cathode supply, nor the cathode for it.**
  `*IDN?` must name `KIKUSUI,PWR401H` before anything else is asked; the
  cathode's client demands `PWR401L` before a poll or a press. With a
  `serial:` in the file, the serial must match too. Within a run a
  reconnection to another unit is refused as before. An address that
  answers as another instrument is said once in the Log, and is not asked
  again this run, because every retry would open another SCPI connection
  to whatever answered, the cathode supply included:
  `HV Kikusui not read further this run: <address> answered as '<its *IDN?>' (...); check kikusui_hv.yml, then Stop and Start`.
- **Its own file**, `hv_<stamp>.csv` beside `cu_<stamp>.csv`, schema
  `controlunit-kikusui-hv/v1`: the cathode file's columns without the
  cathode's command and PID target. Nothing that reads `kikusui_*.csv`
  picks it up. The header names the supply and says it is read only.
- **Quiet until it answers.** The supply is off whenever the target is not
  biased. A run with it off, unplugged or not yet on the LAN leaves no
  file and no Log line, and no card until it has answered once since the
  program started; after that its cards stay, saying why they have no
  number (`LAN lost`, `stale`, `stopped`), until the program restarts.
  `/api/state` names the file only once it exists. The file opens at the
  first answer, with
  `HV Kikusui telemetry file: hv_<stamp>.csv`, the settings, and
  `HV Kikusui telemetry connected (ok): KIKUSUI,PWR401H,<serial>,<firmware>`,
  which is where the serial can be read if nobody has yet. After that an
  outage is the cathode's: one `unavailable` row, LOST after three misses,
  BACK after a LOST.
- **A biased target counts as work:** see below.
- **On the screens once it has answered.** The web strip gains two cards
  at its end, **HV V** and **HV I**, in their own magenta pen (`HV_PEN`).
  The Qt window's value browser gains `Uhv` and `Ihv`. Before the supply
  has answered since the program started, neither is there. The folded
  line does not carry them: it is full on a 320 px phone.
- **No padded numbers.** HV I is in milliamperes, because the target draws
  1 to 3 mA (665 V bias on 2026-12-17), from a meter built for amperes.
  Both numbers are written in the fewest digits that keep the supply's own
  answer (`short_number`), so the screens never show a digit the supply did
  not give. The file has the answers as numbers. **How fine the PWR401H's
  current reading is at a few mA has not been measured.** Read it off the
  first run's file (the steps between distinct values) before using HV I
  for anything finer than "on and drawing".

The PWR401H's maximum is 650 V, a little below the 665 V of 17 December.

## The file on the Pi

`~/.controlunit/kikusui_hv.yml`, machine-local like the cathode's
`kikusui.yml`, never in git:

```yaml
host: 10.249.254.20      # the address its DHCP lease gave it, numeric
serial: ZJ000100         # optional: the rating plate's serial; given, it must match
```

`port`, `interval_s`, `timeout_s` and `retry_s` are the cathode's, with the
same defaults (5025, 0.5 s, 1 s, 5 s). An unknown key, a name instead of an
address, or an empty file is refused, said once at Start
(`HV Kikusui not read: kikusui_hv.yml not read (...)`), and the run goes on
without it. No file at all means no HV supply and says nothing. On dummy
hardware it is never contacted unless the file says `dummy: true`, which
stands in with zeros marked SIM.

Its address moves with its lease, as the cathode's did. Its mDNS name is
the model and the last five digits of the serial. The lab's unit is serial
**ZJ000100** (Kikusui's rating plate, beside the rear ports, read
2026-12-18; the institute's asset sticker on the case is not the
serial), so it answers as `PWR401H-00100.local`. On the Pi,
`getent hosts PWR401H-00100.local` gives the address. Edit `host:`, then
Stop and Start acquisition to pick it up.

**Where it is now.** 2026-12-18, about 20:05, read from the Pi:
`PWR401H-00100.local` resolved to **`10.249.254.20`**. The neighbour table
gave MAC `00:0f:ce:04:4e:ca`, Kikusui's prefix like the cathode's, and it
answered ping. The cathode supply was still at `.28`. On queezz's word,
`kikusui_hv.yml` was written on the Pi at 20:17 with `host:
10.249.254.20` and `serial: ZJ000100` (mode 600; the Pi's loader read it
back). 4.39.0, deployed at 19:42 that day, was already recording a run by
then, so the supply is first read at the Start after that run.

## A biased target is work

queezz, 2026-12-18, asked whether the HV output should count in the rig's
state and in the idle step-down: "Count it in both". While its telemetry
reads the output **on**, `HV supply` is among the live outputs: the Live
tab's left pill says `outputs live`, `/api/health` says
`outputs live: HV supply`, and a session about to pull refuses (AGENTS.md).
The idle step-down asks the same list, so fast sampling is not slowed while
the target is biased, and comes back to the person's rate when the output
reads on (`ADC sampling back to ...: outputs live: HV supply`).

Only a fresh reading of on counts. The supply is switched off when the
target is not biased, and a switched-off supply is one the LAN cannot see,
so "not known" is nearly always "off" here; counted as work, a rig with
the supply powered down would never step down. The cathode supply is the
other way round, because the plasma-current loop and the filament depend
on it. And it is known only while acquiring, like the cathode's: with
nothing recording, the state cannot say whether the target is biased.

## What it does not do yet

- No HV curve on the charts, and nothing on the folded line.
