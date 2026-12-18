"""The LabKeeper current box, read over the LAN into a companion file.

The box is the current head of the LabKeeper family (labkeeper-boards
docs/current-head.md): a LEM HO 6-P Hall transducer with the measured wire
through its aperture, read by a 24-bit ADS1220 on an ESP32 that writes its
own SD card whether anyone reads it or not. It speaks the TC logger's
network contract (tclogger docs/labkeeper.md): a UDP datagram `labkeeper?`
to port 4189 is answered by every box with who it is, and
`GET /api/reading?since=<seq>` gives the samples after `since` from a ring
in its memory.

Asked for by the Kawabata thesis project (letter `20261209-632ab0c5-3d73e4`,
on queezz's word of 2026-12-09: "I built a curent logger based on my
TC-logger. Need to wire it up on PIHTI, and also in ControlUnit"), because
no file records the main anode current today, and the box on the
pre-anode lead would give Ip a known-current calibration.

Gently, as queezz asked when he passed it on (2026-12-13: "So if it's not
running or wired, we don't get noisy errors or empty columns"):

- Nothing is asked of a person. With no `~/.controlunit/currentbox.yml` the
  recorder looks for a box by discovery; the file only names a wire, the
  turns, an address for a network that blocks broadcasts, or `enabled:
  false`.
- A box that never answers leaves nothing anywhere: no Log line, no file,
  no column, no card. The companion file `current_<stamp>.csv` is opened
  when the box first answers in a run, never before.
- A box that answered and then went quiet is one row and one Log line when
  it is lost, and one of each when it is back, never one per poll.

The link only reads: discovery and `GET /api/reading`. It never starts a
run on the box, sets its interval or its clock; the box's own SD file stays
the original record. The recorder owns its sockets and its file, runs on its
own thread, and never touches a Qt widget, the ADC reader or a DAC worker.
"""

import csv
import datetime
import http.client
import ipaddress
import json
import math
import select
import socket
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml

from controlunit._version import __version__

#: The LabKeeper contract, as tclogger's firmware 0.20.0 speaks it.
DISCOVERY_PORT = 4189
REQUEST = b"labkeeper?"
PROTO = "labkeeper/1"
KIND = "currentbox"

#: The firmware's amperes assume two turns of the measured wire through the
#: aperture (tclogger README, "Current box": "With one turn, multiply the
#: reported amperes by two"). `current_a` in the file is the box's amperes
#: times this over the configured turns.
BOX_TURNS = 2

#: A first `since` no box has reached: the contract answers a `since` past
#: `seq` with no samples and nothing dropped, so the first reply carries only
#: where the box is. The run's file starts there, not with the minutes the
#: box held from before the run began. Far below 2**31, so a firmware adding
#: one to it cannot wrap.
FIRST_SINCE = 1000000000

#: Samples a reply carries at most; a full reply is asked again at once.
READING_MAX = 256


@dataclass(frozen=True)
class CurrentBoxConfig:
    """What `~/.controlunit/currentbox.yml` may say; every key optional.

    `host` is a numeric address to ask instead of broadcasting, for a
    network that does not pass broadcasts (numeric, as the Kikusui's is, so
    no name lookup can hold up a stop). `box` names one box by its id when
    several current boxes answer. `wire` is where the head is clamped, in a
    word ("anode", "preanode"), shown beside the number and written in the
    file; `turns` how many times that wire passes through the aperture.
    """

    enabled: bool = True
    host: str = ""
    box: str = ""
    wire: str = ""
    turns: int = BOX_TURNS
    poll_s: float = 1.0
    timeout_s: float = 1.0
    discover_s: float = 30.0
    retry_s: float = 5.0

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise TypeError("enabled must be true or false")
        if not isinstance(self.host, str):
            raise TypeError("host must be a numeric IP address string")
        if self.host:
            ipaddress.ip_address(self.host)
        for name, limit in (("box", 40), ("wire", 24)):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise TypeError(f"{name} must be text")
            if len(value) > limit or not value.isascii() or not value.isprintable():
                raise ValueError(f"{name} must be at most {limit} plain characters")
        if type(self.turns) is not int or not 1 <= self.turns <= 20:
            raise ValueError("turns must be a whole number from 1 to 20")
        for name, low, high in (
            ("poll_s", 0.2, 10), ("timeout_s", 0.1, 5),
            ("discover_s", 5, 600), ("retry_s", 1, 60),
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number")
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high} seconds")


