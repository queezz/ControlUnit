"""Fast sampling stepped down on an idle rig, and back the moment work starts.

queezz, 2026-12-18, after the rig recorded 0.01 s for 72 hours: "1GB of
mostly useless data! Ah, the busy students...", and of a slower rate during
work: "1s during work is bad..". The decision is `IdleSampling`'s; what the
rig is doing is the main thread's to read (`MainApp._idle_busy`), and is
given here as words.
"""

import pytest

from controlunit import idle_sampling
from controlunit.idle_sampling import IdleSampling


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def guard(chosen=0.01):
    clock = Clock()
    g = IdleSampling(clock=clock)
    g.chose(chosen)
    return g, clock


def wait(g, clock, seconds, busy="", every=1.0):
    """Look at the rig every `every` seconds for `seconds`; what was said."""
    said = []
    t = 0.0
    while t < seconds:
        clock.now += every
        t += every
        result = g.observe(busy)
        if result is not None:
            said.append(result)
    return said


def test_the_constants_are_the_ones_asked_for():
    assert idle_sampling.IDLE_AFTER_S == 30 * 60
    assert idle_sampling.IDLE_SAMPLING_S == 10.0     # the rig's overnight rate
    assert idle_sampling.STEP_DOWN_BELOW_S == 1.0


@pytest.mark.parametrize("chosen", [0.01, 0.1])
def test_a_fast_rate_steps_down_after_half_an_hour_idle_and_only_once(chosen):
    g, clock = guard(chosen)
    assert wait(g, clock, 29 * 60) == []
    assert wait(g, clock, 2 * 60) == [("slow", 10.0)]
    assert g.slowed
    assert wait(g, clock, 3600) == []


@pytest.mark.parametrize("chosen", [1.0, 10.0])
def test_one_second_and_ten_are_never_touched(chosen):
    g, clock = guard(chosen)
    assert wait(g, clock, 5 * 3600) == []
    assert not g.slowed


@pytest.mark.parametrize("busy", [
    "the cathode supply's output is on",
    "the cathode supply's output cannot be seen",   # telemetry lost or stale
    "outputs live: gas flow H2",
    "the plasma is lit (Ip 1.50 A)",
    "Ip is not being read",
])
def test_nothing_is_stepped_down_while_anything_is_worked_or_not_known(busy):
    g, clock = guard()
    assert wait(g, clock, 5 * 3600, busy=busy) == []
    assert not g.slowed


def test_a_break_in_the_idle_starts_the_half_hour_again():
    g, clock = guard()
    assert wait(g, clock, 25 * 60) == []
    assert wait(g, clock, 1, busy="the cathode supply's output is on") == []
    assert wait(g, clock, 25 * 60) == []
    assert wait(g, clock, 6 * 60) == [("slow", 10.0)]


def test_a_person_choosing_a_rate_starts_the_half_hour_again():
    g, clock = guard()
    wait(g, clock, 25 * 60)
    g.chose(0.1)
    assert wait(g, clock, 25 * 60) == []
    assert wait(g, clock, 6 * 60) == [("slow", 10.0)]


@pytest.mark.parametrize("busy", [
    "the cathode supply's output is on",
    "the plasma is lit (Ip 0.80 A)",
    "the cathode supply's output cannot be seen",
])
def test_the_first_sign_of_work_puts_back_the_person_s_rate(busy):
    g, clock = guard(0.01)
    wait(g, clock, 31 * 60)
    assert g.slowed
    assert wait(g, clock, 1, busy=busy) == [("back", 0.01, busy)]
    assert not g.slowed
    assert wait(g, clock, 60, busy=busy) == []
    # Idle again: another half hour before it steps down again.
    assert wait(g, clock, 29 * 60) == []
    assert wait(g, clock, 2 * 60) == [("slow", 10.0)]


def test_a_person_s_choice_while_stepped_down_is_theirs():
    g, clock = guard(0.01)
    wait(g, clock, 31 * 60)
    g.chose(10.0)
    assert not g.slowed
    assert wait(g, clock, 1, busy="the cathode supply's output is on") == []
    assert g.chosen == 10.0


def test_the_next_start_remembers_the_person_s_rate_not_the_step_down():
    g, clock = guard(0.01)
    assert g.remembered(0.01) == 0.01
    wait(g, clock, 31 * 60)
    assert g.remembered(10.0) == 0.01


def test_a_stop_while_stepped_down_gives_the_person_s_rate_back():
    g, clock = guard(0.1)
    assert g.stopped() is None
    g.chose(0.1)
    wait(g, clock, 31 * 60)
    assert g.stopped() == 0.1
    assert not g.slowed
    assert g.idle_for() is None


def test_nothing_happens_before_the_first_run():
    g = IdleSampling(clock=Clock())
    assert g.observe("") is None
    assert g.observe("the cathode supply's output is on") is None
