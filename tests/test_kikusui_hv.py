"""The HV bias supply, the second Kikusui: a PWR401H, read only.

queezz, 2026-12-18, relayed by the Mizuno session: "I want to swap HV PSU to
our Kikusui. Ask ControlUnit to be ready for another one", and "Our HV
Kikusui is PWR, 650V" (a PWR401H by Kikusui's own lineup table). What these
tests hold: it is never taken for the cathode supply or the cathode for it;
nothing is ever written to it; a supply that is not there or not on leaves
no file and no line; and its file is not one a `kikusui_*.csv` reader finds.
"""

import csv
import socket
import time
import types

import pytest

from controlunit._version import __version__
from controlunit.devices import kikusui
from controlunit.devices.kikusui import (
    HV_READ_ONLY,
    HVClient,
    HVConfig,
    HVLogger,
    KikusuiLogger,
    WrongSupply,
    load_config,
    load_hv_config,
)
from controlunit.web.fence import Fence
from controlunit.web.neighbours import NeighbourBoard
from controlunit.web.roster import Roster
from controlunit.web.server import create_app
from controlunit.web.status import RigStatus, short_number, state_body

from test_kikusui import FakeSupply, ScriptedSocket, wait_until

HV_IDENTITY = "KIKUSUI,PWR401H,AB012345,IFC01.52.0011 IOC01.10.0070"


# -- the file on the Pi ------------------------------------------------------


def test_no_file_means_no_hv_supply(tmp_path):
    assert load_hv_config(tmp_path / "kikusui_hv.yml") is None


def test_the_file_takes_the_cathode_s_fields_and_a_serial(tmp_path):
    path = tmp_path / "kikusui_hv.yml"
    path.write_text("host: 10.249.254.31\nserial: AB012345\ninterval_s: 1\n", encoding="utf-8")
    config = load_hv_config(path)
    assert config == HVConfig(host="10.249.254.31", serial="AB012345", interval_s=1)
    assert config.port == 5025 and config.retry_s == 5.0


@pytest.mark.parametrize("text", [
    "",                                   # empty: no address
    "host: pwr401h.local\n",              # a name: no DNS on the way to a Stop
    "host: 10.0.0.1\nserial: AB 012\n",   # not a serial number
    "host: 10.0.0.1\nserial: 12345\nwrite: true\n",  # nothing unknown
    "host: 10.0.0.1\nserial: 1234567890ABCDEFG\n",   # too long
])
def test_a_wrong_file_is_refused(tmp_path, text):
    path = tmp_path / "kikusui_hv.yml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises((TypeError, ValueError)):
        load_hv_config(path)


