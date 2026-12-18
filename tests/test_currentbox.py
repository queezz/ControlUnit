"""The LabKeeper current box, read over the LAN into a companion file.

queezz, 2026-12-13, passing on the Kawabata project's letter
(`20261209-632ab0c5-3d73e4`): "integrate the current box. But gently. So if
it's not running or wired, we don't get noisy errors or empty columns." So
the first thing these tests hold is the box that is not there: it leaves no
file, no Log line, no card and no row. The rest hold what the box that is
there leaves: one companion file on the ADC file's clock, and one line each
when it is found, lost, back or restarted.
"""

import csv
import json
import socket
import threading
import time
import types

import pytest

from controlunit.devices import currentbox
from controlunit.devices.currentbox import (
    BOX_TURNS,
    FIRST_SINCE,
    CurrentBoxConfig,
    CurrentBoxLogger,
    Found,
    load_config,
    parse_reply,
)
# The real one, kept before the suite's own fixture puts a silent stand-in
# in its place (tests/conftest.py).
from controlunit.devices.currentbox import discover as real_discover
from controlunit._version import __version__
from controlunit.web.server import create_app
from controlunit.web.neighbours import NeighbourBoard
from controlunit.web.roster import Roster
from controlunit.web.fence import Fence
from controlunit.web.status import RigStatus, state_body

BOX = Found(id="currentbox_68a1", name="Current box", fw="0.20.0", address="10.0.0.7", http=80)


def reply(samples, seq=None, boot=7, dropped=0, now_ms=None, zero=0, vpa=0.2, interval=500):
    """A `/api/reading` reply in the contract's shape (tclogger
    docs/labkeeper.md, 1.3 and "Current box")."""
    last = samples[-1][0] if samples else (seq or 0)
    return {
        "proto": "labkeeper/1", "id": BOX.id, "boot": boot,
        "seq": seq if seq is not None else last, "oldest": 1, "dropped": dropped,
        "interval_ms": interval, "clock": "set", "zone_min": 540,
        "now_ms": now_ms if now_ms is not None else (samples[-1][1] if samples else 0),
        "run": "", "run_seq": 0, "channels": ["current", "raw"],
        "zero_counts": zero, "volts_per_amp": vpa, "samples": samples,
    }


class ScriptedBox:
    """The box's side of `read_box`, answered from a list: a reply, or an
    exception for a poll nobody answered. When the list runs out the
    recorder is told to stop."""

    def __init__(self, answers, offset_s=0.0):
        self.answers = list(answers)
        self.asked = []
        self.offset_s = offset_s
        self.logger = None

    def __call__(self, box, since, timeout):
        self.asked.append(since)
        if not self.answers:
            self.logger.stopping.set()
            raise OSError("script ended")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        # This computer's clock is the box's plus `offset_s`, both read at
        # the same instant, so the offset the recorder works out is exact.
        at = answer["now_ms"] / 1000 + self.offset_s
        return answer, at, at


def recorder(tmp_path, answers, found=BOX, offset_s=0.0, **config):
    """A recorder driven in this thread, with no waiting between polls."""
    messages = []
    script = ScriptedBox(answers, offset_s)
    config.setdefault("poll_s", 1.0)
    logger = CurrentBoxLogger(
        CurrentBoxConfig(**config), tmp_path / "cu_20261213_150000.csv", messages.append,
        discover_fn=lambda targets, timeout: {} if found is None else {found.id: found},
        read_fn=script,
    )
    script.logger = logger
    logger._wait = lambda seconds: None
    # No test waits out the 30 s between looks: past the validation that
    # keeps a real file sensible, a look is due at every turn of the loop.
    object.__setattr__(logger.config, "discover_s", 0.0)
    return logger, script, messages


def run_through(logger):
    logger._run()
    return logger


def rows(tmp_path):
    lines = (tmp_path / "current_20261213_150000.csv").read_text(encoding="ascii").splitlines()
    header = [line for line in lines if line.startswith("#")]
    body = [line.split(",") for line in lines if not line.startswith("#")]
    return header, body[0], body[1:]


# -- the box that is not there ---------------------------------------------


