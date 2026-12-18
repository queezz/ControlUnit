"""The reader says when half the ADC board is held below its ground.

On 2026-12-15, 17:04:36 to 17:21:14, a loose Bd plug drove its input below
the board's ground, and every channel on inputs 16-31 read wrong together
for seventeen minutes; on 2026-10-07 an ion gauge controller switched off
did the same for six seconds. queezz, 2026-12-18: software can detect it,
and should say to look at Bd first, Bu second, which may have drifted or be
cold, and that the ADC is spoofed. `adc_spoof.SpoofWatch` replayed over all
1,964,319 rows of cu_20261214_184707.csv said so once at 17:04:36.5, every
minute while it lasted, and clear at 17:22:14, and nothing anywhere else.
"""

import datetime
import gc
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from controlunit.devices import adc_spoof  # noqa: E402
from controlunit.devices.adc_channels import AdcChannelProps  # noqa: E402
from controlunit.readsettings import ion_gauge_names, load_settings  # noqa: E402

SETTINGS = os.path.join(os.path.dirname(__file__), "..", "controlunit", "settings.yml")

#: Rows of the 2026-12-15 file, raw volts: one healthy, one spoofed.
HEALTHY = {"Ip": 2.728, "Vhall": 4.971, "Pu": 5.543, "Pd": 0.013, "Pu2": 0.001,
           "Bu": 0.072, "Bd": -0.062, "MFC1": 0.035, "MFC2": 0.000, "Ci": 0.000,
           "Cv": 0.000}
SPOOFED = {"Ip": 2.677, "Vhall": 4.845, "Pu": 1.887, "Pd": -1.482, "Pu2": -1.479,
           "Bu": -1.254, "Bd": -1.254, "MFC1": -1.591, "MFC2": -1.493, "Ci": -0.139,
           "Cv": -0.139}


def make_config(drop_key=False):
    settings = load_settings(SETTINGS)
    config = {
        "Adc Channel Properties": {
            name: AdcChannelProps(name, **settings["ADC Channels"][name])
            for name in settings["ADC Channels"]
        },
        "ADC Signal Names": list(settings["ADC Channels"]),
        "Ion Gauges": ion_gauge_names(settings),
    }
    if not drop_key:
        config["ADC Spoof Suspects"] = settings["ADC Spoof Suspects"]
    return config


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.start = datetime.datetime(2026, 12, 15, 17, 4, 36)

    def __call__(self):
        return self.now

    def wall(self):
        return self.start + datetime.timedelta(seconds=self.now - 1000.0)


@pytest.fixture
def watched():
    clock = Clock()
    lines = []
    watch = adc_spoof.SpoofWatch(make_config(), clock=clock, wall=clock.wall)
    return watch, clock, lines


def feed(watched, row, seconds, step=0.1):
    watch, clock, lines = watched
    end = clock.now + seconds
    while clock.now < end - 1e-9:
        lines.extend(watch.observe(row))
        clock.now += step


# MARK: the board's halves and who is named


def test_inputs_split_by_multiplexer():
    assert adc_spoof.channel_half(0) == "0-15"
    assert adc_spoof.channel_half(15) == "0-15"
    assert adc_spoof.channel_half(16) == "16-31"
    assert adc_spoof.channel_half(31) == "16-31"
    assert adc_spoof.channel_half(32) is None  # differential, not watched
    assert adc_spoof.channel_half("x") is None


def test_settings_name_bd_then_bu():
    config = make_config()
    assert config["ADC Spoof Suspects"] == ["Bd", "Bu"]
    upper = ["Pu", "Pd", "Pu2", "Bu", "Bd", "MFC1", "MFC2"]
    assert adc_spoof.spoof_suspects(config, upper) == ["Bd", "Bu"]
    # Only the suspects on the spoofed half are named.
    assert adc_spoof.spoof_suspects(config, ["Ip", "Vhall", "Ci", "Cv"]) == []


def test_a_rig_settings_file_without_the_key_still_names_bd_then_bu():
    """A rig's own settings.yml of the same version replaces this one whole,
    so the key may be missing there: the half's Baratrons, smallest full
    scale first, are Bd (0.1 Torr) then Bu (1 Torr)."""
    config = make_config(drop_key=True)
    upper = ["Pu", "Pd", "Pu2", "Bu", "Bd", "MFC1", "MFC2"]
    assert adc_spoof.spoof_suspects(config, upper) == ["Bd", "Bu"]


# MARK: what is said, and when


def test_a_healthy_rig_says_nothing(watched):
    feed(watched, HEALTHY, 300)
    assert watched[2] == []


def test_one_channel_low_on_its_own_says_nothing(watched):
    """MFC1 read -1.17 V alone at 18:19 on 2026-12-15: its own signal."""
    feed(watched, dict(HEALTHY, MFC1=-1.17), 120)
    assert watched[2] == []


def test_one_disturbed_scan_says_nothing(watched):
    feed(watched, HEALTHY, 2)
    feed(watched, SPOOFED, 0.1)
    feed(watched, HEALTHY, 120)
    assert watched[2] == []


def test_a_spoofed_upper_half_points_at_bd_then_bu(watched):
    lines = watched[2]
    feed(watched, HEALTHY, 1)
    feed(watched, SPOOFED, 0.3)
    assert len(lines) == 1
    line = lines[0]
    assert "ADC spoofed" in line
    assert "one of inputs 16-31" in line
    assert "Pu, Pd, Pu2, Bu, Bd, MFC1 and MFC2" in line
    assert "Look at Bd first, then Bu" in line
    assert "drifted or is cold" in line
    assert "ion gauge controller switched off (Pd and Pu2)" in line


