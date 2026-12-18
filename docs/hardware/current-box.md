# The current box over LAN

The current box is the LabKeeper family's Hall current logger. queezz built
it from his TC logger and asked for it on 2026-12-09: "I built a curent
logger based on my TC-logger. Need to wire it up on PIHTI, and also in
ControlUnit." The request reached this repository as a letter from the
Kawabata thesis project (`20261209-632ab0c5-3d73e4`). From 4.35.0 the rig
reads the box over the LAN and records it beside each run.

## Why it matters

- **The anode current.** No file records the main anode current today. With
  the head on the anode lead, the box measures it.
- **A check on `Ip`.** `Ip` is the Hall sensor on the pre-anode wire. It
  reads about 0.70 of that supply's panel, for example 1.54 A against 2.2 A
  on 2026-10-05 (see the [channel map](channel-map.md)). With the head on the
  pre-anode lead, the box gives `Ip` a known-current comparison.

Which wire it goes on is queezz's choice at the rig.

## The box

The current head Rev A is documented in `labkeeper-boards`,
`docs/current-head.md`, and its firmware is the `tclogger` build
`currentbox`.

- **What measures.** A LEM HO 6-P Hall transducer, with the measured wire
  through its 8 x 8 mm aperture. Nothing from the plasma circuit lands on the
  board.
- **What converts.** A 24-bit ADS1220 reads the transducer at 20 samples per
  second. The box logs at 0.5 s by default.
- **Turns.** Two turns of the wire are nominal: 3 A is then 6 A-turns, the
  range reaches about 10 A, and the overcurrent output trips at 7.8–9.6 A.
  The firmware's amperes assume two turns. With one turn, each reading is
  doubled; the rig does that when `currentbox.yml` says `turns: 1`.
- **Zero.** The box's zero is zero counts and is not applied on boot. A
  measured baseline can be subtracted later from the `raw` column.
- **Its own record.** The box writes its own SD card, `timestamp,current,raw`,
  whether or not the rig reads it. That file stays the original record.

## How the rig reads it

The box speaks the TC logger's network contract (`tclogger`,
`docs/labkeeper.md`):

- **Discovery.** At each Start of acquisition the rig sends the UDP
  datagram `labkeeper?` to port 4189: twice, to `255.255.255.255` and to
  its own /24's broadcast address, or once, to the address in
  `currentbox.yml` when one is set. It repeats every 30 s until a current
  box answers. Other LabKeeper boxes answer too and are passed over.
- **Readings.** Once a box answers, the rig asks it each second for
  `GET /api/reading?since=<seq>`, the samples after the last one it has.
- **Read only.** The rig never starts a run on the box, sets its interval or
  sets its clock.
- **Address moves.** When the box stops answering, the rig looks for it
  again by discovery. A box whose DHCP lease moved is followed to its new
  address. A second box is never spliced into a run's file.

### Not there, not wired: nothing

When queezz passed the letter on, he asked: "integrate the current box. But
gently. So if it's not running or wired, we don't get noisy errors or empty
columns." So a box that never answers leaves:

- no Log line,
- no file,
- no column in the ADC file,
- no card on the web page,
- no row on the Control dock.

The rig still looks for it quietly, every 30 s while a run records.

A dummy run (`lab controlunit-dummy`) looks for the box too: the box is
only ever read, over HTTP, which any number of readers may do, and that is
how its card is looked at off the rig. On the lab network a dummy run does
find the real box and records it beside dummy ADC rows; `enabled: false`
in that machine's `currentbox.yml` stops it.

### There: one file and four kinds of Log line

The first reading of a run opens `current_<stamp>.csv` beside that run's
`cu_<stamp>.csv`. The Log says:

- `Current box currentbox_68a1 found at 10.249.254.40 (firmware 0.20.0):
  recording current_20261213_150000.csv, 2 turns, anode wire`
- `Current box LOST: ...`, once, after about ten seconds without an answer;
- `Current box BACK after 42 s: ...`, once, when it answers again;
- `Current box restarted: ...`, when its boot changes.

While it reads, the Control dock shows `Ibox` in the free cell after
`Uc` and `Ic`, so its arrival moves nothing on the dock. The web page shows
a **Current box** card right after `Ip`, in the box's own emerald pen, with
an `Ibox` entry on the folded line. The card's tag names the wire while
the box reads. Otherwise the tag says why there is no number: `stale`,
`lost`, `searching`, `stopped`, or the box's own word for a bad sample,
such as `fault`. Once the box has answered, the card stays until the
program restarts, so a box that went quiet is told apart from one that was
never there.

A page opened before the box first answered gains the card at that moment.
Because the card sits after Ip, the cards to its right move over once. It
happens at most once in the program's life, when the hardware first
appears.

## The file

```text
# schema: controlunit-currentbox/v1
# software: ControlUnit 4.35.0
# adc_file: cu_20261213_150000.csv
# box: currentbox_68a1 (Current box, firmware 0.20.0, 10.249.254.40)
# wire: anode
# turns: 2; current_a is the box's own amperes x 2 / turns (its scale assumes 2 turns)
# zero_counts: 0; volts_per_amp: 0.2 (the box's own, at its first reply; raw is its signed ADC count)
# date: this computer's clock, the ADC file's: ...
# status: the box's own word for a sample, or lost, back, restart, gap, scale
# poll_s: 1.0
date,box_seq,box_ms,status,current_a,raw,note
2026-12-13T15:00:01.481612+09:00,5,1797141601482,ok,0.04014,16442,
```

- **`date`** is the Pi's clock, the same clock as the ADC rows. Each sample's
  own box time is moved by the offset between the two clocks, measured at
  the reply that carried it. That is good to a few milliseconds on the LAN,
  and it holds even when the box's own clock was never set.
- **`box_seq` and `box_ms`** are the box's own sample number and clock. They
  match the box's SD file sample for sample.
- **`status`** is the box's own word for a sample: `ok`, `fault` or
  `garbled`. A `fault` sample has no current; nothing is carried over from
  the last one. Rows that are not samples are named in the same column and
  explained in `note`:
  - `lost` and `back`: an outage, one row each;
  - `restart`: the box rebooted, and reading begins again from its first
    sample;
  - `gap`: samples that left the box's memory before they were read (they
    are still on its SD card);
  - `scale`: the box's zero or gain changed.
- **`current_a`** is the box's amperes times 2 over the configured turns.
- **`raw`** is its signed 24-bit count.

Like every file the program writes, it is ASCII.

## Configuration, all optional

`~/.controlunit/currentbox.yml` on the Pi, never in git. With no file the
rig looks for a box by discovery, assuming two turns and an unnamed wire.

```yaml
wire: anode          # where the head is clamped, shown on the card and in the file
turns: 2             # turns of that wire through the aperture (the box assumes 2)
host: 10.249.254.40  # ask this address instead of broadcasting (numeric only)
box: currentbox_68a1 # read this box when several answer
enabled: false       # never look for a box at all
```

The address must be numeric, as the Kikusui's is, so that no name lookup
can hold up a stop. A file with a misspelt key or a wrong value is said once
in the Log at Start. When it is wrong, the rig does not look for a box that
run, and acquisition goes on.

Once the box is wired, write `wire:` and `turns:` here. Also add its wire
and turns to the [channel map](channel-map.md#read-over-the-lan).