def test_a_box_that_never_answers_leaves_no_file_no_line_and_no_card(tmp_path):
    logger, script, messages = recorder(tmp_path, [], found=None)
    looked = []

    def nobody(targets, timeout):
        looked.append(targets)
        if len(looked) == 3:
            logger.stopping.set()
        return {}

    logger._discover = nobody
    run_through(logger)
    assert len(looked) == 3                      # it kept looking, quietly
    assert script.asked == []                    # and never asked a reading
    assert messages == []
    assert list(tmp_path.iterdir()) == []
    snapshot = logger.snapshot()
    assert snapshot["found"] is False and snapshot["file"] == ""
    assert snapshot["status"] == "stopped"
    assert "current_a" not in snapshot


def test_a_box_that_answers_discovery_but_never_a_reading_says_nothing(tmp_path):
    logger, _, messages = recorder(tmp_path, [OSError("refused")] * 6)
    run_through(logger)
    assert messages == []
    assert list(tmp_path.iterdir()) == []
    assert logger.snapshot()["found"] is False


def test_no_configuration_file_means_look_for_one(tmp_path):
    config = load_config(tmp_path / "currentbox.yml")
    assert config == CurrentBoxConfig()
    assert config.enabled and config.host == "" and config.turns == BOX_TURNS
    assert currentbox.discovery_targets(config)[0] == "255.255.255.255"


def test_a_configuration_names_the_wire_the_turns_and_maybe_an_address(tmp_path):
    path = tmp_path / "currentbox.yml"
    path.write_text("wire: anode\nturns: 1\nhost: 10.249.254.40\n", encoding="utf-8")
    config = load_config(path)
    assert (config.wire, config.turns, config.host) == ("anode", 1, "10.249.254.40")
    # An address replaces the broadcast: a network that passes none still works.
    assert currentbox.discovery_targets(config) == ["10.249.254.40"]
    path.write_text("enabled: false\n", encoding="utf-8")
    assert load_config(path).enabled is False


@pytest.mark.parametrize("text", [
    "wier: anode\n",                 # a misspelt key is said, not ignored
    "host: currentbox-68a1.local\n",  # a name lookup could hold up a stop
    "turns: 0\n",
    "turns: 1.5\n",
    "wire: \"anöde\"\n",        # everything the program writes is ASCII
    "enabled: maybe\n",
    "- a list\n",
])
def test_a_configuration_that_is_wrong_is_refused(tmp_path, text):
    path = tmp_path / "currentbox.yml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises((TypeError, ValueError)):
        load_config(path)


# -- finding the box -------------------------------------------------------


def test_discovery_keeps_current_boxes_and_nothing_else():
    def answer(**fields):
        body = {"proto": "labkeeper/1", "id": "x", "kind": "currentbox", "http": 80}
        body.update(fields)
        return json.dumps(body).encode()

    box = parse_reply(answer(id="currentbox_68a1", name="Current box", fw="0.20.0"), "10.0.0.7")
    assert box == Found("currentbox_68a1", "Current box", "0.20.0", "10.0.0.7", 80)
    assert box.base_url == "http://10.0.0.7:80"
    assert parse_reply(answer(kind="tclogger", id="tclogger_9931"), "10.0.0.8") is None
    assert parse_reply(answer(proto="labkeeper/2"), "10.0.0.8") is None
    assert parse_reply(answer(http=70000), "10.0.0.8") is None
    assert parse_reply(b"not json", "10.0.0.8") is None
    assert parse_reply(b"[1, 2]", "10.0.0.8") is None


