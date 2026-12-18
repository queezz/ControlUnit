"""PWR401L telemetry in a separately timestamped CSV, and the two writes.

The link is a measurement link with exactly two exceptions. Its wire
commands are the eight queries below (identity, the three measurements, and
from 2026-11-13 the two settings and the two status condition words) plus
`OUTP 0` and `OUTP 1` — the supply's output off and on (owner decision
2026-09-15, live: "Kikusui has LAN now, I want the one-off signal button in
our control. Then we turn that one off no matter the dac voltage", and, the
same day, "Off and on. Why not? Then we have full cathode control when
powered"). There is no third write:
no setpoint, no reset, no clear-status, nothing that could hand the supply a
voltage or a current. The recorder still never drives the supply of its own
accord; both writes happen only because a person pressed something.

Off is a safety press and is never gated. On is gated like any other setter,
and refused unless the telemetry is fresh, so nothing is ever switched on
blind.

The logger owns its socket and file; it never calls a Qt widget, the ADC
reader or a DAC worker. A press from any thread is handed to the logger's
own thread, which is the only thread that ever touches the socket.
"""

import csv
import datetime
import errno
import ipaddress
import math
import queue
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from controlunit._version import __version__


@dataclass(frozen=True)
class KikusuiConfig:
    host: str = ""
    port: int = 5025
    interval_s: float = 0.5
    timeout_s: float = 1.0
    retry_s: float = 5.0
    dummy: bool = False

    def __post_init__(self):
        if type(self.dummy) is not bool:
            raise TypeError("dummy must be true or false")
        if not self.dummy:
            # No DNS resolver can hold up shutdown beyond the socket timeout.
            if not isinstance(self.host, str):
                raise TypeError("host must be a numeric IP address string")
            ipaddress.ip_address(self.host)
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("port must be an integer from 1 to 65535")
        for name, low, high in (
            ("interval_s", 0.1, 60), ("timeout_s", 0.1, 5), ("retry_s", 1, 60)
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number")
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high} seconds")


@dataclass(frozen=True)
class HVConfig(KikusuiConfig):
    """The second supply's file, `~/.controlunit/kikusui_hv.yml`: the same
    fields as the cathode's, and the serial number it must answer with.

    The serial is optional because nobody had read it off the supply when
    this was written (2026-12-18); given, a supply answering with another
    one is refused, so a DHCP lease that moves to a second PWR401H cannot
    splice it into this record.
    """

    serial: str = ""

    def __post_init__(self):
        super().__post_init__()
        if not isinstance(self.serial, str) or (
            self.serial and not (len(self.serial) <= 16 and self.serial.isascii()
                                 and self.serial.isalnum())
        ):
            raise ValueError("serial must be the supply's serial number, letters and digits")


def _load(path, kind, what):
    try:
        with path.open(encoding="utf-8") as source:
            values = yaml.safe_load(source)
    except FileNotFoundError:
        return None
    if not isinstance(values, dict):
        raise TypeError(f"{what} configuration must be a mapping")
    if any(key not in kind.__dataclass_fields__ for key in values):
        raise ValueError(f"Unknown {what} configuration field")
    return kind(**values)


def load_config(path=None):
    """Absent configuration disables telemetry; invalid configuration is explicit."""
    path = Path(path) if path is not None else Path.home() / ".controlunit/kikusui.yml"
    return _load(path, KikusuiConfig, "Kikusui")


def load_hv_config(path=None):
    """The HV supply's file, or None when there is none: a rig with no HV
    supply on the LAN is not told so at every Start."""
    path = Path(path) if path is not None else Path.home() / ".controlunit/kikusui_hv.yml"
    return _load(path, HVConfig, "HV Kikusui")


class WrongSupply(ValueError):
    """Something answered on the address, and it is not the supply this
    client was given: another model, another serial, or a reconnection to
    another unit mid-run. A `ValueError`, so every path that treated it as
    an unreadable answer before still does."""


#: The whole of what this program may ever put on the wire, and the sentence
#: it refuses everything else in. Eight queries and two writes; `VOLT`,
#: `CURR`, `*RST`, `OUTP ON` and every other SCPI word are refused before a
#: byte is sent, because a client that can only say these ten cannot set a
#: supply.
PERMITTED = "Only the eight telemetry queries and OUTP 0 / OUTP 1 are permitted"

