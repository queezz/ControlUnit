"""The plasma-current loop against the discharge of 2026-12-17.

For about 40 of 80 minutes that evening (argon and deuterium, 1.50 A asked
for) Ip sat at 0.72 A, rose to the preanode supply's limit, 2.4 A on the
Hall scale, sat there, and fell back, every 4.6 to 5.5 s. The drive was a
triangle whose slopes were the integral term on those two levels.

The discharge here is the one fitted to that evening's recorded drive and
Ip, open loop, one minute at a time: the drive reaches the discharge after a
dead time and a first-order lag (the filament heating), and Ip follows a
steep logistic of it between the floor and the supply's limit. The fit is
`data/rig/2026-12-17/analysis/fit_plant.py` (git-ignored, beside the data);
it reproduced the four minutes with R^2 0.92 to 0.99, and it never saw the
swing's period. The loop is the reader's own `CathodeLoop`, stepped as the
reader steps it at 0.01 s sampling: on every row, about every 0.052 s.

What this cannot show: the calm half of the evening, whose discharge the
recorded drive never moved enough to fit; a discharge that flips between two
states by itself, which no gains would hold (the students' Manual test at
mid-swing settles that); and lighting from cold.
"""

import collections
import math
import random

import pytest

from controlunit.devices import adc as adc_module
from controlunit.devices.cathode_loop import CathodeLoop

#: The four swinging minutes, the steepest first: dead time L and lag T in
#: seconds, the drive x0 at the curve's middle and its width w in mV, the
#: floor and the supply's limit in A.
FITTED = {
    "18:00": dict(T=1.59, L=0.98, x0=1581.9, w=4.63, lo=0.84, hi=2.39),
    "17:30": dict(T=0.97, L=1.17, x0=1745.5, w=6.49, lo=0.69, hi=2.40),
    "17:40": dict(T=0.97, L=1.09, x0=1698.5, w=7.06, lo=0.73, hi=2.39),
    "18:38": dict(T=0.57, L=1.31, x0=1435.2, w=9.45, lo=0.81, hi=2.38),
}

ROW_S = 0.052                     # the rows' median interval at 0.01 s sampling
STEP_S = 0.01 * 5                 # the loop's sample time there (STEP 5)
SETPOINT = 1.5
GAINS_BEFORE = (30.0, 40.0, 0.0)  # 4.35.0 and before


class Discharge:
    """Drive in, Ip out, one row at a time."""

    def __init__(self, T, L, x0, w, lo, hi, start):
        self.x0, self.w, self.lo, self.hi = x0, w, lo, hi
        self.a = min(ROW_S / T, 1.0)
        self.delay = collections.deque([start] * (int(round(L / ROW_S)) + 1))
        self.x = start

    def step(self, drive):
        self.delay.append(drive)
        self.x += self.a * (self.delay.popleft() - self.x)
        z = max(-60.0, min(60.0, (self.x - self.x0) / self.w))
        return self.lo + (self.hi - self.lo) / (1.0 + math.exp(-z))


def replay(plant, gains=None, slew="reader", seconds=240.0, start_offset=-8.0,
           drift_mv_per_min=0.0, shift=None, gap=None, dip=None, seed=7):
    """Run the loop against `plant` and return (times, drives, currents).

    The loop is engaged at the drive the discharge needs plus
    `start_offset`, as if handed a slightly wrong manual drive. `shift` is
    (time, mV) by which the needed drive jumps; `gap` a (start, end) during
    which the reader does not step (a stalled read); `dip` a (start, end,
    amperes) during which Ip reads that, as through an arc.
    """
    gains = adc_module.PID_GAINS if gains is None else gains
    slew = adc_module.DRIVE_SLEW_MV_PER_S if slew == "reader" else slew
    now = [1000.0]
    loop = CathodeLoop(*gains, setpoint=SETPOINT, limits=adc_module.DRIVE_LIMITS_MV,
                       sample_time=STEP_S, clock=lambda: now[0], slew=slew)
    noise = random.Random(seed)
    start = plant["x0"] + start_offset
    discharge = Discharge(start=start, **plant)
    drive = loop.engage(start, SETPOINT)
    times, drives, currents = [], [], []
    t = 0.0
    while t < seconds:
        t += ROW_S
        now[0] += ROW_S
        discharge.x0 += drift_mv_per_min / 60.0 * ROW_S
        if shift and shift[0] <= t < shift[0] + ROW_S:
            discharge.x0 += shift[1]
        current = discharge.step(drive)
        if dip and dip[0] <= t < dip[1]:
            current = dip[2]
        measured = current + noise.gauss(0.0, 0.01)
        if not (gap and gap[0] <= t < gap[1]):
            drive = loop(measured)
        times.append(t)
        drives.append(drive)
        currents.append(measured)
    return times, drives, currents


def after(times, values, start):
    return [v for t, v in zip(times, values) if t >= start]


