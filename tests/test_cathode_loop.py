"""The plasma-current loop takes over from the drive the cathode holds.

The three engagements of 2026-10-02 are the cases. The old loop started
each one at 1000 mV plus forty times the error times the seconds since
anybody last touched it: 1728, 1759 and 1000 mV, none of them the 1790 mV
or the nothing the cathode actually held, and the third put the plasma out.
The same arithmetic gave 5500 mV on 2026-09-14 after a long manual stretch.
"""

import pytest

from controlunit.devices import adc as adc_module
from controlunit.devices.cathode_loop import CathodeLoop
from test_adc_average import qt_app, home, worker  # noqa: F401 -- shared fixtures

#: The reader's own gains and slew, so a test says what the loop does with
#: whatever they are, not with the numbers of the day it was written.
KP, KI, _ = adc_module.PID_GAINS
SLEW = adc_module.DRIVE_SLEW_MV_PER_S


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def loop(clock, setpoint):
    return CathodeLoop(30, 40, 0, setpoint=setpoint, sample_time=0.3, clock=clock)


# MARK: the loop alone


@pytest.mark.parametrize(
    "held, measured, setpoint",
    [
        (1790.0, 0.53, 0.70),   # 17:26:02: started at 1728 mV, sag to 0.30 A
        (1790.0, 0.71, 0.50),   # 17:47:58: started at 1000 mV, plasma out
        (1800.0, 0.50, 0.50),   # already where it is asked to be
    ],
)
def test_the_first_command_is_the_drive_already_held(held, measured, setpoint):
    clock = Clock()
    pid = loop(clock, setpoint)
    clock.advance(600)                      # ten manual minutes before engaging
    pid.engage(held, measured)
    clock.advance(0.1)                      # the next sample
    first = pid(measured)
    assert first == pytest.approx(held, abs=1.0)


def test_the_loop_moves_at_the_integrals_pace_after_taking_over():
    clock = Clock()
    pid = loop(clock, 0.70)
    pid.engage(1790.0, 0.53)
    commands = []
    for _ in range(10):                     # ten steps, a little over 0.3 s each
        clock.advance(0.31)
        commands.append(pid(0.53))
    # 40 mV per ampere-second on 0.17 A of error: 6.8 mV a second, no jump.
    assert commands[0] == pytest.approx(1790.0 + 40 * 0.17 * 0.31, abs=0.01)
    assert commands[-1] == pytest.approx(1790.0 + 40 * 0.17 * 3.1, abs=0.01)
    steps = [b - a for a, b in zip(commands, commands[1:])]
    assert max(steps) < 2.5


def test_between_sample_times_the_last_command_is_repeated():
    clock = Clock()
    pid = loop(clock, 0.5)
    pid.engage(1700.0, 0.4)
    clock.advance(0.3)
    first = pid(0.4)
    clock.advance(0.1)
    assert pid(0.1) == first                # too soon: not a new step


def test_the_integral_stops_at_the_limits_and_comes_back_at_once():
    clock = Clock()
    pid = loop(clock, 0.5)
    pid.engage(4990.0, -0.1)
    for _ in range(100):                    # thirty seconds of unreachable setpoint
        clock.advance(0.3)
        assert pid(-0.1) <= 5000.0
    clock.advance(0.3)
    assert pid(1.0) < 5000.0                # the first step with the error reversed


# MARK: the slew
#
# 2026-12-17 at 18:17:42: one missed read, then an arc held Ip at 0.4 A for
# under a second, and the loop answered with 61 mV in a single step. The
# discharge went to the preanode supply's limit and back for twenty
# seconds. A regulating step now moves the drive by no more than the slew.


def slewed(clock, setpoint=1.5, slew=5.0, sample_time=0.04):
    """The rig's loop at 0.01 s sampling, which steps on every ~0.05 s row."""
    return CathodeLoop(10, 5, 0, setpoint=setpoint, sample_time=sample_time,
                       clock=clock, slew=slew)