def test_it_reminds_every_minute_and_says_when_it_clears(watched):
    lines = watched[2]
    feed(watched, SPOOFED, 150)
    assert len(lines) == 3  # onset, after 60 s, after 2 min
    assert lines[1].startswith("ADC still spoofed on inputs 16-31 after 60 s")
    assert "look at Bd first, then Bu" in lines[1]
    # Quiet, but not yet for long enough: no word.
    feed(watched, HEALTHY, 59)
    assert len(lines) == 3
    feed(watched, HEALTHY, 2)
    assert len(lines) == 4
    assert "ADC no longer spoofed" in lines[3]
    assert "from 17:04:36 to 17:07:05" in lines[3]
    assert "(2 min)" in lines[3]


def test_a_flickering_clamp_is_one_episode(watched):
    """The 12-15 clamp came and went from scan to scan, and let go for up to
    31 s at its end: still one spoof, said once and cleared once."""
    lines = watched[2]
    for _ in range(5):
        feed(watched, SPOOFED, 3)
        feed(watched, HEALTHY, 31)
    feed(watched, HEALTHY, 61)
    onsets = [line for line in lines if "ADC spoofed" in line]
    clears = [line for line in lines if "no longer spoofed" in line]
    assert len(onsets) == 1 and len(clears) == 1


def test_the_lower_half_names_its_inputs_not_the_baratrons(watched):
    lines = watched[2]
    lower = dict(HEALTHY, Ip=-1.5, Vhall=-1.5, Ci=-1.5, Cv=-1.5)
    feed(watched, lower, 1)
    assert len(lines) == 1
    assert "one of inputs 0-15" in lines[0]
    assert "Look at what is plugged into inputs 0-15" in lines[0]
    assert "Baratron" not in lines[0]
    assert "ion gauge" not in lines[0]


def test_missing_and_non_finite_readings_count_as_nothing(watched):
    row = dict(SPOOFED)
    for name in ("Pd", "Pu2", "Bu", "Bd", "MFC1"):
        row[name] = float("nan")
    del row["MFC2"]
    feed(watched, row, 10)
    assert watched[2] == []


def test_every_line_is_ascii(watched):
    """The Pi's Log is Latin-1: ASCII only."""
    lines = watched[2]
    feed(watched, SPOOFED, 70)
    feed(watched, HEALTHY, 61)
    assert len(lines) == 3
    for line in lines:
        line.encode("ascii")


# MARK: inside the reader


@pytest.fixture(scope="module")
def qt_app():
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    existing = QtWidgets.QApplication.instance()
    if existing is not None:
        return existing
    try:
        return QtWidgets.QApplication([])
    except Exception as error:
        pytest.skip("no Qt platform available: {}".format(error))


@pytest.fixture
def worker(qt_app, tmp_path, monkeypatch):
    import readsettings
    from controlunit.devices import adc as adc_module

    home = tmp_path / "home"
    home.mkdir()
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("HOMEDRIVE", "")
    monkeypatch.setenv("HOMEPATH", "")
    monkeypatch.delenv("CONTROLUNIT_SETTINGS_HOME", raising=False)
    config = readsettings.init_configuration()
    made = adc_module.ADC("ADC", qt_app, datetime.datetime.now(), config, None)
    made.messages = []
    made.send_message.connect(made.messages.append)
    return made


def test_the_reader_gives_every_scan_to_the_watch(worker):
    clock = Clock()
    worker._spoof = adc_spoof.SpoofWatch(worker.config, clock=clock, wall=clock.wall)
    rows = {name: SPOOFED[name] for name in worker.adc_signals_columns}

    def read():
        clock.now += 0.1
        return dict(rows)

    worker.read_all_channels = read
    for _ in range(3):
        assert worker.collect_data() is True
    spoofed = [m for m in worker.messages if "ADC spoofed" in m]
    assert len(spoofed) == 1
    assert "Look at Bd first, then Bu" in spoofed[0]
    # The reading itself is untouched: what was read is what is held.
    assert worker.adc_voltages == rows


def test_the_watch_holds_no_reference_back_to_the_reader(worker):
    """A callback into the reader would make a cycle through its QObject,
    freed by the cycle collector on whatever thread runs it next; with one,
    the full suite crashed on powerq inside another test's thread."""
    watch = worker._spoof
    seen = set()
    stack = [watch]
    while stack:
        item = stack.pop()
        if id(item) in seen or isinstance(item, (str, int, float, type(None))):
            continue
        seen.add(id(item))
        assert item is not worker
        assert getattr(item, "__self__", None) is not worker
        if item is watch or isinstance(item, (dict, list, tuple, adc_spoof._Half)):
            stack.extend(gc.get_referents(item))


def test_a_failing_watch_is_set_aside_and_the_reading_goes_on(worker):
    class Broken:
        def observe(self, voltages):
            raise RuntimeError("boom")

    worker._spoof = Broken()
    rows = {name: HEALTHY[name] for name in worker.adc_signals_columns}
    worker.read_all_channels = lambda: dict(rows)
    assert worker.collect_data() is True
    assert worker.collect_data() is True
    assert worker._spoof is None
    stopped = [m for m in worker.messages if "spoof watch stopped" in m]
    assert len(stopped) == 1
    assert worker.adc_voltages == rows