def period(times, currents, start):
    """Mean time between upward crossings of the setpoint after `start`."""
    ups = [t for t, a, b in zip(times[1:], currents, currents[1:])
           if t >= start and a < SETPOINT <= b]
    if len(ups) < 3:
        return None
    return (ups[-1] - ups[0]) / (len(ups) - 1)


def settled_after(times, currents, start, band=0.1, hold=5.0):
    """Seconds from `start` until Ip stays within `band` of the setpoint for
    `hold` seconds; None if it never does."""
    run = 0.0
    for t, i in zip(times, currents):
        if t < start:
            continue
        run = run + ROW_S if abs(i - SETPOINT) < band else 0.0
        if run >= hold:
            return t - hold - start
    return None


def sd(values):
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


# MARK: the diagnosis


@pytest.mark.parametrize("state", sorted(FITTED))
def test_the_gains_before_4_36_swing_it_from_floor_to_limit_every_5_s(state):
    """The rig's swing, out of the fitted discharge and the old gains: the
    fit never saw the period, and gives it back."""
    times, drives, currents = replay(FITTED[state], gains=GAINS_BEFORE, slew=None)
    late = after(times, currents, 60.0)
    assert max(late) - min(late) > 1.2
    assert 4.4 < period(times, currents, 60.0) < 6.0   # the rig: 4.6 to 5.5 s
    swing = after(times, drives, 60.0)
    assert 60.0 < max(swing) - min(swing) < 130.0   # the rig's: about 90 mV


# MARK: the reader's gains


@pytest.mark.parametrize("state", sorted(FITTED))
def test_the_reader_s_gains_hold_every_swinging_state_at_the_setpoint(state):
    times, _, currents = replay(FITTED[state])
    late = after(times, currents, 60.0)
    assert max(abs(i - SETPOINT) for i in late) < 0.1
    assert sd(late) < 0.03


def test_and_hold_a_discharge_twice_as_steep_as_the_steepest_fitted():
    steeper = dict(FITTED["18:00"], w=FITTED["18:00"]["w"] / 2)
    times, _, currents = replay(steeper)
    assert max(abs(i - SETPOINT) for i in after(times, currents, 60.0)) < 0.15


def test_they_follow_the_evening_s_drift():
    """18:07 to 18:37 the drive 1.5 A needed fell about 3.5 mV a minute."""
    times, drives, currents = replay(FITTED["18:00"], seconds=660.0, drift_mv_per_min=-3.5)
    late = after(times, currents, 60.0)
    assert abs(sum(late) / len(late) - SETPOINT) < 0.02
    assert max(abs(i - SETPOINT) for i in late) < 0.1
    followed = after(times, drives, 60.0)
    assert followed[0] - followed[-1] == pytest.approx(3.5 * 10, abs=3.0)


@pytest.mark.parametrize("mv, within_s", [(+20.0, 15.0), (-20.0, 15.0), (+50.0, 30.0)])
def test_they_recover_when_the_discharge_moves(mv, within_s):
    """The discharge needs a different drive at once (a change of state)."""
    times, _, currents = replay(FITTED["18:00"], shift=(60.0, mv))
    assert settled_after(times, currents, 60.0) < within_s


def test_the_arc_of_18_17_42_moves_the_drive_a_few_mv():
    """One missed read (0.66 s), then 0.37 A for 0.75 s. In the calmer state
    the gains before 4.36.0 could hold (half as steep as 18:00), they moved
    the drive by about 100 mV and Ip went between the floor and the limit;
    the rig's took about 15 s to settle."""
    calm = dict(FITTED["18:00"], w=FITTED["18:00"]["w"] * 2)
    arc = dict(gap=(60.0, 60.66), dip=(60.66, 61.41, 0.37), start_offset=0.0)

    times, drives, currents = replay(calm, **arc)
    before = after(times, drives, 0.0)[int(59.0 / ROW_S)]
    assert max(abs(d - before) for d in after(times, drives, 60.0)) < 10.0
    assert settled_after(times, currents, 61.41) < 10.0

    times, drives, _ = replay(calm, gains=GAINS_BEFORE, slew=None, **arc)
    before = after(times, drives, 0.0)[int(59.0 / ROW_S)]
    assert max(abs(d - before) for d in after(times, drives, 60.0)) > 50.0


# MARK: the slower sampling choices (2026-12-18)
#
# The loop's sample time is the sampling times STEP, and the reader steps it
# once a row: 0.3 s at 0.1 s sampling, 1 s at 1 s, where each row is also the
# mean of five conversions 0.2 s apart. A row that comes a few milliseconds
# early leaves the step to the next one, so the read time's jitter is
# replayed too. The discharge runs on its own 0.01 s clock.

FINE_S = 0.01