def test_a_slewed_loop_moves_the_drive_no_faster_than_its_slew():
    clock = Clock()
    pid = slewed(clock)
    pid.engage(2000.0, 1.5)
    commands = [2000.0]
    for _ in range(40):                     # two seconds of half the setpoint
        clock.advance(0.05)
        commands.append(pid(0.75))
    steps = [b - a for a, b in zip(commands, commands[1:])]
    assert max(steps) <= 5.0 * 0.05 + 1e-9
    # The proportional kick (7.5 mV) is slewed out first, at the slew's
    # whole pace; the integral then carries on at its own (3.75 mV/s).
    assert commands[30] == pytest.approx(2000.0 + 5.0 * 1.5, abs=1e-6)
    assert commands[-1] == pytest.approx(2007.5 + 3.75 * 0.5, abs=0.1)


def test_held_back_the_drive_moves_at_the_slew_not_slower():
    """An integral faster than the slew (5 mV/A s on 1.2 A is 6 mV/s) still
    moves the drive at the whole slew, and the integral follows the drive
    rather than running ahead of it."""
    clock = Clock()
    pid = slewed(clock)
    pid.engage(2000.0, 0.3)
    for _ in range(200):                    # ten seconds
        clock.advance(0.05)
        last = pid(0.3)
    assert last == pytest.approx(2000.0 + 5.0 * 10.0, abs=1e-6)
    clock.advance(0.05)                     # the setpoint reached at once:
    assert pid(1.5) <= last                 # nothing piled up behind the slew


def test_an_arc_the_slew_held_back_leaves_the_drive_where_it_was():
    """The arc's proportional kick is not wound into the integral, and once
    it has passed it does not come back as a kick the other way."""
    clock = Clock()
    pid = slewed(clock)
    pid.engage(2000.0, 1.5)
    for _ in range(20):
        clock.advance(0.05)
        pid(1.5)
    commands = []
    for _ in range(15):                     # 0.75 s at 0.37 A
        clock.advance(0.05)
        commands.append(pid(0.37))
    assert max(commands) - 2000.0 <= 5.0 * 0.75 + 1e-9
    for _ in range(200):                    # the discharge back where it was
        clock.advance(0.05)
        commands.append(pid(1.5))
    assert commands[-1] == pytest.approx(2000.0, abs=1e-6)
    assert min(commands) >= 2000.0 - 1e-9


def test_after_a_stalled_read_one_step_moves_a_second_of_slew_at_most():
    """The reader retries a failed bus for as long as it is down, and the
    loop's next step sees the whole gap. It moves the drive by a second's
    slew, never by the gap's."""
    clock = Clock()
    pid = slewed(clock)
    pid.engage(2000.0, 1.5)
    clock.advance(30.0)
    assert pid(0.5) == pytest.approx(2000.0 + 5.0 * 1.0)


def test_a_slow_sample_time_is_slewed_over_the_whole_step():
    """At 10 s sampling the loop steps every 10 s: its slew is a step's,
    not a second's."""
    clock = Clock()
    pid = slewed(clock, sample_time=10.0)
    pid.engage(2000.0, 1.5)
    clock.advance(10.0)
    assert pid(1.0) == pytest.approx(2000.0 + 10 * 0.5 + 5 * 0.5 * 10.0)
    clock.advance(10.0)
    assert pid(0.0) == pytest.approx(2030.0 + 5.0 * 10.0)


# MARK: the reader that holds it


def hold(worker, current, supply=5.0):
    """Give the reader one scan in which the Hall sensor reads `current`."""
    ratio = worker.adc_channels["Ip"].zero_ratio
    values = dict.fromkeys(worker.adc_signals_columns, 0.1)
    values.update(Ip=supply * (ratio + current / 25), Vhall=supply)
    worker.hold_voltages(values)