#: Polls in a row whose settings or status words the supply answered with
#: something unreadable before the recorder stops asking for them this run.
#: Not understood three times running is a supply that does not speak these
#: queries; once is a garbled answer. A link that fails (`OSError`) is not
#: counted at all: it is the LAN, and the next poll asks again.
STATUS_UNDERSTOOD_AFTER = 3


def _number(text, what):
    """A SCPI number as a finite float; an infinity or NaN is not one.

    `9.9E+37` is SCPI's own "not a number" and `9.9E+999` overflows a float
    to infinity; `int()` of that raised `OverflowError`, which nothing
    caught, and the whole recorder stopped (the review of 2026-11-13).
    """
    value = float(text)
    if not math.isfinite(value) or abs(value) >= 1e30:
        raise ValueError("Invalid SCPI " + what)
    return value

#: How long a press waits for the supply's own answer to agree with it, and
#: how often it asks meanwhile.
OUTPUT_SETTLE_S = 0.6
OUTPUT_RECHECK_S = 0.05


class ReadOnlyClient:
    """Read-only but for the output switch: it cannot set a voltage or current."""

    #: Read-only, every one: identity, the measurements, the output state,
    #: and (owner decision 2026-11-13, live: "Sure, read that") the supply's
    #: own voltage and current settings and its two status condition
    #: registers. The 7.80 V setting of 2026-10-02 was raised by 11-13 with
    #: no record of when; read each poll, a setting is in the file and a
    #: change of it in the Log. All four answered on this PWR401L on
    #: 2026-09-30 (vault note "Kikusui zero output investigation").
    QUERIES = (
        "*IDN?", "MEAS:VOLT?", "MEAS:CURR?", "OUTP?",
        "VOLT?", "CURR?", "STAT:OPER:COND?", "STAT:QUES:COND?",
    )
    #: The two writes, in the words the supply reads them in.
    WRITES = ("OUTP 0", "OUTP 1")
    ALLOWED = QUERIES + WRITES
    #: The model `*IDN?` must name before anything else is asked or written.
    MODEL = "PWR401L"

    def __init__(self, config):
        self.config = config
        self.sock = None
        self.identity = ""
        self.expected_identity = None
        #: What the address last answered `*IDN?` with, accepted or not.
        self.answered = ""

    def _check_identity(self, parts):
        """Refuse anything but this client's model, before a poll or a press."""
        if len(parts) != 4 or parts[:2] != ["KIKUSUI", self.MODEL]:
            raise WrongSupply("Expected a KIKUSUI " + self.MODEL)

    def close(self):
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def _deadline(self, sock, deadline):
        """Arm the socket for whatever is left of this transaction's budget."""
        value = deadline - time.monotonic()
        if value <= 0:
            raise TimeoutError("Telemetry query deadline exceeded")
        sock.settimeout(value)

    def _send(self, command, deadline):
        """The one place a byte reaches the supply, and the allowlist gate.

        Every command, query or write, passes through here, so the allowlist
        is a property of the transport rather than of each caller: an
        unpermitted word raises before `sendall`, with nothing on the wire.
        """
        if command not in self.ALLOWED:
            raise ValueError(PERMITTED)
        sock = self.sock
        if sock is None:
            raise OSError("Telemetry connection closed")
        self._deadline(sock, deadline)
        sock.sendall((command + "\n").encode("ascii"))
        return sock

    def _query(self, command, deadline):
        # A write answers nothing, so reading one back would only wait for a
        # reply the supply will never send.
        if command not in self.QUERIES:
            raise ValueError(PERMITTED)
        sock = self._send(command, deadline)

        def remaining():
            self._deadline(sock, deadline)

        reply = bytearray()
        while b"\n" not in reply:
            remaining()
            chunk = sock.recv(257 - len(reply))
            if not chunk:
                raise OSError("Supply closed the telemetry connection")
            reply.extend(chunk)
            if len(reply) > 256:
                raise ValueError("Oversized SCPI reply")
        line, extra = bytes(reply).split(b"\n", 1)
        if extra.strip():
            raise ValueError("Unexpected extra SCPI reply")
        return line.decode("ascii").strip()

    def _connect(self, deadline):
        """Open the socket if it is shut, and prove what answered on it."""
        if self.sock is not None:
            return
        address = ipaddress.ip_address(self.config.host)
        sock = socket.socket(socket.AF_INET6 if address.version == 6 else socket.AF_INET)
        self.sock = sock
        sock.settimeout(self.config.timeout_s)
        sock.connect((self.config.host, self.config.port))
        identity = self._query("*IDN?", deadline)
        self.answered = identity
        parts = identity.split(",")
        self._check_identity(parts)
        # A reconnection to another serial number must not silently splice runs.
        key = tuple(parts[:3])
        if self.expected_identity is not None and key != self.expected_identity:
            raise WrongSupply("Supply identity changed during this run")
        self.expected_identity = key
        self.identity = identity

    def set_output(self, on):
        """The one write, in its two directions, with the supply's own answer.

        Identity is verified before anything is written, so `OUTP 0` can only
        reach a PWR401L this client has identified — never whatever else
        happens to be answering on that address. The readback is queried back
        on the same socket and returned, so a press that did not take is
        reported as one that did not take rather than assumed.
        """
        deadline = time.monotonic() + self.config.timeout_s
        self._connect(deadline)
        self._send("OUTP 1" if on else "OUTP 0", deadline)
        # The supply takes a moment to switch: asked at once it still answers
        # with the state it is leaving, and every press of 2026-09-30 and
        # 2026-10-02 was logged as "ON sent, readback 0". Ask again for a
        # short while, and report a mismatch only when it lasts.
        wanted = "1" if on else "0"
        settled_by = min(deadline, time.monotonic() + OUTPUT_SETTLE_S)
        while True:
            state = self._query("OUTP?", deadline)
            if state not in ("0", "1"):
                raise ValueError("Invalid SCPI output state")
            if state == wanted or time.monotonic() >= settled_by:
                return int(state)
            time.sleep(OUTPUT_RECHECK_S)

    def sample(self, deadline=None):
        """The three measurements: volts, amperes and the output flag.

        One deadline for the entire transaction, even on a slow trickle of
        bytes; the recorder passes its poll's, which `status` shares.
        """
        if deadline is None:
            deadline = time.monotonic() + self.config.timeout_s
        self._connect(deadline)
        voltage = _number(self._query("MEAS:VOLT?", deadline), "measurement")
        current = _number(self._query("MEAS:CURR?", deadline), "measurement")
        output = self._query("OUTP?", deadline)
        if output not in ("0", "1"):
            raise ValueError("Invalid SCPI output state")
        return voltage, current, int(output)

    def status(self, deadline=None):
        """The supply's settings and its status condition registers.

        `(voltage_setting, current_setting, operation, questionable)`: the
        two settings in volts and amperes, and the two registers' condition
        words as integers, recorded raw. Which operation bit is CC and which
        CV is not decoded here: the manual could not be read when this was
        written, and a bit read from the wrong table would be a confident
        lie. The file holds the words; the meaning can be read off them once
        a run shows them flip.

        `deadline` is the poll's, the one `sample` was given, so the eight
        queries of a poll together stay within `timeout_s`; on its own, a
        `timeout_s` of its own.
        """
        if deadline is None:
            deadline = time.monotonic() + self.config.timeout_s
        self._connect(deadline)
        voltage = _number(self._query("VOLT?", deadline), "setting")
        current = _number(self._query("CURR?", deadline), "setting")
        words = []
        for query in ("STAT:OPER:COND?", "STAT:QUES:COND?"):
            word = _number(self._query(query, deadline), "status word")
            if not 0 <= word < 65536:
                raise ValueError("Invalid SCPI status word")
            words.append(int(word))
        return voltage, current, words[0], words[1]


