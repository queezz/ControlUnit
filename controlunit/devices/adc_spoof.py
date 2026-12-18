"""
One half of the ADC board held below its ground: the ADC is spoofed.

The board (Y2C AIO-32/0RA-IRC) is two 16-way multiplexers into one ADS1115:
inputs 0-15 into AIN0, inputs 16-31 into AIN1, each input scaled by 10/49
on its way to the chip. An input driven more than about 0.3 V below the
board's ground (about 1.5 V below in the rig's own volts) turns the
protection on its half on, and every channel on that half reads wrong
together, pulled to about -0.3 V at the chip whichever is selected; the
other half reads a few tens of millivolts low (TI's ADS1115 datasheet warns
of it). It has happened twice: on 2026-10-07 for six seconds, an ion gauge
controller switched off, and on 2026-12-15 for seventeen minutes, a loose
Bd plug (see the PIHTI Log's "ADC upper half clamped by the Bd line").

The hardware safeguard is a series resistor on each input of that half,
with Schottky clamps if needed; it is the owner's. Until it is fitted the
reader recognises the signature and says so, pointing at what to check
first (queezz, 2026-12-18): "Known issue for that baratron, and when cold
or otherwise offset, it can give voltages bad for ADC. Needs a hardware
safeguard. But software can detect that issue, all of ADC jumps and cries.
We need to suggest then to look at Bd first, Bu second and hint that they
may have drifted (cold or something) and ADC is spoofed".

Nothing here changes a reading, a row or an output: it only speaks.
"""

import collections
import datetime
import math
import time

#: Volts at the ADS1115's pin per volt at the board's input (its 49/10).
PIN_PER_VOLT = 10.0 / 49.0

#: A channel is below ground when its pin is lower than this. A healthy
#: channel on this rig never reads below -0.03 V at the pin (Bd's lowest,
#: -0.10 V at the input); a spoofed half reads -0.30 to -0.33 V, and the
#: six-second event of 2026-10-07 put its bystanders at -0.135 V.
BELOW_PIN_V = -0.1

#: Channels of one half below ground in the same scan. One channel low on
#: its own is its own signal (MFC1 read -1.17 V alone on 2026-12-15 18:19);
#: a half with fewer channels than this is not watched.
AT_ONCE = 3

#: The signature must be seen in this many scans within `CONFIRM_SECONDS`
#: before the Log says anything, so one disturbed scan says nothing.
CONFIRM_SCANS = 3
CONFIRM_SECONDS = 5.0

#: How long without the signature before the half is called clear. The
#: 2026-12-15 clamp flickered from scan to scan and let go for up to 31 s
#: at its end (17:20:43 to its last burst at 17:21:14); 30 s called it
#: clear and then spoofed again a second later, when replayed over the file.
CLEAR_SECONDS = 60.0

#: How often the Log repeats itself while a half stays spoofed.
REMIND_SECONDS = 60.0


def channel_half(channel):
    """Which multiplexer an input sits behind: "0-15", "16-31", or None
    for a number that is not one of the board's single-ended inputs."""
    try:
        number = int(channel)
    except (TypeError, ValueError):
        return None
    if 0 <= number < 16:
        return "0-15"
    if 16 <= number < 32:
        return "16-31"
    return None


def spoof_suspects(config, names):
    """The channels to check first on a half holding `names`, in order.

    `ADC Spoof Suspects` in the settings, those of them on this half; a
    settings file without the key (a rig's own older copy) falls back to the
    half's Baratrons, the smallest full scale first, which is Bd then Bu.
    """
    listed = config.get("ADC Spoof Suspects")
    if isinstance(listed, (list, tuple)):
        return [name for name in listed if name in names]
    channels = config.get("Adc Channel Properties", {})
    baratrons = [
        name for name in names
        if getattr(channels.get(name), "conversion_id", None) == "Baratron"
    ]
    return sorted(
        baratrons,
        key=lambda name: float(getattr(channels[name], "full_scale", None) or math.inf),
    )


def _duration(seconds):
    if seconds < 120:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.0f} min"


def _and(names):
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