@pytest.fixture
def driven(worker):
    clock = Clock()
    worker._pid_clock = clock
    worker.prep_pid()
    worker.commands = []
    worker.messages = []
    worker.send_control_voltage.connect(worker.commands.append)
    worker.send_message.connect(worker.messages.append)
    return worker, clock


def test_engaging_from_a_manual_drive_starts_from_that_drive(driven):
    worker, clock = driven
    worker.set_manual_drive.emit(1790.0)
    assert worker.commands == []            # telling the reader moves no DAC
    clock.advance(105)                      # the manual stretch of 17:24 to 17:26
    hold(worker, 0.53)
    worker.set_plasma_current.emit(0.70)
    clock.advance(0.1)
    worker.plasma_current_control()
    assert worker.commands[-1] == pytest.approx(1790.0, abs=1.0)
    assert "engaged at 1790 mV (the drive already held)" in worker.messages[-1]


def test_engaging_above_the_setpoint_does_not_drop_the_drive(driven):
    """17:47:58: 0.71 A held by hand, 0.50 A asked for, 1000 mV sent."""
    worker, clock = driven
    worker.set_manual_drive.emit(1790.0)
    clock.advance(20)
    hold(worker, 0.71)
    worker.set_plasma_current.emit(0.50)
    seen = []
    for _ in range(10):
        clock.advance(0.3)
        worker.plasma_current_control()
        seen.append(worker.commands[-1])
    assert seen[0] == pytest.approx(1790.0, abs=3.0)
    assert min(seen) > 1760.0               # down at 8 mV a second, not to 1000


def test_engaging_with_the_cathode_off_is_a_cold_start(driven):
    worker, clock = driven
    worker.set_plasma_current.emit(0)       # PID off: the drive goes to zero
    assert worker.commands == [0]
    clock.advance(31)
    hold(worker, 0.0)
    worker.set_plasma_current.emit(0.50)
    clock.advance(0.1)
    worker.plasma_current_control()
    assert worker.commands[-1] == pytest.approx(adc_module.COLD_START_MV, abs=3.0)
    assert any("a cold start" in line for line in worker.messages)


def test_changing_the_setpoint_of_a_running_loop_does_not_restart_it(driven):
    worker, clock = driven
    worker.set_manual_drive.emit(1800.0)
    hold(worker, 0.70)
    worker.set_plasma_current.emit(0.70)
    engaged = worker.pid
    for _ in range(5):
        clock.advance(0.3)
        worker.plasma_current_control()
    worker.set_plasma_current.emit(0.60)
    assert worker.pid is engaged
    assert worker.pid.setpoint == pytest.approx(0.60)
    assert sum("engaged" in line for line in worker.messages) == 1


def test_the_row_records_the_manual_drive(driven):
    worker, _ = driven
    hold(worker, 0.5)
    worker.set_manual_drive.emit(1800.0)
    worker.put_new_data_in_dataframe()
    assert worker.adc_values.iloc[-1]["PresetV_cathode"] == 1800.0
    worker.set_plasma_current.emit(0)       # drive off
    worker.put_new_data_in_dataframe()
    assert worker.adc_values.iloc[-1]["PresetV_cathode"] == 0


def test_the_zero_is_subtracted_before_the_loop_sees_the_current(driven):
    worker, clock = driven
    worker.set_zero("Ip", -0.1)
    worker.set_manual_drive.emit(1790.0)
    hold(worker, 0.40)                      # reads 0.40, is 0.50 above its zero
    worker.set_plasma_current.emit(0.50)
    for _ in range(10):
        clock.advance(0.3)
        worker.plasma_current_control()
    assert worker.commands[-1] == pytest.approx(1790.0, abs=0.5)   # no error to chase


def test_the_loop_follows_a_sampling_change(driven):
    worker, _ = driven
    worker.set_sampling_time(1.0)
    assert worker.pid.sample_time == pytest.approx(1.0 * worker.STEP)
    worker.set_sampling_time(0.1)
    assert worker.pid.sample_time == pytest.approx(0.1 * worker.STEP)