class DummyClient:
    """Off-rig stand-in. It holds an output flag so a press has something to
    move, and it is never mistaken for a supply: every message it produces
    says SIMULATED and every row it writes says `dummy`."""

    identity = "DUMMY,PWR401L,SIMULATED,0"

    def __init__(self):
        self.output_on = 0

    def sample(self, deadline=None):
        return 0.0, 0.0, self.output_on

    def status(self, deadline=None):
        return 0.0, 0.0, 0, 0

    def set_output(self, on):
        self.output_on = 1 if on else 0
        return self.output_on

    def close(self):
        pass


#: Why the HV supply is never written to, said wherever a write is refused.
HV_READ_ONLY = "The HV supply is read-only: nothing is ever written to it"


class HVClient(ReadOnlyClient):
    """The target's 650 V bias supply, a KIKUSUI PWR401H, and read only.

    queezz, 2026-12-18 (relayed by the Mizuno session): "I want to swap HV
    PSU to our Kikusui. Ask ControlUnit to be ready for another one", and
    "Our HV Kikusui is PWR, 650V". The cathode link began read-only
    (owner decision 2026-09-14) and was given its two output presses a day
    later in so many words; this one has had no such word, and its output
    is 650 V on the target. So its allowlist is the eight queries and
    nothing else: `OUTP 0` is refused here before a byte is sent, exactly
    as `VOLT 10` is on the cathode's.
    """

    WRITES = ()
    ALLOWED = ReadOnlyClient.QUERIES
    MODEL = "PWR401H"

    def _check_identity(self, parts):
        super()._check_identity(parts)
        serial = self.config.serial
        if serial and parts[2] != serial:
            raise WrongSupply(f"Expected the KIKUSUI {self.MODEL} serial {serial}")

    def set_output(self, on):
        raise ValueError(HV_READ_ONLY)