def load_config(path=None):
    """The configuration, the defaults when there is no file at all.

    An absent file is the ordinary case and means "look for a box"; a file
    that is there and wrong raises, so the one person who wrote it hears so.
    """
    path = Path(path) if path is not None else Path.home() / ".controlunit/currentbox.yml"
    try:
        with path.open(encoding="utf-8") as source:
            values = yaml.safe_load(source)
    except FileNotFoundError:
        return CurrentBoxConfig()
    if values is None:
        return CurrentBoxConfig()
    if not isinstance(values, dict):
        raise TypeError("currentbox.yml must be a mapping")
    unknown = sorted(str(key) for key in values if key not in CurrentBoxConfig.__dataclass_fields__)
    if unknown:
        raise ValueError("unknown key " + ", ".join(unknown))
    return CurrentBoxConfig(**values)


@dataclass(frozen=True)
class Found:
    """A current box's discovery reply: reached at the reply's source
    address and its http port."""

    id: str
    name: str
    fw: str
    address: str
    http: int

    @property
    def base_url(self):
        host = self.address if ":" not in self.address else "[" + self.address + "]"
        return f"http://{host}:{self.http}"


def parse_reply(data, address):
    """The current box in one discovery reply, or None for anything else:
    another kind of box, another protocol, or not JSON at all."""
    try:
        reply = json.loads(data)
        if not isinstance(reply, dict) or reply.get("proto") != PROTO:
            return None
        if reply.get("kind") != KIND or not reply.get("id"):
            return None
        # A whole number, never a boolean or an infinity: `1e999` is JSON's
        # way to an infinite float, and `int()` of that raised
        # OverflowError, which ended the recorder (review of 2026-12-18).
        http = _whole(reply.get("http", 80))
        if http is None or not 1 <= http <= 65535:
            return None
        # Whatever the LAN sends goes into the Log, which is ASCII on the
        # rig's Latin-1 locale: anything else is written as `?`.
        return Found(
            id=_printable(reply["id"], 40),
            name=_printable(reply.get("name") or reply["id"], 40),
            fw=_printable(reply.get("fw", ""), 20),
            address=address,
            http=http,
        )
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def _printable(value, limit):
    """Printable ASCII, a `?` for anything else, at most `limit` long."""
    return "".join(c if " " <= c <= "~" else "?" for c in str(value)[:limit])


def _default_route_address():
    """This computer's address on its default route; connecting a UDP socket
    sends nothing. None when there is no route at all."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    if address.startswith(("127.", "169.254.", "0.")):
        return None
    return address


def discovery_targets(config):
    """Where the question goes: the configured address alone when there is
    one, else the limited broadcast and this computer's own /24 broadcast."""
    if config.host:
        return [config.host]
    targets = ["255.255.255.255"]
    local = _default_route_address()
    if local:
        targets.append(local.rsplit(".", 1)[0] + ".255")
    return targets


def discover(targets, timeout, port=DISCOVERY_PORT):
    """Every current box that answers within `timeout` seconds, by id."""
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setblocking(False)
        for target in targets:
            try:
                sock.sendto(REQUEST, (target, port))
            except OSError:
                pass  # a target with no route; the others are still asked
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            ready, _, _ = select.select([sock], [], [], left)
            if not ready:
                break
            try:
                data, source = sock.recvfrom(4096)
            except OSError:
                continue
            box = parse_reply(data, source[0])
            if box is not None:
                found[box.id] = box
    finally:
        sock.close()
    return found


def read_box(box, since, timeout):
    """One `GET /api/reading?since=`, as JSON, with this computer's clock
    just before the question and just after the answer."""
    url = f"{box.base_url}/api/reading?since={int(since)}"
    asked = time.time()
    with urllib.request.urlopen(url, timeout=timeout) as response:
        body = response.read(256 * 1024 + 1)
    answered = time.time()
    if len(body) > 256 * 1024:
        raise ValueError("Oversized reading reply")
    reply = json.loads(body.decode("utf-8"))
    if not isinstance(reply, dict) or reply.get("proto") != PROTO:
        raise ValueError("Not a LabKeeper reading reply")
    if not isinstance(reply.get("samples"), list):
        raise ValueError("Reading reply without samples")
    return reply, asked, answered


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:  # a JSON integer past a float's range
        return None
    return value if math.isfinite(value) else None