# MARK: with no discharge to regulate
#
# queezz, 2026-10-02, on whether the loop should light a cold plasma at all:
# "Since PID could light a cold plasma, that means we should try and improve
# it." The one clean cold start of that day walked up from 1000 mV at
# 24 mV/s and lit without overshoot, but only because the setpoint happened
# to be 0.5 A: the walk's pace was the integral of an error that says
# nothing while the source is unlit, and nothing stopped it.


def cold(worker, clock, setpoint):
    worker.set_plasma_current.emit(0)
    hold(worker, 0.0)
    worker.set_plasma_current.emit(setpoint)


def run(worker, clock, seconds, current):
    for _ in range(int(round(seconds / 0.31))):
        clock.advance(0.31)
        hold(worker, current)
        worker.plasma_current_control()
    return worker.commands[-1]


@pytest.mark.parametrize("setpoint", [0.3, 0.5, 1.5])
def test_an_unlit_loop_walks_up_at_one_pace_whatever_the_setpoint(driven, setpoint):
    worker, clock = driven
    cold(worker, clock, setpoint)
    after = run(worker, clock, 10.0, 0.0)
    walked = 0.31 * int(round(10.0 / 0.31))
    assert after == pytest.approx(adc_module.COLD_START_MV + 25.0 * walked, abs=1.0)
    assert sum("walking the drive up at 25 mV/s" in line for line in worker.messages) == 1


def test_an_unlit_loop_stops_at_the_ceiling_and_says_so_once(driven):
    worker, clock = driven
    cold(worker, clock, 0.5)
    run(worker, clock, 120.0, 0.0)             # far longer than the walk takes
    assert max(worker.commands) == adc_module.UNLIT_CEILING_MV
    assert worker.commands[-1] == adc_module.UNLIT_CEILING_MV
    assert sum("no discharge at the 1900 mV ceiling" in line for line in worker.messages) == 1


def test_when_the_plasma_lights_the_loop_carries_on_from_where_the_walk_was(driven):
    worker, clock = driven
    cold(worker, clock, 0.5)
    walked_to = run(worker, clock, 26.0, 0.0)  # 2026-10-02: lit near 1650 mV
    assert 1600 < walked_to < 1700
    clock.advance(0.31)
    hold(worker, 0.20)                         # the discharge appears
    worker.plasma_current_control()
    assert worker.commands[-1] == pytest.approx(walked_to, abs=6.0)
    assert "discharge lit at" in worker.messages[-1]
    # And from there it regulates at the integral's pace on 0.3 A of error.
    before = worker.commands[-1]
    after = run(worker, clock, 3.1, 0.20)
    assert after - before == pytest.approx(KI * 0.3 * 3.1, abs=1.0)


def test_an_arc_is_not_the_plasma_going_out(driven):
    """An arc takes the current to zero for 0.2 to 0.3 s; the loop regulates
    straight through it and nothing is said."""
    worker, clock = driven
    worker.set_manual_drive.emit(2000.0)        # lit, and above the ceiling
    hold(worker, 0.50)
    worker.set_plasma_current.emit(0.50)
    run(worker, clock, 3.0, 0.50)
    said = len(worker.messages)
    run(worker, clock, 0.62, 0.0)              # two samples of nothing
    run(worker, clock, 3.0, 0.50)
    assert len(worker.messages) == said
    assert min(worker.commands[-25:]) > 1990.0