def test_discovery_on_a_real_socket_finds_the_current_box_among_others():
    """One datagram out, every box's answer back: a TC logger answers too
    and is passed over."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    heard = []

    def respond():
        data, source = server.recvfrom(64)
        heard.append(data)
        for kind, ident, http in (("tclogger", "tclogger_9931", 8091), ("currentbox", "currentbox_68a1", 8092)):
            server.sendto(json.dumps({"proto": "labkeeper/1", "id": ident, "kind": kind,
                                      "name": kind, "fw": "0.20.0", "http": http}).encode(), source)

    thread = threading.Thread(target=respond, daemon=True)
    thread.start()
    try:
        found = real_discover(["127.0.0.1"], 1.0, port=port)
    finally:
        thread.join(2)
        server.close()
    assert heard == [b"labkeeper?"]
    assert list(found) == ["currentbox_68a1"]
    assert found["currentbox_68a1"].http == 8092
    assert found["currentbox_68a1"].address == "127.0.0.1"


# -- the box that is there -------------------------------------------------


def test_a_found_box_opens_one_file_on_the_adc_file_s_clock(tmp_path):
    t0 = 1797173847482                       # the box's clock, ms
    answers = [
        reply([], seq=41, now_ms=t0),                      # where it is
        reply([[42, t0 + 500, 0.02007, 16442, "ok"],
               [43, t0 + 1000, None, None, "fault"]], now_ms=t0 + 1010),
    ]
    logger, script, messages = recorder(tmp_path, answers, offset_s=-3.25, turns=1, wire="anode")
    run_through(logger)

    # The first question asks for nothing old; then from where the box was.
    assert script.asked[:3] == [FIRST_SINCE, 41, 43]
    assert messages == [
        "Current box currentbox_68a1 found at 10.0.0.7 (firmware 0.20.0): recording "
        "current_20261213_150000.csv, 1 turn, anode wire"
    ]
    header, columns, body = rows(tmp_path)
    assert columns == ["date", "box_seq", "box_ms", "status", "current_a", "raw", "note"]
    assert "# schema: controlunit-currentbox/v1" in header
    assert f"# software: ControlUnit {__version__}" in header
    assert "# adc_file: cu_20261213_150000.csv" in header
    assert "# wire: anode" in header
    assert any(line.startswith("# turns: 1;") for line in header)
    assert any(line.startswith("# zero_counts: 0; volts_per_amp: 0.2") for line in header)
    # One turn: the box's two-turn amperes doubled. A fault is a row with
    # no current, never a number carried over from the last one.
    assert body[0][1:6] == ["42", str(t0 + 500), "ok", "0.04014", "16442"]
    assert body[1][1:6] == ["43", str(t0 + 1000), "fault", "", ""]
    # The date is this computer's clock: the box's time, moved by the offset.
    import datetime
    stamp = datetime.datetime.fromisoformat(body[0][0]).timestamp()
    assert stamp == pytest.approx((t0 + 500) / 1000 - 3.25, abs=1e-5)
    # Every byte the program writes is ASCII (AGENTS.md).
    assert max((tmp_path / "current_20261213_150000.csv").read_bytes()) < 128


def test_the_newest_reading_is_what_the_screens_get_and_it_goes_stale(tmp_path, monkeypatch):
    t0 = 1797173847482
    answers = [reply([], seq=1, now_ms=t0), reply([[2, t0 + 500, 0.25, 1024000, "ok"]], now_ms=t0 + 600)]
    logger, _, _ = recorder(tmp_path, answers, wire="preanode")
    published = []
    keep = logger._publish

    def publish(row, received=None):
        published.append(dict(row))
        keep(row, received)

    logger._publish = publish
    run_through(logger)
    # What the screens were given while it read, and what they hold after.
    assert {"status": "ok", "sample_status": "ok", "current_a": 0.25} in [
        {k: row.get(k) for k in ("status", "sample_status", "current_a")} for row in published]
    assert published[-1] == {"status": "stopped"}
    keep({"status": "ok", "sample_status": "ok", "current_a": 0.5, "date": "x"}, time.monotonic())
    snapshot = logger.snapshot()
    assert snapshot["found"] is True
    assert snapshot["current_a"] == 0.5 and snapshot["wire"] == "preanode"
    assert snapshot["id"] == BOX.id
    assert snapshot["file"].endswith("current_20261213_150000.csv")
    later = time.monotonic() + snapshot["stale_after_s"] + 1
    monkeypatch.setattr(currentbox.time, "monotonic", lambda: later)
    stale = logger.snapshot()
    assert stale["status"] == "stale" and "current_a" not in stale


def test_a_box_that_goes_quiet_is_one_row_and_one_line_lost_and_again_back(tmp_path):
    t0 = 1797173847482
    quiet = [OSError("timed out")] * 5
    answers = [reply([], seq=1, now_ms=t0), reply([[2, t0 + 500, 0.1, 1, "ok"]], now_ms=t0 + 600)]
    answers += quiet + [reply([[3, t0 + 9000, 0.1, 1, "ok"]], now_ms=t0 + 9100)]
    logger, _, messages = recorder(tmp_path, answers)
    run_through(logger)
    assert [m.split(":")[0] for m in messages] == [
        "Current box currentbox_68a1 found at 10.0.0.7 (firmware 0.20.0)",
        "Current box LOST", "Current box BACK after 0 s"]
    _, _, body = rows(tmp_path)
    statuses = [row[3] for row in body]
    assert statuses == ["ok", "lost", "back", "ok"]   # five misses, one row


def test_a_box_that_restarts_is_read_again_from_its_first_sample(tmp_path):
    t0 = 1797173847482
    answers = [
        reply([], seq=900, now_ms=t0),
        reply([[901, t0 + 500, 0.1, 1, "ok"]], now_ms=t0 + 600),
        reply([], seq=3, boot=8, now_ms=t0 + 5000),        # a new boot
        reply([[1, t0 + 4000, 0.2, 2, "ok"], [2, t0 + 4500, 0.2, 2, "ok"]], boot=8, now_ms=t0 + 5100),
    ]
    logger, script, messages = recorder(tmp_path, answers)
    run_through(logger)
    assert script.asked[:4] == [FIRST_SINCE, 900, 901, 0]
    assert messages[-1] == "Current box restarted: recording from its first new sample"
    _, _, body = rows(tmp_path)
    assert [row[3] for row in body] == ["ok", "restart", "ok", "ok"]


def test_samples_the_box_no_longer_holds_are_a_gap_row(tmp_path):
    t0 = 1797173847482
    answers = [reply([], seq=1, now_ms=t0), reply([[700, t0 + 500, 0.1, 1, "ok"]], dropped=600, now_ms=t0 + 600)]
    logger, _, messages = recorder(tmp_path, answers)
    run_through(logger)
    _, _, body = rows(tmp_path)
    assert [row[3] for row in body] == ["gap", "ok"]
    assert "600 samples" in body[0][6]
    assert any("gap" in m for m in messages)


def test_a_full_reply_is_asked_again_at_once(tmp_path):
    t0 = 1797173847482
    full = [[i, t0 + i, 0.1, 1, "ok"] for i in range(2, 2 + currentbox.READING_MAX)]
    answers = [reply([], seq=1, now_ms=t0), reply(full, now_ms=t0 + 300), reply([], seq=257, now_ms=t0 + 400)]
    logger, script, _ = recorder(tmp_path, answers)
    events = []
    asked = logger._read

    def ask(box, since, timeout):
        events.append(since)
        return asked(box, since, timeout)

    logger._read = ask
    logger._wait = lambda seconds: events.append("wait")
    run_through(logger)
    # A wait after the first answer; none after the full one; a wait after
    # the third.
    assert events[:5] == [FIRST_SINCE, "wait", 1, 257, "wait"]


def test_a_same_second_restart_never_overwrites_a_run_s_file(tmp_path):
    (tmp_path / "current_20261213_150000.csv").write_text("kept\n", encoding="ascii")
    t0 = 1797173847482
    logger, _, messages = recorder(tmp_path, [reply([], seq=1, now_ms=t0)])
    run_through(logger)
    assert (tmp_path / "current_20261213_150000.csv").read_text(encoding="ascii") == "kept\n"
    assert messages and messages[0].startswith("Current box recording STOPPED:")


def test_a_second_box_is_never_spliced_into_the_run(tmp_path):
    """Lost and looked for again, only the box this run began with is taken,
    at whatever address it now answers from."""
    t0 = 1797173847482
    moved = Found(BOX.id, BOX.name, BOX.fw, "10.0.0.9", 80)
    other = Found("currentbox_ffff", "Current box", "0.20.0", "10.0.0.5", 80)
    answers = [reply([], seq=1, now_ms=t0)] + [OSError("gone")] * 3 + [reply([], seq=1, now_ms=t0)]
    logger, _, _ = recorder(tmp_path, answers)
    asked_for = []
    calls = [{BOX.id: BOX}, {other.id: other, moved.id: moved}]

    def who(targets, timeout):
        asked_for.append(targets)
        return calls.pop(0) if calls else {}

    logger._discover = who
    run_through(logger)
    assert logger.box == moved


# -- the screens -----------------------------------------------------------


def test_the_web_state_says_nothing_of_a_box_never_seen():
    status = RigStatus()
    body = state_body(status, __version__)
    assert body["currentbox"] == {"seen": False, "status": "idle", "wire": "", "file": ""}


def test_the_web_state_carries_a_seen_box_s_current_only_while_fresh():
    clock = types.SimpleNamespace(now=100.0)
    status = RigStatus(clock=lambda: clock.now)
    status.record_currentbox({
        "seen": True, "found": True, "status": "ok", "sample_status": "ok", "current_a": 1.234,
        "wire": "anode", "age_s": 0.2, "stale_after_s": 3.0,
        "file": "/home/pi/work/cudata/current_20261213_150000.csv",
    })
    box = state_body(status, __version__)["currentbox"]
    assert box["seen"] is True and box["current_a"] == 1.234 and box["wire"] == "anode"
    assert box["file"] == "current_20261213_150000.csv"
    clock.now += 5
    box = state_body(status, __version__)["currentbox"]
    assert box["status"] == "stale" and "current_a" not in box and box["seen"] is True


def _page(tmp_path, status):
    nowhere = tmp_path / "nowhere"
    app = create_app(status=status, board=NeighbourBoard(home=nowhere),
                     roster=Roster(home=nowhere), fence=Fence(home=nowhere))
    return app.test_client().get("/").get_data(as_text=True)


def test_the_card_beside_ip_is_absent_until_the_box_has_answered(tmp_path):
    page = _page(tmp_path, RigStatus())
    card = page[page.index("data-box-readout"):]
    card = card[: card.index(">")]
    assert "data-absent" in card and "hidden" in card
    fold = page[page.index("data-fold-box"):]
    assert fold[: fold.index(">")].endswith("hidden")
    # Beside Ip: the card right after Ip's, the folded entry right after Ip's.
    strip = page[page.index('<div class="readouts">'):]
    assert strip.index('data-readout="Ip"') < strip.index("data-box-readout") < strip.index('data-readout="Pu"')

    seen = RigStatus()
    seen.record_currentbox({"seen": True, "status": "lost"})
    page = _page(tmp_path, seen)
    card = page[page.index("data-box-readout"):]
    card = card[: card.index(">")]
    assert "data-absent" not in card and "hidden" not in card


def test_the_value_browser_gets_a_row_only_once_the_box_has_answered():
    pytest.importorskip("PyQt5")
    from controlunit.main import MainApp
    from controlunit.web.status import CURRENTBOX_PEN

    app = types.SimpleNamespace(_currentbox_seen=False, _currentbox_snapshot={"status": "searching"})
    assert MainApp._currentbox_readouts(app) == []
    app._currentbox_seen = True
    app._currentbox_snapshot = {"status": "ok", "current_a": 0.512}
    assert MainApp._currentbox_readouts(app) == [[CURRENTBOX_PEN, "Ibox", 0.512, True, ".3f"]]
    app._currentbox_snapshot = {"status": "lost"}
    assert MainApp._currentbox_readouts(app) == [[CURRENTBOX_PEN, "Ibox", None, True, ".3f"]]


def test_enabled_false_starts_no_recorder_and_says_nothing(monkeypatch, tmp_path):
    pytest.importorskip("PyQt5")
    from controlunit import main as main_module

    said = []
    app = types.SimpleNamespace(
        _currentbox_logger=None, savepaths={"ADC": tmp_path / "cu_x.csv"},
        log_message=said.append, currentbox_message=types.SimpleNamespace(emit=said.append),
    )
    monkeypatch.setattr(main_module, "load_currentbox_config", lambda: CurrentBoxConfig(enabled=False))
    main_module.MainApp._start_currentbox_logging(app)
    assert app._currentbox_logger is None and said == []

    def wrong():
        raise ValueError("unknown key wier")

    monkeypatch.setattr(main_module, "load_currentbox_config", wrong)
    main_module.MainApp._start_currentbox_logging(app)
    assert said == ["Current box not looked for: currentbox.yml not read (unknown key wier)"]


# -- from the review of 2026-12-18 ---------------------------------------------


def _discovery_reply(http_literal, id_text="cb1"):
    return ('{"proto":"labkeeper/1","kind":"currentbox","id":%s,"http":%s}'
            % (json.dumps(id_text), http_literal)).encode("utf-8")


@pytest.mark.parametrize("http", ["1e999", "true", '"80"', "0", "70000", "80.5", "-Infinity"])
def test_a_malformed_port_is_no_box_and_never_an_error(http):
    """`int()` of JSON's `1e999` raised OverflowError, which escaped
    discovery and ended the recorder for the run without a word."""
    assert currentbox.parse_reply(_discovery_reply(http), "10.0.0.7") is None


def test_what_a_box_calls_itself_reaches_the_log_as_ascii():
    found = currentbox.parse_reply(_discovery_reply("80", "cb-µ電流"), "10.0.0.7")
    assert found.id == "cb-???" and found.name.isascii() and found.fw.isascii()


def test_a_number_past_a_float_s_range_is_no_number():
    assert currentbox._finite(10 ** 400) is None


def test_a_full_reply_that_does_not_move_on_waits_before_asking_again(tmp_path):
    """Sample numbers the recorder cannot read leave `since` where it was;
    asking again at once was a loop of hundreds of requests a second."""
    t0 = 1797173847482
    bad = [["7", t0 + 500, 0.1, 1, "ok"]] * currentbox.READING_MAX
    answers = [reply([], seq=1, now_ms=t0), reply(bad, seq=7, now_ms=t0 + 600),
               reply(bad, seq=7, now_ms=t0 + 1200)]
    logger, script, _ = recorder(tmp_path, answers)
    waits = []
    logger._wait = waits.append
    run_through(logger)
    # A poll's wait after each reply, and the retry after the script ended.
    assert len(waits) == 4
    assert script.asked[1:] == [1, 1, 1]


def test_a_miss_waits_retry_s_so_lost_takes_about_ten_seconds(tmp_path):
    t0 = 1797173847482
    answers = [reply([], seq=1, now_ms=t0), OSError("timed out"),
               reply([[2, t0 + 500, 0.1, 1, "ok"]], now_ms=t0 + 600)]
    logger, _, _ = recorder(tmp_path, answers, retry_s=5.0)
    waits = []
    logger._wait = waits.append
    run_through(logger)
    assert waits[1] == 5.0


def test_a_catch_up_reply_reads_stale_until_it_reaches_now(tmp_path):
    """After an outage the first reply holds the oldest samples the box
    kept. Its newest was published as live, minutes old."""
    now_ms = 1797173847482
    offset = time.time() - now_ms / 1000   # this computer's clock, the box's plus this
    old = [[n, now_ms - 380000 + n * 500, 0.1, 1, "ok"] for n in range(2, 5)]
    fresh = [[5, now_ms - 200, 0.2, 2, "ok"]]
    answers = [reply([], seq=1, now_ms=now_ms), reply(old, now_ms=now_ms), reply(fresh, now_ms=now_ms)]
    logger, _, _ = recorder(tmp_path, answers, offset_s=offset)
    seen = []
    keep = logger._publish

    def publish(row, received=None):
        keep(row, received)
        if row.get("status") == "ok":
            seen.append((row["current_a"], logger.snapshot()["status"]))

    logger._publish = publish
    run_through(logger)
    assert seen == [(0.1, "stale"), (0.2, "ok")]


def test_a_full_disk_ends_the_box_s_run_and_still_says_stopped(tmp_path):
    class FullDisk:
        closed = False

        def write(self, text):
            return len(text)

        def flush(self):
            raise OSError(28, "No space left on device")

        def close(self):
            FullDisk.closed = True
            raise OSError(28, "No space left on device")

    t0 = 1797173847482
    answers = [reply([[2, t0 + 500, 0.1, 1, "ok"]], now_ms=t0 + 600)]
    logger, _, messages = recorder(tmp_path, answers)
    disk = FullDisk()

    def open_full(box, scale):
        logger._target = disk
        logger._writer = csv.DictWriter(disk, fieldnames=logger.COLUMNS)

    logger._open = open_full
    run_through(logger)   # nothing escapes
    assert FullDisk.closed
    assert logger.snapshot()["status"] == "stopped"
    assert any(m.startswith("Current box recording STOPPED: [Errno 28]") for m in messages)