def _whole(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number == value else None


def local_iso(epoch):
    """This computer's local time with its UTC offset, the Kikusui file's
    `date` form."""
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="microseconds")


class CurrentBoxLogger:
    """A run-scoped recorder for one current box. It only reads.

    Started at every Start of acquisition and stopped with the run, like the
    Kikusui recorder; unlike it, a box that is not there is not an outage.
    The recorder looks quietly, every `discover_s`, and says nothing until a
    box has answered a reading.
    """

    #: Polls missed in a row before the Log says LOST. With `retry_s` 5 s
    #: after the first misses, that is a box switched off or out of WiFi's
    #: reach, not one dropped answer.
    LOST_AFTER = 3

    COLUMNS = ("date", "box_seq", "box_ms", "status", "current_a", "raw", "note")

    def __init__(self, config, adc_path, message, discover_fn=None, read_fn=None):
        self.config = config
        adc_path = Path(adc_path)
        self.adc_name = adc_path.name
        self.path = adc_path.with_name("current_" + adc_path.stem.removeprefix("cu_") + ".csv")
        self.message = message
        # Looked up here, not bound at definition, so a test can put a stand-in
        # in the module's place and no test ever broadcasts on a real LAN.
        self._discover = discover_fn if discover_fn is not None else discover
        self._read = read_fn if read_fn is not None else read_box
        self.stopping = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._latest = {"status": "searching"}
        self._received_at = None
        self._stale_after = config.poll_s * 2 + config.timeout_s
        #: The box this run reads, once one answered discovery; and the
        #: file, once it answered a reading. Written by this thread only.
        self.box = None
        self._target = None
        self._writer = None
        self.thread = threading.Thread(target=self._run, name="Current box", daemon=True)

    # -- what other threads read ---------------------------------------------

    def snapshot(self):
        """The newest reading, withheld once it is stale, and what the box is.

        `found` is whether the box has answered a reading this run: the one
        thing that puts it on a screen.
        """
        with self._lock:
            result = self._latest.copy()
            received = self._received_at
            stale_after = self._stale_after
            box = self.box
            found = self._writer is not None
        age = None if received is None else max(0.0, time.monotonic() - received)
        if result.get("status") == "ok" and (age is None or age > stale_after):
            result = {"status": "stale"}
        result.update(
            age_s=age, stale_after_s=stale_after, found=found,
            wire=self.config.wire, turns=self.config.turns,
            file=str(self.path) if found else "",
        )
        if box is not None and found:
            result["id"] = box.id
        return result

    def _publish(self, row, received=None):
        with self._lock:
            self._latest = row
            self._received_at = received

    # -- the thread's life ---------------------------------------------------

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self._wake.set()
        # A read in flight ends within its timeout, discovery within its own.
        self.thread.join(self.config.timeout_s + 0.5)
        return not self.thread.is_alive()

    def _wait(self, seconds):
        """Sleep between polls, and wake at once for a stop."""
        self._wake.wait(max(0.01, seconds))
        self._wake.clear()

    def _run(self):
        try:
            self._record()
        except Exception as error:  # noqa: BLE001 -- a recorder failure is said, never lost.
            # Said only for a box that has answered: one that never did is
            # not there, and that is not news.
            if self.box is not None:
                self.message(f"Current box recording STOPPED: {str(error)[:160]}")
        finally:
            target, self._target = self._target, None
            if target is not None:
                # A full disk fails the close's own flush too; that must
                # not keep the snapshot from saying stopped.
                try:
                    target.close()
                except OSError:
                    pass
            self._publish({"status": "stopped"})

    # -- finding and reading -------------------------------------------------

    def _find(self, wanted):
        """The box to read, or None.

        Within a run only the box first found is asked for again, at
        whatever address it now answers from: a DHCP lease that moves is
        followed, and a second box is never spliced into the run's file.
        """
        try:
            answers = self._discover(discovery_targets(self.config), self.config.timeout_s)
        except OSError:
            return None
        if wanted:
            return answers.get(wanted)
        if not answers:
            return None
        ids = sorted(answers)
        if len(ids) > 1:
            self.message(
                "Several current boxes answered ({}); reading {}. Name one in "
                "currentbox.yml as box: <id>".format(", ".join(ids), ids[0])
            )
        return answers[ids[0]]

    def _amperes(self, value):
        value = _finite(value)
        if value is None:
            return None
        return round(value * BOX_TURNS / self.config.turns, 6)

    def _open(self, box, scale):
        """The companion file, started the moment a box first answers a
        reading.

        Opened with "x": a same-second restart never overwrites a previous
        run's file. Every line ASCII, as everything the program writes is;
        a name the box sends in anything else is written with `?`.
        """
        target = self.path.open("x", newline="", encoding="ascii", errors="replace")
        wire = self.config.wire or "not named (currentbox.yml, wire:)"
        target.write("# schema: controlunit-currentbox/v1\n")
        target.write(f"# software: ControlUnit {__version__}\n")
        target.write(f"# adc_file: {self.adc_name}\n")
        target.write(f"# box: {box.id} ({box.name}, firmware {box.fw}, {box.address})\n")
        target.write(f"# wire: {wire}\n")
        target.write(
            f"# turns: {self.config.turns}; current_a is the box's own amperes"
            f" x {BOX_TURNS} / turns (its scale assumes {BOX_TURNS} turns)\n"
        )
        target.write(
            "# zero_counts: {}; volts_per_amp: {} (the box's own, at its first reply;"
            " raw is its signed ADC count)\n".format(*scale)
        )
        target.write(
            "# date: this computer's clock, the ADC file's: each sample's box time"
            " moved by the offset between the two clocks at the reply that carried it;"
            " box_ms is the box's own clock, UTC milliseconds\n"
        )
        target.write("# status: the box's own word for a sample, or lost, back, restart, gap, scale\n")
        target.write(f"# poll_s: {self.config.poll_s}\n")
        writer = csv.DictWriter(target, fieldnames=self.COLUMNS)
        writer.writeheader()
        target.flush()
        with self._lock:
            self._target, self._writer = target, writer

    def _event(self, status, note):
        """A row that is not a sample: no box time, no current, a note."""
        self._writer.writerow({"date": local_iso(time.time()), "status": status, "note": note})
        self._target.flush()

    def _record(self):
        """Look until a box answers, then read it every `poll_s`."""
        wanted = self.config.box
        since, boot, scale = FIRST_SINCE, None, None
        failures, lost_at, next_look = 0, None, 0.0
        while not self.stopping.is_set():
            box = self.box
            # Not found yet this run, or not answering and perhaps moved: ask
            # who is there, never more often than `discover_s`.
            if (box is None or failures >= self.LOST_AFTER) and time.monotonic() >= next_look:
                next_look = time.monotonic() + self.config.discover_s
                answer = self._find(box.id if box is not None else wanted)
                if self.stopping.is_set():
                    break
                if answer is not None and answer != box:
                    with self._lock:
                        self.box = answer
                    box = answer
                    failures = 0
            if box is None:
                self._wait(next_look - time.monotonic())
                continue

            before = time.monotonic()
            asked_since = since
            try:
                reply, asked, answered = self._read(box, since, self.config.timeout_s)
            except (OSError, ValueError, UnicodeError, http.client.HTTPException):
                failures += 1
                if failures >= self.LOST_AFTER and lost_at is None and self._writer is not None:
                    lost_at = time.monotonic()
                    self._event("lost", f"no answer {failures} times")
                    self.message(
                        f"Current box LOST: no answer {failures} times (switched off,"
                        f" or out of WiFi's reach); checking every {self.config.retry_s:g} s"
                    )
                    self._publish({"status": "lost"})
                # `retry_s` after every miss, as the Kikusui waits: LOST
                # comes after about ten seconds of silence, not three
                # quick misses on a WiFi that dropped one answer. Nothing
                # is lost meanwhile; the box keeps its samples.
                self._wait(self.config.retry_s)
                continue
            if self.stopping.is_set():
                break
            failures = 0

            if self._writer is None:
                scale = (reply.get("zero_counts"), reply.get("volts_per_amp"))
                self._open(box, scale)
                self.message(
                    "Current box {} found at {} (firmware {}): recording {}, {} turn{}{}".format(
                        box.id, box.address, box.fw, self.path.name, self.config.turns,
                        "" if self.config.turns == 1 else "s",
                        f", {self.config.wire} wire" if self.config.wire else "",
                    )
                )
            elif lost_at is not None:
                gone = time.monotonic() - lost_at
                self._event("back", f"after {gone:.0f} s")
                self.message(f"Current box BACK after {gone:.0f} s: recording fresh readings")
            lost_at = None

            this_boot = reply.get("boot")
            if boot is not None and this_boot != boot:
                # A new boot: its numbering began again, and this reply
                # answered the old `since`. Ask from the new boot's start.
                self._event("restart", "the box restarted; its numbering began again")
                self.message("Current box restarted: recording from its first new sample")
                boot, since = this_boot, 0
                continue
            boot = this_boot

            this_scale = (reply.get("zero_counts"), reply.get("volts_per_amp"))
            if this_scale != scale:
                change = _printable("zero_counts {} -> {}; volts_per_amp {} -> {}".format(
                    scale[0], this_scale[0], scale[1], this_scale[1]), 160)
                self._event("scale", change)
                self.message("Current box scale changed: " + change)
                scale = this_scale

            interval = _finite(reply.get("interval_ms"))
            if interval is not None and interval > 0:
                with self._lock:
                    self._stale_after = (
                        max(interval / 1000 * 3, self.config.poll_s * 2) + self.config.timeout_s
                    )

            dropped = _whole(reply.get("dropped")) or 0
            if dropped > 0:
                self._event("gap", f"{dropped} samples left the box's memory before they were read")
                self.message(f"Current box: {dropped} samples were not read in time (a gap in the file)")

            # The box's clock onto this one's: the box read its `now_ms`
            # between `asked` and `answered`, so the middle is the best
            # match. A box whose clock was never set still ticks, and the
            # offset carries its samples onto the ADC file's clock all the
            # same.
            box_now = _finite(reply.get("now_ms"))
            offset = None if box_now is None else (asked + answered) / 2 - box_now / 1000
            newest, last_seq, newest_epoch = self._write_samples(reply, offset)
            self._target.flush()
            if last_seq is not None:
                since = last_seq
            elif since == FIRST_SINCE:
                seq = _whole(reply.get("seq"))
                since = seq if seq is not None else 0
            if newest is not None:
                # Aged by the sample's own time, not by when it arrived:
                # catching up after an outage, the newest of a reply can
                # be minutes old, and must read stale, not live.
                age = max(0.0, time.time() - newest_epoch)
                self._publish(newest, time.monotonic() - age)
            elif self._latest.get("status") != "ok":
                self._publish({"status": "connected"})
            if len(reply["samples"]) >= READING_MAX and since != asked_since:
                continue  # more are waiting: ask again at once
            self._wait(self.config.poll_s - (time.monotonic() - before))

    def _write_samples(self, reply, offset):
        """Each sample as a row. Returns the newest, in the snapshot's shape,
        and the last sequence number written."""
        channels = reply.get("channels") or ["current", "raw"]
        if not isinstance(channels, list) or "current" not in channels:
            raise ValueError("The box sends no current channel")
        at_current = channels.index("current")
        at_raw = channels.index("raw") if "raw" in channels else None
        newest = last_seq = newest_epoch = None
        for sample in reply["samples"]:
            if not isinstance(sample, list) or len(sample) < 3 + len(channels):
                continue
            seq, box_ms = _whole(sample[0]), _finite(sample[1])
            values = sample[2:2 + len(channels)]
            status = str(sample[2 + len(channels)])[:16]
            epoch = time.time() if offset is None or box_ms is None else box_ms / 1000 + offset
            amperes = self._amperes(values[at_current])
            raw = _whole(values[at_raw]) if at_raw is not None else None
            date = local_iso(epoch)
            self._writer.writerow({
                "date": date, "box_seq": "" if seq is None else seq,
                "box_ms": "" if box_ms is None else int(box_ms),
                "status": status, "current_a": "" if amperes is None else amperes,
                "raw": "" if raw is None else raw, "note": "",
            })
            if seq is not None:
                last_seq = seq
            newest = {"status": "ok", "sample_status": status, "current_a": amperes, "date": date}
            newest_epoch = epoch
        return newest, last_seq, newest_epoch