def replay_at(plant, sampling, seconds=240.0, start_offset=-8.0, gap=None, dip=None, seed=7):
    """Like `replay`, at `sampling` seconds. Returns (times, true Ip, drives)
    on the discharge's own clock: a 1 s mean would hide a swing."""
    from types import SimpleNamespace

    from controlunit.devices.adc import AVERAGE_FROM_SECONDS, INNER_SECONDS
    from controlunit.devices.device import DeviceThread

    reader = SimpleNamespace()
    DeviceThread.set_sampling_time(reader, sampling)
    rng = random.Random(seed)
    rows, due, start = [], 1.0, 1.0
    while due < seconds:
        due += sampling
        if sampling >= AVERAGE_FROM_SECONDS:
            n = int(round(sampling / INNER_SECONDS))
            call = due + rng.uniform(0.001, 0.005)
            rows.append((call, [start + j * INNER_SECONDS + 0.02 for j in range(n)]))
            start = call
        else:
            read = min(max(rng.gauss(0.039, 0.008), 0.025), 0.085)
            rows.append((due + read + 0.002, [due + read / 2]))
    events = sorted([(c, 0) for _, convs in rows for c in convs] + [(call, 1) for call, _ in rows])

    now = [1.0]
    loop = CathodeLoop(*adc_module.PID_GAINS, setpoint=SETPOINT,
                       limits=adc_module.DRIVE_LIMITS_MV,
                       sample_time=reader.sampling_time * reader.STEP,
                       clock=lambda: now[0], slew=adc_module.DRIVE_SLEW_MV_PER_S)
    x0, w, lo, hi = plant["x0"], plant["w"], plant["lo"], plant["hi"]
    x = x0 + start_offset
    delay = collections.deque([x] * (int(round(plant["L"] / FINE_S)) + 1))
    a = min(FINE_S / plant["T"], 1.0)
    drive = loop.engage(x, SETPOINT)
    times, currents, drives, readings = [], [], [], []
    k, t = 0, 0.0
    while t < seconds:
        t += FINE_S
        delay.append(drive)
        x += a * (delay.popleft() - x)
        current = lo + (hi - lo) / (1.0 + math.exp(-max(-60.0, min(60.0, (x - x0) / w))))
        while k < len(events) and events[k][0] < t:
            when, kind = events[k]
            k += 1
            if gap and gap[0] <= when < gap[1]:
                continue
            if kind == 0:
                seen = dip[2] if dip and dip[0] <= when < dip[1] else current
                readings.append(seen + rng.gauss(0.0, 0.01))
            elif readings:
                now[0] = when
                drive = loop(sum(readings) / len(readings))
                readings = []
        times.append(t)
        currents.append(current)
        drives.append(drive)
    return times, currents, drives


def settled_fine(times, currents, start, band=0.1, hold=5.0):
    run = 0.0
    for t, i in zip(times, currents):
        if t >= start:
            run = run + FINE_S if abs(i - SETPOINT) < band else 0.0
            if run >= hold:
                return t - hold - start
    return None


@pytest.mark.parametrize("sampling", [0.1, 1.0])
@pytest.mark.parametrize("state", sorted(FITTED))
def test_the_reader_s_gains_hold_every_state_at_0_1_s_and_1_s_sampling(state, sampling):
    times, currents, _ = replay_at(FITTED[state], sampling)
    late = after(times, currents, 60.0)
    assert max(abs(i - SETPOINT) for i in late) < 0.05
    assert sd(late) < 0.02


def test_at_1_s_the_margin_is_thin_and_at_0_1_s_it_is_not():
    """A discharge twice as steep as 18:00's still holds at 0.1 s, as at
    0.01 s; at 1 s it swings. The reason plasma runs belong at 0.1 s or
    faster, and the case for a loop on its own clock (directions)."""
    steeper = dict(FITTED["18:00"], w=FITTED["18:00"]["w"] / 2)
    times, currents, _ = replay_at(steeper, 0.1)
    assert max(abs(i - SETPOINT) for i in after(times, currents, 60.0)) < 0.15
    times, currents, _ = replay_at(steeper, 1.0)
    late = after(times, currents, 60.0)
    assert max(late) - min(late) > 1.0


@pytest.mark.parametrize("sampling, within_s", [(0.1, 8.0), (1.0, 15.0)])
def test_the_arc_of_18_17_42_at_the_slower_sampling_choices(sampling, within_s):
    calm = dict(FITTED["18:00"], w=FITTED["18:00"]["w"] * 2)
    times, currents, drives = replay_at(
        calm, sampling, seconds=150.0, start_offset=0.0,
        gap=(60.0, 60.66), dip=(60.66, 61.41, 0.37),
    )
    before = [d for t, d in zip(times, drives) if t < 60.0][-1]
    assert max(abs(d - before) for d in after(times, drives, 60.0)) < 10.0
    assert settled_fine(times, currents, 61.41) < within_s
