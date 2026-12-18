"""Step fast sampling down on an idle rig, and back the moment work starts.

After the plasma run of 2026-12-17 the rig went on recording at 0.01 s for
72 hours, nearly a gigabyte (queezz, 2026-12-18: "1GB of mostly useless
data! Ah, the busy students..."). When a slower rate after a while was
proposed he answered "1s during work is bad..": the plasma-current loop
steps once a row, so the rate during work is the loop's, and it is the
operator's to choose. So the rate is changed only while nothing at all is
being worked, and given back as soon as anything is:

- idle is the cathode supply's own output read *off* by fresh telemetry, no
  output holding anything (gas, the cathode drive, the PID, and from 4.38.0
  the HV supply's output read *on*), and Ip read and not above the current
  that calls a discharge lit. The HV supply counts only when read on: a
  switched-off supply is out of the LAN's sight, so its "not known" is
  not work (queezz, 2026-12-18: "Count it in both");
- anything not known counts as work: telemetry lost or stale, a reader that
  stopped delivering, Ip not read. Nothing is slowed on missing data;
- after `IDLE_AFTER_S` of that without a break, a rate faster than
  `STEP_DOWN_BELOW_S` steps down to `IDLE_SAMPLING_S`, the rig's overnight
  rate; 1 s and 10 s are left as they are;
- the first sign of work puts back the rate a person last chose.

The idle time counts from the last of those to become true, and starts again
whenever a person chooses a rate (Set, a browser, or Start). This class only
decides; the main thread reads the rig and applies the rate, so the screen's
combo always shows the rate the reader runs at.
"""

import time

#: How long the rig must sit idle, without a break, before a fast rate is
#: stepped down (suggested by the session of 2026-12-18; not yet queezz's).
IDLE_AFTER_S = 30 * 60.0

#: The rate an idle rig is stepped down to: the rig's overnight rate
#: (queezz, 2026-09-04: sampling at 0.1 Hz is deliberate for long overnight
#: runs; 2026-09-15: "set the sampling to slow 10s for overnights if I
#: forget").
IDLE_SAMPLING_S = 10.0

#: Only a rate faster than this is stepped down. At 0.01 s the rig writes
#: about 330 MB a day, at 1 s about 45 MB (2026-12-17 and 12-18).
STEP_DOWN_BELOW_S = 1.0


class IdleSampling:
    """Whether to step the rate down, or back, given what the rig is doing."""

    def __init__(self, idle_after=IDLE_AFTER_S, slow=IDLE_SAMPLING_S,
                 below=STEP_DOWN_BELOW_S, clock=time.monotonic):
        self.idle_after = float(idle_after)
        self.slow = float(slow)
        self.below = float(below)
        self._clock = clock
        #: The rate a person last chose; None before the first run.
        self.chosen = None
        #: True while the rate in force is this class's, not the person's.
        self.slowed = False
        self._idle_since = None

    def chose(self, seconds):
        """A person chose `seconds`: Set, a browser, or the rate a Start
        took from the screen. It is the rate to come back to, it is in force
        from now, and the idle time starts again."""
        self.chosen = float(seconds)
        self.slowed = False
        self._idle_since = None

    def remembered(self, in_force):
        """The rate the next program start should put back: the person's,
        never this class's."""
        return self.chosen if self.slowed else in_force

    def stopped(self):
        """The run ended. Returns the person's rate if it had been stepped
        down (the screen shows it again for the next Start), else None."""
        was = self.chosen if self.slowed else None
        self.slowed = False
        self._idle_since = None
        return was

    def idle_for(self):
        """Seconds the rig has been idle without a break, or None."""
        if self._idle_since is None:
            return None
        return max(0.0, self._clock() - self._idle_since)

    def observe(self, busy):
        """One look at the rig. `busy` is why it is not idle, in a few
        words, or "" when it is.

        Returns ("slow", seconds) once, when an idle rig steps down;
        ("back", seconds, busy) once, when work starts again on a rig that
        was stepped down; otherwise None.
        """
        if busy:
            self._idle_since = None
            if self.slowed:
                self.slowed = False
                return ("back", self.chosen, busy)
            return None
        if self.slowed or self.chosen is None:
            return None
        now = self._clock()
        if self._idle_since is None:
            self._idle_since = now
            return None
        if self.chosen >= self.below:
            return None
        if now - self._idle_since >= self.idle_after:
            self.slowed = True
            return ("slow", self.slow)
        return None