class _Half:
    def __init__(self, label, names, suspects, gauges):
        self.label = label
        self.names = names
        self.suspects = suspects
        self.gauges = gauges
        self.seen = collections.deque()
        self.first = None  # (monotonic, wall) of the first scan of an episode
        self.last = None   # (monotonic, wall) of the latest scan with it
        self.spoofed = False
        self.reminded = None


class SpoofWatch:
    """Watches every scan for a half of the board held below its ground.

    `observe` returns the Log lines a scan calls for, usually none; the
    reader emits them. It keeps no callback into the reader on purpose: a
    bound signal held here would tie the reader's QObject into a reference
    cycle, freed only by Python's cycle collector, on whatever thread runs
    it next (a LAN recorder's, the web server's), which Qt does not survive.
    `clock` is monotonic seconds; `wall` gives the datetime a Log line
    names. Both are injectable for tests.
    """

    def __init__(self, config, clock=time.monotonic, wall=datetime.datetime.now):
        self._clock = clock
        self._wall = wall
        channels = config["Adc Channel Properties"]
        gauges = set(config.get("Ion Gauges", []))
        by_half = collections.OrderedDict()
        for name in config["ADC Signal Names"]:
            half = channel_half(channels[name].channel)
            if half is not None:
                by_half.setdefault(half, []).append(name)
        self._halves = [
            _Half(label, names, spoof_suspects(config, names),
                  [name for name in names if name in gauges])
            for label, names in by_half.items()
            if len(names) >= AT_ONCE
        ]

    def observe(self, voltages):
        """One scan's raw voltages, by channel name; returns the Log lines
        it calls for, in order."""
        self._lines = []
        now = self._clock()
        for half in self._halves:
            below = 0
            for name in half.names:
                value = voltages.get(name)
                if value is not None and math.isfinite(value) and value * PIN_PER_VOLT < BELOW_PIN_V:
                    below += 1
            if below >= AT_ONCE:
                self._signature(half, now)
            else:
                self._quiet(half, now)
        return self._lines

    def _signature(self, half, now):
        stamp = (now, self._wall())
        if half.first is None:
            half.first = stamp
        half.last = stamp
        half.seen.append(now)
        while half.seen and now - half.seen[0] > CONFIRM_SECONDS:
            half.seen.popleft()
        if not half.spoofed:
            if len(half.seen) >= CONFIRM_SCANS:
                half.spoofed = True
                half.reminded = now
                self._lines.append(self._onset(half))
        elif now - half.reminded >= REMIND_SECONDS:
            half.reminded = now
            self._lines.append(
                f"ADC still spoofed on inputs {half.label} after"
                f" {_duration(now - half.first[0])}; {self._look(half)}"
            )

    def _quiet(self, half, now):
        if half.last is None or now - half.last[0] < CLEAR_SECONDS:
            if half.last is not None and not half.spoofed and now - half.last[0] > CONFIRM_SECONDS:
                self._forget(half)
            return
        if half.spoofed:
            self._lines.append(
                f"<font color='#1cad47'>ADC no longer spoofed</font> on inputs"
                f" {half.label}: {_and(half.names)} read wrong from"
                f" {half.first[1]:%H:%M:%S} to {half.last[1]:%H:%M:%S}"
                f" ({_duration(half.last[0] - half.first[0])}), and the other"
                " half a little low"
            )
        self._forget(half)

    @staticmethod
    def _forget(half):
        half.seen.clear()
        half.first = half.last = half.reminded = None
        half.spoofed = False

    def _look(self, half):
        if half.suspects:
            order = half.suspects[0]
            if len(half.suspects) > 1:
                order += " first, then " + _and(half.suspects[1:])
            return f"look at {order}"
        return f"look at what is plugged into inputs {half.label}"

    def _onset(self, half):
        line = (
            f"<font color='red'>ADC spoofed</font>: one of inputs {half.label}"
            " is driven below the board's ground and drags"
            f" {_and(half.names)} down with it; their readings are wrong until"
            " this clears, and the other half reads a little low. "
        )
        look = self._look(half)
        line += look[0].upper() + look[1:]
        if half.suspects:
            line += (
                ": a Baratron that has drifted or is cold can put out a voltage"
                " the ADC cannot take"
            )
        if half.gauges:
            line += (
                f". An ion gauge controller switched off ({_and(half.gauges)})"
                " does it for a few seconds"
            )
        return line