class HVDummyClient(DummyClient):
    """The HV supply's off-rig stand-in: zeros, marked SIMULATED, and no
    output to switch."""

    identity = "DUMMY,PWR401H,SIMULATED,0"

    def set_output(self, on):
        raise ValueError(HV_READ_ONLY)


#: Errors that mean the supply's LAN did not answer at all, as against one
#: that answered with something wrong. `socket.timeout` is named beside
#: `TimeoutError` because the rig's Python 3.9 keeps them apart; an
#: unreachable host is the same dead port seen from another angle.
_SILENT_ERRNOS = {
    code for code in (
        getattr(errno, name, None) for name in ("EHOSTUNREACH", "ENETUNREACH", "EHOSTDOWN")
    ) if code is not None
}


def link_did_not_answer(error):
    """Whether a failed write failed because nothing answered on the LAN."""
    if isinstance(error, (TimeoutError, socket.timeout, ConnectionRefusedError)):
        return True
    return isinstance(error, OSError) and error.errno in _SILENT_ERRNOS


def output_failure(on, error, lost_since=None):
    """The sentence a failed press leaves in the Log and on the web page.

    On 2026-10-07 the supply's LAN died at 17:08:59 and stayed dead until
    queezz power-cycled the supply at 18:02 ("LAN LED turned from red to
    green"). His two presses at 17:31 were logged as `FAILED: timed out`,
    which is true and tells a person at the rack nothing to do. A link that
    did not answer is now said in his words, with what to do about it and,
    when the recorder saw the loss, since when; any other failure keeps the
    error as it was raised.
    """
    word = "ON" if on else "OFF"
    if not link_did_not_answer(error):
        return "Kikusui output {} FAILED: {}; manual drive unchanged".format(word, error)
    since = ""
    if lost_since is not None:
        since = " (lost since {})".format(lost_since.strftime("%H:%M"))
    return (
        "Kikusui output {} FAILED: the supply's LAN did not answer{}. Press "
        "OUTPUT on the supply, or power-cycle it to bring its LAN back; the DAC "
        "drive is unchanged.".format(word, since)
    )


def is_output_failure(text):
    """Whether a Log line is a press that failed, in either wording."""
    return str(text).startswith(("Kikusui output ON FAILED: ", "Kikusui output OFF FAILED: "))


def _report_output(message, on, state, dummy):
    """The one sentence a press leaves in the Log, and whether it stuck.

    Said in one place because the recorder's thread and the one-shot helper
    must not word the same event two ways. A readback that does not match
    what was asked for is reported as exactly that — the write went out, the
    supply says otherwise — and never as a confirmation.
    """
    word = "ON" if on else "OFF"
    if dummy:
        message(
            "Kikusui output {} SIMULATED: no supply is connected; "
            "manual drive unchanged".format(word)
        )
        return False
    if state == (1 if on else 0):
        message("Kikusui output {} (confirmed)".format(word))
        return True
    message("Kikusui output {} sent, readback {}".format(word, state))
    return False


def set_output(config, on, message, lost_since=None):
    """The same write with no recorder running: connect, write, read back, close.

    Called on a short daemon thread so the GUI thread never waits on a LAN,
    and it therefore swallows nothing: every ending leaves a line in the Log.
    `lost_since` is when the last recorder saw the LAN go, if one did.
    """
    client = DummyClient() if config.dummy else ReadOnlyClient(config)
    try:
        state = client.set_output(on)
    except Exception as error:  # noqa: BLE001 -- a press must never end silently.
        message(output_failure(on, error, lost_since))
        return False
    finally:
        client.close()
    return _report_output(message, on, state, config.dummy)