def test_a_plasma_that_goes_out_keeps_the_drive_it_was_lit_at(driven):
    """2026-11-13, hydrogen at 1.50 A: three discharges went out at
    2170–2230 mV, and the loop cut each to the 1900 mV ceiling, where
    hydrogen does not light. queezz chose the fix: "PID keeps its drive"."""
    worker, clock = driven
    worker.set_manual_drive.emit(2200.0)
    hold(worker, 1.50)
    worker.set_plasma_current.emit(1.50)
    lit_at = run(worker, clock, 3.0, 1.50)
    assert lit_at == pytest.approx(2200.0, abs=1.0)
    run(worker, clock, 5.0, 0.0)               # gone for good
    assert worker.commands[-1] == pytest.approx(lit_at, abs=0.01)
    assert max(worker.commands) == pytest.approx(lit_at, abs=0.01)   # no wind-up
    assert "discharge lost" in worker.messages[-1]
    assert "holding the cathode at 2200 mV" in worker.messages[-1]
    assert not any("ceiling" in line for line in worker.messages)
    # It stays there, and when it lights again the loop regulates from there.
    # The proportional term answers the current appearing (KP mV/A of it),
    # at no more than the slew allows.
    run(worker, clock, 60.0, 0.0)
    assert worker.commands[-1] == pytest.approx(lit_at, abs=0.01)
    run(worker, clock, 0.31, 1.40)
    assert "discharge lit at" in worker.messages[-1]
    assert worker.commands[-1] == pytest.approx(lit_at - SLEW * 0.31, abs=0.01)
    # Slewed down to the proportional answer, then on at the integral's pace.
    answered = run(worker, clock, 3.1, 1.40)
    assert answered == pytest.approx(lit_at - KP * 1.40 + KI * 0.10 * 0.31 * 11, abs=0.5)


def test_the_seconds_a_discharge_reads_nothing_do_not_wind_the_drive_up(driven):
    """The grace before a discharge is called out used to integrate an error
    that said nothing: 2170 mV became 2342 mV in two seconds on 11-13."""
    worker, clock = driven
    worker.set_manual_drive.emit(2170.0)
    hold(worker, 1.50)
    worker.set_plasma_current.emit(1.50)
    lit_at = run(worker, clock, 3.0, 1.50)
    graced = run(worker, clock, 1.5, 0.0)        # inside the 2 s grace
    assert graced == pytest.approx(lit_at, abs=0.01)


def test_a_plasma_lit_below_the_ceiling_that_goes_out_walks_up_to_it(driven):
    """Argon lights at 1800–1830 mV: a discharge lost below the ceiling is
    walked up to the ceiling as an unlit source always was."""
    worker, clock = driven
    worker.set_manual_drive.emit(1800.0)
    hold(worker, 0.50)
    worker.set_plasma_current.emit(0.50)
    run(worker, clock, 3.0, 0.50)
    run(worker, clock, 30.0, 0.0)
    assert worker.commands[-1] == adc_module.UNLIT_CEILING_MV
    assert "no discharge at the 1900 mV ceiling" in worker.messages[-1]


def test_engaging_unlit_from_a_drive_above_the_ceiling_starts_at_the_ceiling(driven):
    worker, clock = driven
    worker.set_manual_drive.emit(2300.0)        # held by hand, nothing lit
    hold(worker, 0.0)
    worker.set_plasma_current.emit(0.50)
    clock.advance(0.31)
    worker.plasma_current_control()
    assert worker.commands[-1] == adc_module.UNLIT_CEILING_MV


def test_the_walk_is_set_in_the_settings_file(worker):
    assert worker.cold_start_mv == 1000.0
    assert worker.unlit_ramp == 25.0
    assert worker.unlit_ceiling == 1900.0
    assert worker.lit_above == pytest.approx(0.1)
    assert worker.unlit_after == pytest.approx(2.0)



# MARK: only a discharge substantially there sets the drive that is kept
#
# The review of 2026-11-13 found the kept drive taken from every lit step,
# so a weak or flickering discharge wound it up and a lost one was then held
# there: 4149 mV after a flicker from 2100 mV, 4887 mV after a minute at
# 0.3 A from 2000 mV, both at a 1.5 A setpoint, held for as long as the
# PID stayed on.