def test_the_cathode_s_file_takes_no_serial(tmp_path):
    """The cathode's `kikusui.yml` is as it was: a serial there is a typo."""
    path = tmp_path / "kikusui.yml"
    path.write_text("host: 10.0.0.1\nserial: AV000874\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(path)


# -- the wire ------------------------------------------------------------------


def hv_client(monkeypatch, replies, **config):
    sock = ScriptedSocket(replies)
    monkeypatch.setattr(socket, "socket", lambda *args: sock)
    return HVClient(HVConfig(host="127.0.0.1", **config)), sock


def test_nothing_is_ever_written_to_the_hv_supply(monkeypatch):
    client, sock = hv_client(monkeypatch, [])
    assert HVClient.ALLOWED == HVClient.QUERIES
    for word in ("OUTP 0", "OUTP 1", "VOLT 650", "*RST"):
        with pytest.raises(ValueError):
            client._send(word, time.monotonic() + 1)
    with pytest.raises(ValueError, match="read-only"):
        client.set_output(False)
    # Refused before a connection was even opened, let alone a byte sent.
    assert sock.sent == [] and not hasattr(sock, "address")


def test_it_reads_a_pwr401h(monkeypatch):
    client, sock = hv_client(monkeypatch, [
        HV_IDENTITY.encode() + b"\n", b"+6.4980E+02\n", b"+2.1E-03\n", b"1\n",
    ])
    assert client.sample() == (649.8, 0.0021, 1)
    assert [line.strip() for line in sock.sent] == [b"*IDN?", b"MEAS:VOLT?", b"MEAS:CURR?", b"OUTP?"]


def test_the_cathode_supply_is_never_read_as_the_hv_supply(monkeypatch):
    client, sock = hv_client(monkeypatch, [b"KIKUSUI,PWR401L,AV000874,IFC01\n"])
    with pytest.raises(WrongSupply, match="PWR401H"):
        client.sample()
    assert client.answered == "KIKUSUI,PWR401L,AV000874,IFC01"
    assert [line.strip() for line in sock.sent] == [b"*IDN?"]


def test_the_hv_supply_is_never_read_as_the_cathode_supply(monkeypatch):
    """The other way round, on the cathode's own client, which also carries
    the two output presses: a PWR401H behind the cathode's address is
    refused before anything is asked or written."""
    sock = ScriptedSocket([HV_IDENTITY.encode() + b"\n"])
    monkeypatch.setattr(socket, "socket", lambda *args: sock)
    client = kikusui.ReadOnlyClient(kikusui.KikusuiConfig(host="127.0.0.1"))
    with pytest.raises(WrongSupply, match="PWR401L"):
        client.set_output(False)
    assert [line.strip() for line in sock.sent] == [b"*IDN?"]


def test_a_given_serial_must_be_the_one_that_answers(monkeypatch):
    client, _ = hv_client(monkeypatch, [HV_IDENTITY.encode() + b"\n"], serial="ZZ999999")
    with pytest.raises(WrongSupply, match="ZZ999999"):
        client.sample()
    client, _ = hv_client(monkeypatch, [
        HV_IDENTITY.encode() + b"\n", b"650\n", b"0.002\n", b"0\n",
    ], serial="AB012345")
    assert client.sample() == (650.0, 0.002, 0)


# -- the recorder --------------------------------------------------------------


def adc_file(tmp_path):
    return tmp_path / "cu_20261218_150000.csv"


def collect():
    said = []
    return said, said.append


def test_a_found_supply_is_recorded_in_its_own_file(tmp_path):
    supply = FakeSupply(identity=HV_IDENTITY)
    said, message = collect()
    logger = HVLogger(HVConfig(host="127.0.0.1", port=supply.port, interval_s=0.1),
                      adc_file(tmp_path), message)
    try:
        logger.start()
        wait_until(lambda: logger.path.exists() and len(read(logger.path)) >= 3)
    finally:
        assert logger.stop()
        supply.close()
    assert logger.path.name == "hv_20261218_150000.csv"
    # Nothing that reads the cathode's files picks this one up.
    assert list(tmp_path.glob("kikusui_*.csv")) == []
    text = logger.path.read_text(encoding="utf-8")
    assert text.isascii()
    head = [line for line in text.splitlines() if line.startswith("#")]
    assert head[0] == "# schema: controlunit-kikusui-hv/v1"
    assert head[1] == f"# software: ControlUnit {__version__}"
    assert head[2] == "# adc_file: cu_20261218_150000.csv"
    assert any("read only" in line for line in head)
    rows = read(logger.path)
    assert list(rows[0]) == list(HVLogger.COLUMNS)
    assert "commanded_cathode_mv" not in rows[0] and "plasma_target_a" not in rows[0]
    assert rows[0]["status"] == "ok" and rows[0]["identity"] == HV_IDENTITY
    assert float(rows[0]["voltage_v"]) == 2.4 and float(rows[0]["voltage_setting_v"]) == 10.0
    assert said[:3] == [
        "HV Kikusui telemetry file: hv_20261218_150000.csv",
        "HV Kikusui settings: 10 V, 15 A",
        f"HV Kikusui telemetry connected (ok): {HV_IDENTITY}",
    ]
    # Only queries ever reached it.
    assert all(line.endswith("?") for line in supply.log)


def read(path):
    with path.open(encoding="utf-8") as source:
        return list(csv.DictReader(line for line in source if not line.startswith("#")))


def test_a_supply_that_never_answers_leaves_no_file_and_no_line(tmp_path):
    """Switched off, unplugged, or not there yet: well past the three
    misses that would have the cathode's recorder say LOST."""
    said, message = collect()
    client = Scripted(["miss"] * 1000)
    logger = HVLogger(HVConfig(host="127.0.0.1", interval_s=0.1, retry_s=1),
                      adc_file(tmp_path), message, client=client)
    logger._wait = lambda seconds: time.sleep(0.005)
    logger.start()
    try:
        wait_until(lambda: len(client.script) <= 990)
        assert logger.snapshot()["status"] == "unavailable"
    finally:
        assert logger.stop()
    assert said == []
    assert list(tmp_path.iterdir()) == []


def test_the_cathode_supply_on_the_hv_address_is_said_once_and_left_alone(tmp_path):
    """Asked once, said once, and not asked again this run: every retry
    would be another SCPI connection to the cathode supply, whose own
    recorder holds one (review of 2026-12-18)."""
    supply = FakeSupply()  # a PWR401L
    said, message = collect()
    logger = HVLogger(HVConfig(host="127.0.0.1", port=supply.port, interval_s=0.1, retry_s=1),
                      adc_file(tmp_path), message)
    logger._wait = lambda seconds: time.sleep(0.02)
    try:
        logger.start()
        wait_until(lambda: not logger.thread.is_alive())
        time.sleep(0.2)
    finally:
        assert logger.stop()
        supply.close()
    assert said == [
        "HV Kikusui not read further this run: 127.0.0.1 answered as"
        " 'KIKUSUI,PWR401L,FAKE,1' (Expected a KIKUSUI PWR401H);"
        " check kikusui_hv.yml, then Stop and Start"
    ]
    assert list(tmp_path.iterdir()) == []
    assert supply.log == ["*IDN?"]
    assert logger.snapshot()["status"] == "stopped" and logger.snapshot()["file"] == ""


def test_the_file_is_named_to_the_web_only_once_it_exists(tmp_path):
    said, message = collect()
    client = Scripted(["miss", "miss", "ok"])
    logger = HVLogger(HVConfig(host="127.0.0.1", interval_s=0.1, retry_s=1),
                      adc_file(tmp_path), message, client=client)
    assert logger.snapshot()["file"] == ""
    logger._wait = lambda seconds: time.sleep(0.005)
    logger.start()
    try:
        wait_until(lambda: logger.path.exists())
        wait_until(lambda: logger.snapshot()["file"].endswith("hv_20261218_150000.csv"))
    finally:
        assert logger.stop()


class FullDisk:
    """A file that takes its header and then fails, close included."""

    def __init__(self):
        self.closed = False

    def write(self, text):
        return len(text)

    def flush(self):
        raise OSError(28, "No space left on device")

    def close(self):
        self.closed = True
        raise OSError(28, "No space left on device")


@pytest.mark.parametrize("kind", ["cathode", "hv"])
def test_a_full_disk_stops_the_recorder_and_still_says_stopped(tmp_path, monkeypatch, kind):
    """The review of 2026-12-18 found the rewritten loop's `finally` closing
    the file first: a close that failed skipped the rest, the snapshot never
    said stopped and the socket stayed open."""
    import threading

    escaped = []
    monkeypatch.setattr(threading, "excepthook", lambda args: escaped.append(args.exc_value))
    said, message = collect()
    client = Scripted([])
    client.closed = 0

    def close():
        client.closed += 1

    client.close = close
    if kind == "hv":
        logger = HVLogger(HVConfig(host="127.0.0.1", interval_s=0.1), adc_file(tmp_path),
                          message, client=client)
    else:
        logger = KikusuiLogger(kikusui.KikusuiConfig(host="127.0.0.1", interval_s=0.1),
                               adc_file(tmp_path), message, client=client)
    disk = FullDisk()
    monkeypatch.setattr(logger, "_open_file", lambda: (disk, csv.DictWriter(disk, fieldnames=logger.COLUMNS)))
    logger._wait = lambda seconds: time.sleep(0.005)
    logger.start()
    logger.thread.join(3)
    assert not logger.thread.is_alive()
    assert escaped == []
    assert logger.snapshot()["status"] == "stopped"
    assert disk.closed and client.closed >= 1
    label = "HV Kikusui" if kind == "hv" else "Kikusui"
    assert any(line.startswith(f"{label} recording STOPPED: [Errno 28]") for line in said)


class Scripted:
    """Answers or fails, poll by poll, as told."""

    identity = HV_IDENTITY

    def __init__(self, script):
        self.script = list(script)

    def sample(self, deadline=None):
        answer = self.script.pop(0) if self.script else "ok"
        if answer != "ok":
            raise TimeoutError("timed out")
        return 650.0, 0.0021, 1

    def status(self, deadline=None):
        return 650.0, 0.01, 0, 0

    def close(self):
        pass


def test_an_outage_after_the_first_answer_is_one_row_lost_and_back(tmp_path):
    said, message = collect()
    script = ["ok", "miss", "miss", "miss", "ok"]
    logger = HVLogger(HVConfig(host="127.0.0.1", interval_s=0.1, retry_s=1),
                      adc_file(tmp_path), message, client=Scripted(script))
    logger._wait = lambda seconds: time.sleep(0.005)
    logger.start()
    try:
        wait_until(lambda: any("BACK" in line for line in said))
    finally:
        assert logger.stop()
    statuses = [row["status"] for row in read(logger.path)]
    assert statuses[:3] == ["ok", "unavailable", "ok"]
    lost = [line for line in said if "LOST" in line]
    assert lost == [
        "HV Kikusui telemetry LOST: no answer 3 times (supply off, or its LAN down);"
        " measurements unavailable; nothing here drives it; checking every 1 s"
    ]
    assert "HV Kikusui telemetry BACK: recording fresh measurements" in said


def test_a_supply_off_from_start_then_on_opens_the_file_at_its_first_answer(tmp_path):
    said, message = collect()
    logger = HVLogger(HVConfig(host="127.0.0.1", interval_s=0.1, retry_s=1),
                      adc_file(tmp_path), message,
                      client=Scripted(["miss", "miss", "miss", "miss", "ok"]))
    logger._wait = lambda seconds: time.sleep(0.005)
    logger.start()
    try:
        wait_until(lambda: logger.path.exists() and read(logger.path))
    finally:
        assert logger.stop()
    # No row and no LOST for the outage it never saw begin.
    assert read(logger.path)[0]["status"] == "ok"
    assert not any("LOST" in line or "BACK" in line for line in said)
    assert said[0] == "HV Kikusui telemetry file: hv_20261218_150000.csv"


def test_a_press_is_refused_before_it_is_queued(tmp_path):
    logger = HVLogger(HVConfig(dummy=True), adc_file(tmp_path), lambda text: None)
    with pytest.raises(ValueError, match="read-only"):
        logger.request_output(False)
    assert logger._presses.empty()
    with pytest.raises(ValueError, match="read-only"):
        logger.client.set_output(True)


def test_the_cathode_recorder_is_as_it_was():
    assert KikusuiLogger.PREFIX == "kikusui_" and not KikusuiLogger.LAZY_FILE
    assert "commanded_cathode_mv" in KikusuiLogger.COLUMNS
    assert kikusui.ReadOnlyClient.WRITES == ("OUTP 0", "OUTP 1")


# -- what the screens get -------------------------------------------------------


def test_numbers_keep_the_supply_s_digits_and_add_none():
    assert short_number(0.002, 1000) == "2"
    assert short_number(0.0021, 1000) == "2.1"
    assert short_number(649.8) == "649.8"
    assert short_number(650.0) == "650"
    assert short_number(-0.0000000001, 1000) == "0"
    assert short_number(None) is None and short_number(float("nan")) is None
    assert short_number(True) is None


def test_the_web_state_says_nothing_of_a_supply_never_seen():
    body = state_body(RigStatus(), __version__)
    assert body["hv"] == {"seen": False, "status": "idle", "file": ""}


def test_the_web_state_carries_a_seen_supply_s_readings_only_while_fresh():
    clock = types.SimpleNamespace(now=100.0)
    status = RigStatus(clock=lambda: clock.now)
    status.record_hv({
        "seen": True, "status": "ok", "voltage_v": 649.8, "current_a": 0.0021,
        "output_on": 1, "identity": HV_IDENTITY, "age_s": 0.2, "stale_after_s": 2.0,
        "file": "/home/pi/work/cudata/hv_20261218_150000.csv",
    })
    hv = state_body(status, __version__)["hv"]
    assert hv["seen"] is True and hv["voltage_v"] == 649.8 and hv["current_a"] == 0.0021
    assert hv["output_on"] == 1 and hv["file"] == "hv_20261218_150000.csv"
    clock.now += 5
    hv = state_body(status, __version__)["hv"]
    assert hv["status"] == "stale" and "voltage_v" not in hv and hv["seen"] is True


def test_the_web_state_says_why_a_configured_supply_has_not_been_seen():
    status = RigStatus()
    status.record_hv({"seen": False, "status": "unavailable", "error": "Expected a KIKUSUI PWR401H"})
    assert state_body(status, __version__)["hv"]["error"] == "Expected a KIKUSUI PWR401H"


def _page(tmp_path, status):
    nowhere = tmp_path / "nowhere"
    app = create_app(status=status, board=NeighbourBoard(home=nowhere),
                     roster=Roster(home=nowhere), fence=Fence(home=nowhere))
    return app.test_client().get("/").get_data(as_text=True)


def test_the_two_cards_are_absent_until_the_supply_has_answered_and_come_last(tmp_path):
    page = _page(tmp_path, RigStatus())
    for key in ("Uhv", "Ihv"):
        card = page[page.index(f'data-hv-readout="{key}"'):]
        card = card[: card.index(">")]
        assert "data-absent" in card and "hidden" in card
    strip = page[page.index('<div class="readouts">'):]
    assert strip.index('data-cathode-readout="current_a"') < strip.index('data-hv-readout="Uhv"') \
        < strip.index('data-hv-readout="Ihv"') < strip.index('data-role="readout-chips"')
    assert "data-fold-hv" not in page

    seen = RigStatus()
    seen.record_hv({"seen": True, "status": "unavailable"})
    page = _page(tmp_path, seen)
    card = page[page.index('data-hv-readout="Ihv"'):]
    card = card[: card.index(">")]
    assert "data-absent" not in card and "hidden" not in card


def test_the_value_browser_gets_rows_only_once_the_supply_has_answered():
    pytest.importorskip("PyQt5")
    from controlunit.main import MainApp
    from controlunit.web.status import HV_PEN

    app = types.SimpleNamespace(_hv_seen=False, _hv_snapshot={"status": "unavailable"})
    assert MainApp._hv_readouts(app) == []
    app._hv_seen = True
    app._hv_snapshot = {"status": "ok", "voltage_v": 649.8, "current_a": 0.0021}
    assert MainApp._hv_readouts(app) == [
        [HV_PEN, "Uhv", "649.8", False], [HV_PEN, "Ihv", "2.1 mA", False],
    ]
    app._hv_snapshot = {"status": "unavailable"}
    assert MainApp._hv_readouts(app) == [[HV_PEN, "Uhv", None, False], [HV_PEN, "Ihv", None, False]]


def test_no_file_on_the_pi_starts_nothing_and_says_nothing(monkeypatch, tmp_path):
    pytest.importorskip("PyQt5")
    from controlunit import main as main_module

    said = []
    app = types.SimpleNamespace(
        _hv_logger=None, savepaths={"ADC": adc_file(tmp_path)},
        log_message=said.append, hv_message=types.SimpleNamespace(emit=said.append),
    )
    monkeypatch.setattr(main_module, "load_hv_config", lambda: None)
    main_module.MainApp._start_hv_logging(app)
    assert app._hv_logger is None and said == []

    def wrong():
        raise ValueError("Unknown HV Kikusui configuration field")

    monkeypatch.setattr(main_module, "load_hv_config", wrong)
    main_module.MainApp._start_hv_logging(app)
    assert said == ["HV Kikusui not read: kikusui_hv.yml not read (Unknown HV Kikusui configuration field)"]

    said.clear()
    monkeypatch.setattr(main_module, "load_hv_config", lambda: HVConfig(host="10.0.0.1"))
    monkeypatch.setattr(main_module, "dummy_hardware_loaded", lambda: True)
    main_module.MainApp._start_hv_logging(app)
    assert app._hv_logger is None
    assert said == ["HV Kikusui not read: dummy hardware never contacts the supply"]


# -- a biased target is work (queezz, 2026-12-18: "Count it in both") ----------


def hv_reading(output_on, status="ok"):
    return {"seen": True, "status": status, "output_on": output_on, "voltage_v": 650.0,
            "current_a": 0.002, "age_s": 0.1, "stale_after_s": 2.0}


def test_the_hv_output_on_makes_the_rig_outputs_live():
    from controlunit.web import status as status_module
    from controlunit.web.status import health_body

    rig = RigStatus(channels=9, sampling=0.1)
    rig.set_acquiring(True)
    rig.record_hv(hv_reading(1))
    snapshot = rig.read()
    assert status_module.live_outputs(snapshot) == ["HV supply"]
    assert status_module.operating_state(snapshot) == "outputs live"
    assert "outputs live: HV supply" in health_body(rig, __version__)["detail"]
    body = state_body(rig, __version__)
    assert body["operating"] == {"state": "outputs live", "outputs": ["HV supply"]}
    # After the four this program drives.
    rig.record_setpoints(mfc1_v=1200)
    assert status_module.live_outputs(rig.read()) == ["gas flow H₂", "HV supply"]


@pytest.mark.parametrize("reading", [
    hv_reading(0),                          # read off
    hv_reading(1, status="unavailable"),    # switched off, or its LAN down
    hv_reading(1, status="stopped"),        # the run ended
    {"seen": False, "status": "idle"},      # no HV supply on this rig
])
def test_only_a_fresh_reading_of_on_counts(reading):
    from controlunit.web import status as status_module

    rig = RigStatus()
    rig.set_acquiring(True)
    rig.record_hv(reading)
    assert status_module.live_outputs(rig.read()) == []
    assert status_module.operating_state(rig.read()) == "measuring"


def test_a_stale_reading_of_on_does_not_count():
    from controlunit.web import status as status_module

    clock = types.SimpleNamespace(now=100.0)
    rig = RigStatus(clock=lambda: clock.now)
    rig.record_hv(hv_reading(1))
    assert status_module.live_outputs(rig.read()) == ["HV supply"]
    clock.now += 5
    assert status_module.live_outputs(rig.read()) == []


def test_a_biased_target_is_work_for_the_idle_step_down():
    pytest.importorskip("PyQt5")
    from controlunit.main import MainApp

    rig = RigStatus()
    app = types.SimpleNamespace(
        _cathode_output_state=lambda: 0, web_status=rig, _latest_ip=0.0,
        _lit_above=lambda: 0.1, _reader_lost_since=None,
    )
    rig.record_hv(hv_reading(1))
    assert MainApp._idle_busy(app) == "outputs live: HV supply"
    rig.record_hv(hv_reading(0))
    assert MainApp._idle_busy(app) == ""
    # A supply switched off is out of the LAN's sight: for this one, not
    # known is not work, or a rig with it powered down would never slow.
    rig.record_hv(hv_reading(1, status="unavailable"))
    assert MainApp._idle_busy(app) == ""