class KikusuiLogger:
    """A run-scoped recorder. Loss of LAN never changes an apparatus output.

    It also carries the two presses, because it owns the socket: a request
    from the main thread waits on `_presses` until this thread is between
    polls, and the write and its readback then go out on the connection the
    recorder already has. Nothing here presses anything on its own.
    """

    #: Polls missed in a row before the Log says LOST. With the 5 s retry
    #: that is about ten seconds of silence: the supply switched off, not a
    #: dropped answer.
    LOST_AFTER = 3

    #: What this recorder is called in the Log, its file's prefix and
    #: schema, its thread's name, and what a lost link leaves the supply
    #: doing. The HV supply's recorder (`HVLogger`) says its own.
    LABEL = "Kikusui"
    PREFIX = "kikusui_"
    SCHEMA = "controlunit-kikusui/v2"
    THREAD = "Kikusui telemetry"
    DRIVE = "manual drive unchanged"
    #: Whether the file waits for the supply's first answer. The cathode's
    #: is opened at Start, as it always was.
    LAZY_FILE = False
    #: Set on this recorder's own thread to end its polling for the run;
    #: the cathode's never is.
    _given_up = False

    COLUMNS = (
        "date", "logger_elapsed_s", "query_ms", "voltage_v", "current_a",
        "output_on", "commanded_cathode_mv", "plasma_target_a", "status",
        "error", "identity",
        # Appended in v2 (2026-11-13), so no earlier column moves.
        "voltage_setting_v", "current_setting_a", "oper_cond", "ques_cond",
    )

    def __init__(self, config, adc_path, message, context=dict, client=None):
        self.config = config
        adc_path = Path(adc_path)
        self.adc_name = adc_path.name
        self.path = adc_path.with_name(self.PREFIX + adc_path.stem.removeprefix("cu_") + ".csv")
        self.message = message
        self.context = context
        self.client = client or self._client_for(config)
        self.stopping = threading.Event()
        #: Presses waiting for this recorder's own thread, oldest first. Any
        #: thread may put one here; only this recorder's thread takes them,
        #: which is what keeps two threads off one socket. A request that
        #: arrives mid-poll simply waits for the poll to finish.
        self._presses = queue.Queue()
        #: One wait to interrupt, for both a stop and a press: without it a
        #: press during an outage would sit through the whole retry delay.
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._latest = {"status": "connecting"}
        self._received_at = None
        #: When this recorder last logged the LAN LOST, cleared when it came
        #: BACK; a failed press says it. Written by this thread, read by any
        #: under `_lock`.
        self._lost_since = None
        self.thread = threading.Thread(target=self._run, name=self.THREAD, daemon=True)

    @staticmethod
    def _client_for(config):
        return DummyClient() if config.dummy else ReadOnlyClient(config)

    def _context_row(self):
        """The cathode's software command and PID target, beside each row."""
        context = self.context()
        return {
            "commanded_cathode_mv": context.get("cathode_mv", ""),
            "plasma_target_a": context.get("plasma_a", ""),
        }

    def _header_extra(self):
        """Header lines after the cathode's own, without their `# `."""
        return []

    def _poll_failed(self, error):
        """A poll that got no measurement; the outage rules are `_run`'s."""

    def _connected_words(self, status):
        return f"{self.LABEL} telemetry connected ({status})"

    def snapshot(self):
        """Copy recorded telemetry, withholding measurements once they are stale."""
        with self._lock:
            result = self._latest.copy()
            received = self._received_at
        age = None if received is None else max(0, time.monotonic() - received)
        expires = self.config.interval_s + self.config.timeout_s + 0.5
        if result["status"] in ("ok", "dummy") and age > expires:
            result = {"status": "stale"}
        result.update(age_s=age, stale_after_s=expires, file=str(self.path))
        return result

    def lost_since(self):
        """When the LAN was last seen lost, or None while it answers."""
        with self._lock:
            return self._lost_since

    def _publish(self, row, received=None):
        with self._lock:
            self._latest = row.copy()
            self._received_at = received

    def start(self):
        self.thread.start()

    def request_output(self, on):
        """Ask this recorder's thread for the one write. Any thread may call.

        Returns whether there is a live thread to carry it, so a caller whose
        press has nowhere to go can open its own short-lived connection
        rather than believe a press nothing will ever send. A request that
        makes it onto the queue is always answered in the Log: if the thread
        ends first, its own shutdown says the press was not sent.
        """
        if self.stopping.is_set() or not self.thread.is_alive():
            return False
        self._presses.put(bool(on))
        self._wake.set()
        return True

    def _drop_pending(self, why):
        """No press is ever lost in silence, not even to a shutdown."""
        while True:
            try:
                on = self._presses.get_nowait()
            except queue.Empty:
                return
            self.message(
                "Kikusui output {} FAILED: {}; manual drive unchanged".format(
                    "ON" if on else "OFF", why
                )
            )

    def _wait(self, seconds):
        """Sleep between polls, and wake at once for a stop or a press."""
        self._wake.wait(max(0.01, seconds))
        self._wake.clear()

    def stop(self):
        self.stopping.set()
        self._wake.set()
        self.client.close()  # Interrupt a connected recv; connect has a bounded timeout.
        self.thread.join(self.config.timeout_s + 0.5)
        return not self.thread.is_alive()

    def _stamp(self, row, before, started):
        """The three time columns every row carries, written in one place."""
        now = time.monotonic()
        row.update(
            date=datetime.datetime.now().astimezone().isoformat(timespec="microseconds"),
            logger_elapsed_s=round(now - started, 6),
            query_ms=round((now - before) * 1000, 3),
        )
        return now

    def _write_press(self, on, started):
        """Carry out one press here, on the socket this thread already owns.

        It is a row of its own in the sidecar, with the readback in
        `output_on` and no voltage or current: the supply was switched, not
        measured, and an event row must never look like a measurement. A
        failure leaves manual drive exactly as it was — the DAC is a
        different wire — and says so.
        """
        before = time.monotonic()
        word = "on" if on else "off"
        row = self._context_row()
        try:
            answered = self.client.set_output(on)
            row.update(
                output_on=answered,
                status="output_" + word,
                identity=self.client.identity,
            )
            _report_output(self.message, on, answered, self.config.dummy)
        except (OSError, ValueError, UnicodeError) as error:
            self.client.close()
            row.update(status="output_{}_failed".format(word), error=str(error)[:240])
            self.message(output_failure(on, error, self.lost_since()))
        return row, self._stamp(row, before, started)

    def _read_status(self, row, deadline=None):
        """Add the supply's settings and status words to a measured row, and
        say in the Log what a person would want to know of them.

        The measurements stand whatever happens here: a status query that
        fails leaves its four columns empty for this poll and closes the
        socket, since a reply may still be on its way. A link that failed
        (`OSError`, a timeout among them) is the LAN, and the next poll asks
        again. An answer that could not be read is the supply; after
        `STATUS_UNDERSTOOD_AFTER` of those in a row the settings are not
        asked for again this run, said once, rather than costing every
        later poll a reconnection. 4.30.0 gave up on the first failure of
        either kind, and logged one that a Stop had caused.

        `deadline` is the poll's, shared with `sample`.
        """
        read = getattr(self.client, "status", None)
        if self._status_unreadable or read is None:
            return
        try:
            setting = read(deadline)
        except OSError:
            self.client.close()
            return
        except (ValueError, UnicodeError, OverflowError) as error:
            self.client.close()
            self._status_misread += 1
            if self._status_misread < STATUS_UNDERSTOOD_AFTER:
                return
            self._status_unreadable = True
            if not self.stopping.is_set():
                self.message(
                    f"{self.LABEL} settings not readable ({str(error)[:120]}); "
                    "measurements continue without them"
                )
            return
        self._status_misread = 0
        volts, amperes, operation, questionable = setting
        row.update(voltage_setting_v=volts, current_setting_a=amperes,
                   oper_cond=operation, ques_cond=questionable)
        last, self._last_status = self._last_status, setting
        label = self.LABEL
        if last is None:
            self.message(
                f"{label} settings: {volts:g} V, {amperes:g} A"
                + (f"; questionable status {questionable}" if questionable else "")
            )
            return
        if volts != last[0]:
            self.message(f"{label} voltage setting changed from {last[0]:g} V to {volts:g} V")
        if amperes != last[1]:
            self.message(f"{label} current setting changed from {last[1]:g} A to {amperes:g} A")
        if questionable != last[3]:
            self.message(
                f"{label} questionable status {questionable}: a protection or alarm"
                " condition; see the supply's panel" if questionable
                else f"{label} questionable status cleared"
            )

    def _open_file(self):
        """The run's sidecar, its header written; the Log names it."""
        # Never overwrite a previous telemetry file, even for a same-second restart.
        target = self.path.open("x", newline="", encoding="utf-8")
        try:
            target.write(f"# schema: {self.SCHEMA}\n")
            target.write(f"# software: ControlUnit {__version__}\n")
            target.write(f"# adc_file: {self.adc_name}\n")
            target.write(f"# interval_s: {self.config.interval_s}\n")
            target.write(f"# timeout_s: {self.config.timeout_s}\n")
            target.write(f"# retry_s: {self.config.retry_s}\n")
            target.write("# date: local receipt time with UTC offset; queries are sequential\n")
            for line in self._header_extra():
                target.write(f"# {line}\n")
            writer = csv.DictWriter(target, fieldnames=self.COLUMNS)
            writer.writeheader()
            target.flush()
        except BaseException:
            target.close()
            raise
        self.message(f"{self.LABEL} telemetry file: {self.path.name}")
        return target, writer

    def _run(self):
        started = time.monotonic()
        state = None
        #: The last settings and status words read, how many polls in a row
        #: answered them unreadably, and whether this run has given up
        #: asking for them (see `_read_status`).
        self._last_status = None
        self._status_misread = 0
        self._status_unreadable = False
        #: Polls missed in a row, and what the Log was last told.
        failures, said = 0, None
        #: The file, once there is one: at Start for the cathode, at the
        #: supply's first answer for a recorder with `LAZY_FILE`.
        target = writer = None
        try:
            if not self.LAZY_FILE:
                target, writer = self._open_file()
            while not self.stopping.is_set():
                # A press first, between polls: one thread, one socket,
                # and a request that arrived mid-poll has waited for it.
                while not self.stopping.is_set():
                    try:
                        pressed = self._presses.get_nowait()
                    except queue.Empty:
                        break
                    press, at = self._write_press(pressed, started)
                    writer.writerow(press)
                    target.flush()
                    self._publish(press, at)
                if self.stopping.is_set():
                    break
                before = time.monotonic()
                # One budget for the poll's eight queries, the settings'
                # four included: they share the measurements' deadline.
                deadline = before + self.config.timeout_s
                row = self._context_row()
                try:
                    voltage, current, output = self.client.sample(deadline)
                    row.update(voltage_v=voltage, current_a=current, output_on=output)
                    status = "dummy" if self.config.dummy else "ok"
                    row.update(status=status, identity=self.client.identity)
                except (OSError, ValueError, UnicodeError, OverflowError) as error:
                    self.client.close()
                    status = "unavailable"
                    # No retained voltage/current/output flag is ever reused here.
                    row.update(status=status, error=str(error)[:240])
                    self._poll_failed(error)
                if self._given_up:
                    break
                # The row's time is the measurement's: stamped before the
                # settings are asked for, so `date` and `query_ms` say
                # when the volts and amperes were read, not the settings.
                now = self._stamp(row, before, started)
                if target is None and status != "unavailable" and not self.stopping.is_set():
                    target, writer = self._open_file()
                if status != "unavailable":
                    self._read_status(row, deadline)
                if self.stopping.is_set():
                    break
                # An outage is one row, its first: the supply is switched
                # off whenever it is not in use, and a row every retry
                # through a pump-down is a file of nothing (queezz,
                # 2026-10-21: "A perfect noise"). The next measured row
                # is where it ended. The Log says LOST only once the
                # supply has missed `LOST_AFTER` polls in a row, and BACK
                # only after a LOST, so a blip on a flapping LAN (ten
                # LOST/BACK pairs in two minutes on 2026-10-19) is a row
                # in the file and nothing in the Log. A recorder whose
                # supply has not yet answered has no file, and says
                # nothing of an outage it never saw begin.
                failures = failures + 1 if status == "unavailable" else 0
                if failures <= 1 and target is not None:
                    writer.writerow(row)
                    target.flush()
                self._publish(row, now)
                if failures == 1:
                    with self._lock:
                        self._lost_since = datetime.datetime.now()
                if failures == self.LOST_AFTER and target is not None:
                    self.message(
                        f"{self.LABEL} telemetry LOST: no answer {failures} times"
                        " (supply off, or its LAN down); measurements"
                        f" unavailable; {self.DRIVE}; checking"
                        f" every {self.config.retry_s:g} s"
                    )
                    said = "lost"
                elif not failures:
                    if state == "unavailable":
                        with self._lock:
                            self._lost_since = None
                    if said == "lost":
                        self.message(f"{self.LABEL} telemetry BACK: recording fresh measurements")
                    elif said != status:
                        self.message(self._connected_words(status))
                    said = status
                state = status
                delay = self.config.retry_s if status == "unavailable" else self.config.interval_s
                # No catch-up bursts; a slow poll reduces only this recorder's cadence.
                self._wait(delay - (time.monotonic() - before))
        except Exception as error:  # noqa: BLE001 -- Report any recorder failure, never lose it silently.
            self.message(f"{self.LABEL} recording STOPPED: {error}; {self.DRIVE}")
        finally:
            if target is not None:
                # A full disk fails the close's own flush as well; the rest
                # of this block must still run, as it did when the file was
                # a `with` (review of 2026-12-18).
                try:
                    target.close()
                except OSError:
                    pass
            self.client.close()
            self._publish({"status": "stopped"})
            # A press queued in the instant this thread was ending is told so,
            # rather than disappearing with the thread that was to send it.
            self._drop_pending("the telemetry recorder stopped first")