def test_a_flickering_discharge_never_raises_the_drive_a_lost_one_keeps(driven):
    worker, clock = driven
    worker.set_manual_drive.emit(2100.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    lit_at = run(worker, clock, 3.0, 1.5)
    assert lit_at == pytest.approx(2100.0, abs=1.0)
    for _ in range(60):                        # 0.15 A, then nothing, and again
        run(worker, clock, 0.62, 0.15)
        run(worker, clock, 0.62, 0.0)
    assert max(worker.commands) > lit_at + 50   # regulating on it winds up
    after = run(worker, clock, 120.0, 0.0)     # then gone
    assert after == pytest.approx(lit_at, abs=0.01)
    assert "holding the cathode at 2100 mV" in worker.messages[-1]


def test_a_weak_discharge_never_raises_the_drive_a_lost_one_keeps(driven):
    """Engaged lit at 2000 mV on 0.3 A with 1.5 A asked for: the minute of
    weak discharge winds the drive up, and the lost discharge is held at
    the drive the loop engaged at, not at the wound-up one."""
    worker, clock = driven
    worker.set_manual_drive.emit(2000.0)
    hold(worker, 0.30)
    worker.set_plasma_current.emit(1.50)
    wound = run(worker, clock, 60.0, 0.30)
    assert wound > 2200                        # 4887 mV with the gains before 4.36.0
    after = run(worker, clock, 600.0, 0.0)     # ten minutes with nothing lit
    assert after == pytest.approx(2000.0, abs=0.01)
    assert worker._loop_state == "lost"


@pytest.mark.parametrize("current, kept", [(0.74, False), (0.75, True), (1.2, True)])
def test_half_the_setpoint_is_where_a_discharge_counts_as_there(driven, current, kept):
    worker, clock = driven
    worker.set_manual_drive.emit(2000.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    run(worker, clock, 3.0, 1.5)               # kept: about 2000 mV
    wound = run(worker, clock, 30.0, current)  # below the setpoint: winds up
    assert wound > 2030
    after = run(worker, clock, 30.0, 0.0)
    if kept:
        assert after == pytest.approx(wound, abs=0.01)
    else:
        assert after == pytest.approx(2000.0, abs=1.0)



def test_the_reader_s_loop_is_slewed(driven):
    worker, _ = driven
    assert worker.pid.slew == SLEW
    worker.set_manual_drive.emit(1800.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.5)
    assert worker.pid.slew == SLEW


# MARK: the supply's own output off
#
# 2026-12-17 at 18:40:15 the Kikusui's output went off with the PID on. The
# loop saw no discharge and walked the drive from 1520 mV to its 1900 mV
# ceiling, and held it there until the PID was turned off at 18:45:59:
# about 16 A into a cold filament had the output come back on.


def test_with_the_supply_off_the_loop_holds_and_never_walks_up(driven):
    worker, clock = driven
    worker.set_manual_drive.emit(1520.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    regulated = run(worker, clock, 3.0, 1.5)
    worker.set_supply_output.emit(False)
    held = run(worker, clock, 330.0, 0.0)       # 18:40:15 to 18:45:59
    assert held == pytest.approx(regulated, abs=0.01)
    assert max(worker.commands) == pytest.approx(regulated, abs=0.01)
    said = [line for line in worker.messages if "supply output off" in line]
    assert len(said) == 1
    assert f"holding the drive at {regulated:.0f} mV" in said[0]
    assert not any("walking the drive up" in line or "ceiling" in line
                   for line in worker.messages)


def test_engaged_with_the_supply_off_the_loop_does_not_walk(driven):
    worker, clock = driven
    worker.set_supply_output.emit(False)
    cold(worker, clock, 1.5)
    after = run(worker, clock, 60.0, 0.0)
    assert after == pytest.approx(adc_module.COLD_START_MV, abs=0.01)
    assert "supply output off" in worker.messages[-1]


def test_with_the_supply_on_again_the_loop_goes_on_from_its_held_drive(driven):
    worker, clock = driven
    worker.set_supply_output.emit(False)
    cold(worker, clock, 1.5)
    run(worker, clock, 30.0, 0.0)
    worker.set_supply_output.emit(True)
    said = len(worker.messages)
    heating = run(worker, clock, 4.65, 0.0)       # held while the filament heats
    assert heating == pytest.approx(adc_module.COLD_START_MV, abs=0.01)
    assert worker.messages[said:] == [
        "Plasma current PID: cathode supply output on; holding 1000 mV for up"
        " to 5 s while the filament heats"
    ]
    walked = run(worker, clock, 3.1, 0.0)          # then the walk, at its own pace
    assert "no discharge; walking the drive up at 25 mV/s" in worker.messages[-1]
    assert walked == pytest.approx(adc_module.COLD_START_MV + 25.0 * 0.31 * 8, abs=0.5)


def test_only_the_supply_saying_on_ends_the_hold(driven):
    """A link that goes quiet sends nothing: the last word stands."""
    worker, clock = driven
    worker.set_manual_drive.emit(1520.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    run(worker, clock, 3.0, 1.5)
    worker.set_supply_output.emit(False)
    worker.set_supply_output.emit(False)        # said again: one line
    held = run(worker, clock, 60.0, 0.0)
    assert run(worker, clock, 60.0, 0.0) == held
    assert sum("supply output off" in line for line in worker.messages) == 1


def test_a_supply_that_says_on_changes_nothing(driven):
    worker, clock = driven
    worker.set_supply_output.emit(True)
    worker.set_manual_drive.emit(2000.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    run(worker, clock, 3.0, 1.5)
    run(worker, clock, 30.0, 0.0)
    assert "discharge lost" in worker.messages[-1]


def test_a_discharge_that_went_out_with_the_supply_is_not_called_lit_after(driven):
    """The supply read off while Ip still showed the discharge (the
    filament cools for about a second after an Off press). Minutes later
    the output comes back with nothing lit: the Log must not say lit."""
    worker, clock = driven
    worker.set_manual_drive.emit(2200.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    lit_at = run(worker, clock, 3.0, 1.5)
    worker.set_supply_output.emit(False)
    run(worker, clock, 0.62, 1.2)              # still glowing as the word arrives
    run(worker, clock, 120.0, 0.0)
    worker.set_supply_output.emit(True)
    said = len(worker.messages)
    resumed = run(worker, clock, 0.31, 0.0)
    assert resumed == pytest.approx(lit_at, abs=0.01)
    run(worker, clock, 6.0, 0.0)               # the filament heats; nothing lights
    assert not any("discharge lit" in line for line in worker.messages[said:])
    assert "discharge lost" in worker.messages[-1]
    assert worker.commands[-1] == pytest.approx(lit_at, abs=0.01)


def test_a_discharge_that_relights_as_the_filament_heats_is_taken_from_the_held_drive(driven):
    """Argon regulated below the 1900 mV ceiling. Walking up the moment the
    output came back relit it 80 to 140 mV high in the review's simulation;
    held while the filament heats, the loop takes it from where it was."""
    worker, clock = driven
    worker.set_manual_drive.emit(1745.0)
    hold(worker, 1.5)
    worker.set_plasma_current.emit(1.50)
    lit_at = run(worker, clock, 3.0, 1.5)
    worker.set_supply_output.emit(False)
    run(worker, clock, 30.0, 0.0)
    worker.set_supply_output.emit(True)
    heating = run(worker, clock, 2.48, 0.0)
    assert heating == pytest.approx(lit_at, abs=0.01)
    relit = run(worker, clock, 0.31, 1.40)
    assert "discharge lit at" in worker.messages[-1]
    assert abs(relit - lit_at) <= SLEW * 0.31 + 1e-6