class HVLogger(KikusuiLogger):
    """The HV supply's recorder: the cathode's, read only, and quiet until
    the supply answers.

    Everything a poll does is the cathode recorder's own — the eight
    queries on one deadline, an outage written as its first row, LOST after
    three misses and BACK after a LOST, a changed setting said once — with
    four differences. Its file is `hv_<stamp>.csv`, so nothing that reads
    `kikusui_*.csv` ever picks it up. The file is opened at the supply's
    first answer, not at Start: the supply is switched off whenever the
    target is not biased, and a run with it off leaves no file and no line
    (queezz on the current box, 2026-12-13: "if it's not running or wired,
    we don't get noisy errors or empty columns"). It has no cathode
    context columns. And it carries no press at all: `HVClient` cannot
    write, and `request_output` refuses before anything is queued.

    One thing is said even before the supply has answered: an address that
    answers as another instrument. That is the cathode supply or a second
    PWR401H behind a lease that moved, and silence would hide it.
    """

    LABEL = "HV Kikusui"
    PREFIX = "hv_"
    SCHEMA = "controlunit-kikusui-hv/v1"
    THREAD = "HV Kikusui telemetry"
    DRIVE = "nothing here drives it"
    LAZY_FILE = True

    COLUMNS = tuple(
        name for name in KikusuiLogger.COLUMNS
        if name not in ("commanded_cathode_mv", "plasma_target_a")
    )

    def __init__(self, config, adc_path, message, client=None):
        super().__init__(config, adc_path, message, client=client)
        #: Whether the file exists yet: `/api/state` names it only then.
        self._opened = False

    @staticmethod
    def _client_for(config):
        return HVDummyClient() if config.dummy else HVClient(config)

    def _context_row(self):
        return {}

    def _header_extra(self):
        serial = getattr(self.config, "serial", "")
        return [
            "supply: KIKUSUI {}{}, read only: no write is ever sent".format(
                HVClient.MODEL, f" serial {serial}" if serial else ""),
            "voltage_v, current_a: the supply's own MEAS answers, no digit added;"
            " at mA the resolution is its meter's, not yet measured",
        ]

    def _open_file(self):
        opened = super()._open_file()
        self._opened = True
        return opened

    def snapshot(self):
        result = super().snapshot()
        if not self._opened:
            result["file"] = ""
        return result

    def _connected_words(self, status):
        return f"{self.LABEL} telemetry connected ({status}): {self.client.identity}"

    def _poll_failed(self, error):
        """Another instrument on the address ends this recorder's polling
        for the run, said once. Asking it again every `retry_s` would open a
        second SCPI connection to it each time, and when it is the cathode
        supply, whose recorder holds its own, that is not a thing to keep
        doing for a whole run. The address is read at Start, so a corrected
        `kikusui_hv.yml` needs a Stop and a Start anyway."""
        if not isinstance(error, WrongSupply) or self.stopping.is_set():
            return
        self._given_up = True
        answered = getattr(self.client, "answered", "") or "nothing readable"
        self.message(
            f"{self.LABEL} not read further this run: {self.config.host} answered as"
            f" {ascii(answered)} ({error}); check kikusui_hv.yml, then Stop and Start"
        )

    def request_output(self, on):
        raise ValueError(HV_READ_ONLY)
