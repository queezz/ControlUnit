"""The web view that stands beside the Qt window.

A Flask application on a daemon thread inside the ControlUnit process. It
never imports PyQt and never touches a worker: it reads a small locked status
record the Qt main thread keeps up to date, asks the two neighbouring
services how they are, and — for the Control tab — appends checked commands
to a queue the main thread drains on its own timer.

Four tabs are served. Live is the rig's values and three strip charts; Control
starts and stops a run and sets what the rig holds; Log is the same message
log the Qt Log dock shows; Lab is the three services of the lab ensemble and
how each is started.

Reading is open to anyone on the lab network. Setting needs a name chosen in
the browser, the Remote switch turned on beside the rig's own screen so that
gas flow and cathode current never move past a person who is not there, the
lab's word where the machine serving the page holds one, and control of the
rig, which the first browser to send a setter holds and a second person takes
over in the open. Stopping every output is the one exception and is always
allowed.
"""

import logging
import math
import threading

from flask import Flask, jsonify, make_response, render_template, request

from controlunit._version import __version__
from controlunit.web import commands as command_desk
from controlunit.web import fence as fence_line
from controlunit.web import neighbours as neighbourhood
from controlunit.web import roster as people_list
from controlunit.web.status import (
    CATHODE_PEN,
    CURRENTBOX_PEN,
    HV_PEN,
    MAX_POINTS,
    RigStatus,
    SERVICE,
    ZERO_CHANNELS,
    health_body,
    state_body,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4187

#: Where this program runs and how it is started there. ControlUnit starts
#: with its own GUI: the rig's desktop shortcut calls the launcher kept in
#: the repository, and `--web` rides along with it. There is no `lab
#: controlunit` on the Pi, so the card never offers one (owner report
#: 2026-09-07, relayed from PIHTI Log).
SELF_WHERE = "on the rig, beside its own screen"
SELF_START_HOW = (
    "From the rig's own screen: the desktop shortcut starts the whole "
    "program, web view included."
)
SELF_START = "scripts/run_controlunit.sh"

#: What a card says under Start when its neighbours file gave a command and
#: no words for it. Meaning still leads; the line stays behind the toggle.
START_FALLBACK = "Started by a command on its own machine."

#: What each state means, three or four plain words each. The Lab tab's one
#: context card renders it beside the same chip the cards wear, and it
#: appears nowhere else on the surface: a data surface states, and one card
#: teaches for the whole page (fleet's WEBUI.md, "Structure teaches; text
#: states"). Short and parallel on purpose — the owner asked to see the
#: whole legend at a glance, and reads it beside people whose English is a
#: second language (owner report 2026-09-07, "too long and too quiet").
STATE_LEGEND = (
    ("ok", "answered, working"),
    ("degraded", "answered, not fully working"),
    ("down", "answered, or nothing at that port"),
    ("unreachable", "nothing answered from here"),
    ("not configured", "no address on this machine"),
    ("checking", "asking now, no answer yet"),
)

#: The live window choices, the same ones the Qt control dock offers.
WINDOWS = (
    ("20 s", 20),
    ("1 m", 60),
    ("5 m", 300),
    ("15 m", 900),
    ("30 m", 1800),
    ("1 h", 3600),
    ("2 h", 7200),
    ("Full", 0),
)
DEFAULT_WINDOW = 300

#: The six signals the rig's own graph draws, in its own pen colours, so a
#: curve has one colour on the rig's screen and on a laptop (the Qt graph's
#: `pens`; a test holds the two equal).
PENS = (
    ("Ip", "#8d3de3"),
    ("Pu", "#c9004d"),
    ("Pu2", "#3b82f6"),
    ("Pd", "#6ac600"),
    ("Bu", "#ffb405"),
    ("Bd", "#00a3af"),
)

#: The colour every drawable curve is drawn in, the six ADC pens plus the
#: cathode supply's two. The page carries this rather than `PENS`, which is
#: the readout strip's own list and has six cards in it.
CURVE_PENS = PENS + (("Ic", CATHODE_PEN), ("Uc", CATHODE_PEN))

#: The three strip charts, each with the channels it draws and how tall it
#: stands. One list rather than three blocks of markup, so a panel's
#: channels are named once and its own legend cannot drift from what its
#: canvas actually draws: `(id, title, channels, height, span role)`.
#:
#: Three panels and not one, because one pressure axis could not serve both
#: kinds of gauge — the ion gauges cross decades and want a log axis, the
#: Baratrons sit in a narrow band and want a linear one.
PANELS = (
    ("chart-plasma", "Plasma current, A", ("Ip", "Ic"), 220, "span-plasma"),
    ("chart-ig", "Ion gauges, Torr", ("Pu", "Pu2", "Pd"), 200, "span-ig"),
    ("chart-bar", "Baratrons, Torr", ("Bu", "Bd"), 200, "span-bar"),
)

#: The curves a panel draws against its own right-hand axis instead of the
#: panel's left one. The cathode's filament current runs to tens of amperes
#: while the plasma current sits at tenths of one, so on a single axis Ip is
#: a flat line at the floor — the very reading the second curve was added to
#: make legible (owner ask 2026-09-15: "so it'll be obvious when plasma is
#: on… is it the Hall sensor drifting or the plasma died").
RIGHT_AXIS = {"chart-plasma": ("Ic",)}

#: The Plasma current panel's own left-axis choice, in its legend row beside
#: the curve pills, in the same shape the pressure panels' log/lin pair
#: wears (owner ask 2026-09-15: "plasma current when constant shows the
#: noise instead of 0–1 or 0–3 A. Need some axis control, if possible").
#: `auto` is the autoscale this page has always had; the two fixed choices
#: pin the axis to exactly that range, floor at zero, so a steady 0.79 A
#: discharge reads as a steady 0.79 A discharge rather than as ±0.02 A of
#: noise filling the panel. A negative unzeroed reading simply sits below
#: the floor and is clipped, which is honest. Nothing recorded changes, and
#: the choice is remembered per browser like every other view choice.
#: `Ic`'s right-hand axis is not touched by it and autoscales on its own.
PLASMA_SCALES = (
    ("auto", "auto"),
    ("0-1", "0–1 A"),
    ("0-3", "0–3 A"),
)
DEFAULT_PLASMA_SCALE = "auto"

#: What the Live tab shows, as a whole shape rather than a curve at a time
#: (queezz, 2026-09-07: "Mode. Monitor: plots only, even hide the rails.
#: Only keep some indicator pills about status and all").
#:
#: `normal` is the page as it has always been. `monitor` is for the second
#: laptop propped up beside the rig: the tab bar and both rails step out of
#: the way, the charts take the whole width, and the two pills stay where
#: they are, because whether the rig is holding gas is the one thing that
#: screen exists to say. The rails come back as edge drawers.
#:
#: A mode is in the address, so a screen can be bookmarked in the shape it
#: is wanted in, and the server renders it on the first paint.
MODES = (
    ("operate", "Operate"),
    ("observe", "Observe"),
    ("monitor", "Monitor"),
)
DEFAULT_MODE = "operate"


def clean_mode(asked):
    """The mode named in the address, or the ordinary page.

    Anything unknown is the ordinary page rather than an error: a mistyped
    bookmark should still show the rig.
    """
    wanted = str(asked or "").strip().lower()
    if wanted == "normal":
        return "observe"  # Existing read-only bookmarks.
    for name, _label in MODES:
        if name == wanted:
            return name
    return DEFAULT_MODE


#: Which curves a preset shows, and so which panels have anything to draw
#: (the Commander's 2026-09-07 suggestion, built 2026-09-08). A preset is
#: nothing but a named set of the per-curve switches 4.5.0 put in each
#: chart's own legend: it changes what this browser draws and never what the
#: rig records, and it is remembered per browser like every other choice in
#: that rail.
#:
#: The two lists are this session's reading of the rig and are recorded in
#: `.agents/directions.md` for queezz to correct. Vacuum is pumping and leak
#: hunting: both ion gauges and both Baratrons, and no current chart. Plasma
#: is a discharge running: the current, and the Baratrons that read the gas
#: pressure a discharge actually sits at — the ion gauges are a vacuum
#: instrument and are off scale or switched off by then.
#: `Ic` joins the two presets a discharge is watched from and stays out of
#: Vacuum, which is pumping and leak hunting with the cathode cold.
PRESETS = (
    ("all", "All", ("Ip", "Ic", "Pu", "Pu2", "Pd", "Bu", "Bd")),
    ("vacuum", "Vacuum", ("Pu", "Pu2", "Pd", "Bu", "Bd")),
    ("plasma", "Plasma", ("Ip", "Ic", "Bu", "Bd")),
)


#: The tabs, in bar order. A tab with no endpoint is named and not built.
TABS = (
    ("log", "Log", "log"),
    ("lab", "Lab", "lab"),
)

#: The name a browser carries, so the log can say who asked for a setpoint.
#: A label, never an identity: it proves nothing and is not a credential.
ACTOR_COOKIE = "actor"
ACTOR_MAX_AGE = 60 * 60 * 24 * 30

#: The lab's word this browser has typed, where the machine serving the page
#: asks for one. It is carried rather than proved: a fence one may walk over,
#: kept for the same thirty days as the name, and never anybody's password.
FENCE_COOKIE = "fence"

#: The Control tab's own groups, in operating order. The right rail's index
#: is built from this, so the page cannot promise a section it does not have.
#: Acting as is the sixth since 4.6.0, when the name and the lab's word moved
#: from the left rail into the foot of the faceplate they open.
SECTIONS = (
    ("sec-acquisition", "Acquisition"),
    ("sec-gas", "Gas flow"),
    ("sec-plasma", "Cathode"),
    ("sec-gauge", "Gauge and sync"),
    ("sec-baselines", "Baselines"),
    ("sec-who", "Acting as"),
)

#: The two gas lines, by the gas each carries on this rig.
GASES = ((1, "H₂"), (2, "O₂"))


#: Which of the two neighbours keeps the lab's list of names: the journal.
#: The roster lives in the Obsidian vault on the office PC, and PIHTI Log
#: serves it at `/api/roster` on the same origin this rig already asks
#: `/api/health` of (its 0.38.0, letter `20260907-2e0205ef-f3c730`).
ROSTER_SOURCE = "pihti-log"


def _roster_follower(mirror):
    """Refresh this machine's copy of the names whenever the journal answers.

    Handed to the neighbour board as its `after_health`, so the ask rides on
    the probe the board already makes and never keeps a beat of its own.
    Every neighbour but the one that serves a roster is ignored here.
    """

    def follow(alias, url):
        if alias == ROSTER_SOURCE:
            mirror.refresh(url)

    return follow


def create_app(
    status=None, board=None, commands=None, roster=None, fence=None, mirror=None
):
    """Build the application.

    `status` is the record the Qt thread writes; `commands` is the queue it
    drains. Without a queue the Control tab still renders and every setter
    answers 409, which is what a test client and a read-only run both want.
    `roster` is the lab's list of operator names, when this machine has a
    copy of one; without it the Acting-as field is free text, as before.
    `mirror` keeps that copy up from the journal over the LAN, and rides on
    the neighbour probe rather than on a timer; a caller that brings its own
    `board` brings its own arrangement, and none is wired in for it.
    `fence` is the lab's word, when this machine holds one; a machine that
    holds none has no fence and every route behaves as it always has.
    """
    rig = status if status is not None else RigStatus()
    names_copy = mirror if mirror is not None else people_list.RosterMirror()
    services = (
        board
        if board is not None
        else neighbourhood.NeighbourBoard(after_health=_roster_follower(names_copy))
    )
    desk = commands if commands is not None else command_desk.CommandQueue()
    people = roster if roster is not None else people_list.Roster()
    barrier = fence if fence is not None else fence_line.Fence()

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    app.config["RIG_STATUS"] = rig
    app.config["NEIGHBOUR_BOARD"] = services
    app.config["COMMAND_QUEUE"] = desk
    app.config["ROSTER"] = people
    app.config["ROSTER_MIRROR"] = names_copy
    app.config["FENCE"] = barrier

    @app.after_request
    def freshness_and_safety(response):
        # One freshness contract for the whole surface: nothing is stored, so
        # new markup never meets a stale stylesheet after an upgrade.
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.context_processor
    def page_constants():
        # Every page renders in the ordinary shape unless its own route says
        # otherwise, so `data-mode` is never absent from the body.
        return {"app_version": __version__, "tabs": TABS, "page_mode": DEFAULT_MODE}

    def self_row():
        report = health_body(rig, __version__)
        return {
            "alias": SERVICE,
            "name": neighbourhood.DISPLAY_NAMES[SERVICE],
            "url": request.host_url.rstrip("/") if request else "",
            "state": report["status"],
            "version": report["version"],
            "detail": report["detail"],
            "where": SELF_WHERE,
            "start_how": SELF_START_HOW,
            "start": SELF_START,
        }

    def board_rows():
        """The three services, in the ensemble's own order on every machine.

        Diagram, PIHTI Log, ControlUnit — this service last, not first
        (owner direction 2026-09-07, from the three boards side by side:
        "they should be identical"). A person who learned the board on the
        journal finds the same card in the same place here; the only thing
        that changes between the three is which card says you are reading it.
        """
        rows = list(services.neighbours())
        rows.append(self_row())
        for row in rows:
            row["here"] = row["alias"] == SERVICE
            # Every row carries both start facts, so neither the template
            # nor the page has to ask whether a key is there before it can
            # decide what the card says.
            row.setdefault("where", "")
            row.setdefault("start_how", "")
            row.setdefault("start", "")
            row.setdefault("opens_at", "")
        return rows

    def who_is_asking():
        """The name this browser carries and the address it is asking from."""
        return (
            command_desk.clean_actor(request.cookies.get(ACTOR_COOKIE)),
            request.remote_addr or "",
        )

    def control_now():
        """Who holds control, and whether that is the browser asking.

        A page cannot tell its own address from a response — nothing here
        carries one except the holder line, which is the whole point of it —
        so whether the reader is the holder is answered here rather than
        compared there.
        """
        actor, origin = who_is_asking()
        body = desk.control.read()
        body["mine"] = desk.control.held_by(actor, origin)
        body["line"] = command_desk.holder_sentence(body)
        return body

    def fence_now():
        """Whether this machine asks for the lab's word, and whether this
        browser has typed it. Answered here for the same reason
        `control.mine` is: a page cannot see its own cookies, so the rig
        says where the reader stands rather than the page guessing.
        """
        word = barrier.word()
        if not word:
            return {"needed": False, "passed": False}
        carried = request.cookies.get(FENCE_COOKIE) if request else None
        return {"needed": True, "passed": str(carried or "").strip() == word}

    def fence_refusal(kind, value=None):
        """Why the lab's word stands in the way, or an empty string.

        It gates exactly what the switch gates — every locked kind and the
        taking of control — and nothing else. **Stop all outputs is never
        fenced**, and neither is the supply's output *off*: a person who can
        see the rig must be able to zero it and to open its output, whether
        or not they have been told a word. Switching the output *on* is a
        setter, and is fenced with the rest of them.
        """
        if not command_desk.is_locked(kind, value) and kind != "take_over":
            return ""
        standing = fence_now()
        if standing["needed"] and not standing["passed"]:
            return command_desk.NO_FENCE_WORD
        return ""

    def refuse(kind, value, answer, code, logged=None):
        """Answer a refused press, and leave its Log line for the main thread.

        The browser is told `answer`. The Log is told `logged` when the two
        differ: the lock names both people there, and the lab's word says
        only whether one was carried, never what. Nothing here writes the
        log; the line waits on the desk (`commands.RefusalLog`) for the main
        thread's drain, and the same refusal from the same address is
        written once a minute.
        """
        actor, origin = who_is_asking()
        try:
            desk.refusals.note(kind, value, actor, origin, logged or answer)
        except Exception:  # noqa: BLE001 -- a Log line never changes an answer
            pass
        return jsonify({"reason": answer}), code

    def gate_words(answer, actor, origin):
        """The Log's words for a refusal `commands.refusal` gave: the switch
        as the browser was told it, the lock with both people named."""
        if answer == command_desk.NO_REMOTE:
            return answer
        return command_desk.not_holder(actor, origin, desk.control.read())

    def fence_words():
        """The Log's words for the lab's word: whether this browser carried
        one, never what it carried."""
        carried = str(request.cookies.get(FENCE_COOKIE) or "").strip()
        return command_desk.FENCE_WRONG if carried else command_desk.FENCE_NOT_TYPED

    def page_state():
        return state_body(
            rig,
            __version__,
            control=control_now(),
            fence=fence_now(),
            roster=names_copy.report(),
        )

    # -- pages ---------------------------------------------------------------

    @app.route("/")
    def live():
        return control()

    @app.route("/control")
    def control():
        actor = command_desk.clean_actor(request.cookies.get(ACTOR_COOKIE))
        actor_options = [(command_desk.clean_actor(name), name) for name in people.names()]
        actor_label = next((label for value, label in actor_options if value == actor), actor)
        state = page_state()
        return render_template(
            "live.html",
            active="live",
            modes=MODES,
            page_mode=clean_mode(request.args.get("mode")) if request.path == "/" else "operate",
            windows=WINDOWS,
            default_window=DEFAULT_WINDOW,
            pens=PENS,
            curve_pens=CURVE_PENS,
            panels=PANELS,
            pen_colour=dict(CURVE_PENS),
            cathode_pen=CATHODE_PEN,
            box_pen=CURRENTBOX_PEN,
            box_seen=bool(state["currentbox"]["seen"]),
            hv_pen=HV_PEN,
            hv_seen=bool(state["hv"]["seen"]),
            right_axis=RIGHT_AXIS,
            plasma_scales=PLASMA_SCALES,
            default_plasma_scale=DEFAULT_PLASMA_SCALE,
            presets=PRESETS,
            state=state,
            sections=SECTIONS,
            gases=GASES,
            zero_channels=ZERO_CHANNELS,
            gauges=command_desk.GAUGES,
            gauge_places=command_desk.GAUGE_PLACES,
            gauge_modes=command_desk.GAUGE_MODES,
            gauge_range=range(
                command_desk.GAUGE_RANGE_LOW, command_desk.GAUGE_RANGE_HIGH + 1
            ),
            mfc_max=command_desk.MFC_MAX_MV,
            plasma_max=command_desk.PLASMA_MAX_A,
            cathode_max=command_desk.CATHODE_MAX_MV,
            sampling_choices=command_desk.sampling_choices(),
            actor=actor,
            actor_label=actor_label,
            actor_options=actor_options,
            actor_values=[value for value, _ in actor_options],
            roster_names=people.names(),
        )

    @app.route("/log")
    def log():
        return render_template(
            "log.html",
            active="log",
            state=page_state(),
            log=rig.log_since(0),
        )

    @app.route("/lab")
    def lab():
        return render_template(
            "lab.html",
            active="lab",
            services=board_rows(),
            checked_at=services.checked_at(),
            legend=STATE_LEGEND,
            start_fallback=START_FALLBACK,
        )

    # -- the ensemble's contract --------------------------------------------

    @app.route("/api/health")
    def health():
        return jsonify(health_body(rig, __version__))

    @app.route("/api/neighbours")
    def neighbours():
        """The three services, and when this machine last heard back.

        `?fresh=1` is the "Ask again now" press: it throws the cached answer
        away and answers immediately with `checking` rows while the probe it
        started runs behind the reply. Like every other read of this route it
        never waits for the LAN, so a press cannot hang the page it was
        pressed on.
        """
        if request.args.get("fresh") not in (None, "", "0"):
            services.invalidate()
        return jsonify(
            {"services": board_rows(), "checked_at": services.checked_at()}
        )

    # -- what the Live and Log tabs poll ------------------------------------

    @app.route("/api/state")
    def state():
        return jsonify(page_state())

    @app.route("/api/series")
    def series():
        """The ring, by span or by what a browser has not seen yet.

        `since` is the Live tab's steady state: it fills its own history
        from the ring once and then asks only for samples newer than the
        newest stamp it holds, so a page left open all afternoon costs the
        Pi a handful of rows per poll. `window` is unchanged and still
        answers anyone who sends it; `since` wins when both arrive.
        """
        window = _bounded_int(request.args.get("window"), DEFAULT_WINDOW, 0, 10**7)
        points = _bounded_int(request.args.get("points"), MAX_POINTS, 2, MAX_POINTS)
        since = _epoch(request.args.get("since"))
        body = rig.series(
            window_seconds=window, max_points=points, since=since
        )
        body["window"] = window
        body["since"] = since
        return jsonify(body)

    @app.route("/api/log")
    def log_lines():
        since = _bounded_int(request.args.get("since"), 0, 0, 10**12)
        return jsonify(rig.log_since(since))

    # -- what the Control tab sends -----------------------------------------

    @app.route("/api/roster")
    def roster_names():
        """The lab's operator names, so a page can refresh without a reload."""
        return jsonify({"names": people.names()})

    @app.route("/api/identify", methods=["POST"])
    def identify():
        """Remember, in this browser, the name to write beside a command.

        A name is a label for the log and never a credential, so a machine
        with no roster takes whatever was typed, exactly as before. Where
        there *is* a roster the field offers it, and a name that is not on it
        is refused — not to keep anyone out, but so the lab's logs spell one
        person one way. The comparison is between cleaned names, so a roster
        entry that `clean_actor` would shorten still matches itself.
        """
        name = command_desk.clean_actor(_json_body().get("name"))
        if not name:
            return jsonify({"reason": "type a name first"}), 400
        known = [command_desk.clean_actor(person) for person in people.names()]
        if known and name not in known:
            return jsonify({"reason": "choose a name from the lab's roster"}), 400
        answer = make_response(jsonify({"actor": name}))
        answer.set_cookie(
            ACTOR_COOKIE,
            name,
            max_age=ACTOR_MAX_AGE,
            samesite="Lax",
            httponly=True,
        )
        return answer

    @app.route("/api/fence", methods=["POST"])
    def fence_word():
        """Pass the lab's word once, and carry it in this browser after.

        A machine with no word says so and stores nothing, so a browser may
        always ask and a page always knows where it stands. A wrong word is
        `403` and nothing else happens: the failed try is not written to the
        message log, because the log belongs to the Qt main thread and this
        is the web thread — and because a stranger's typing is not worth a
        line beside the gas flows.
        """
        word = barrier.word()
        if not word:
            return jsonify({"fenced": False})
        if not barrier.opens(_json_body().get("word")):
            return jsonify({"reason": command_desk.WRONG_FENCE_WORD}), 403
        answer = make_response(jsonify({"fenced": True}))
        answer.set_cookie(
            FENCE_COOKIE,
            word,
            max_age=ACTOR_MAX_AGE,
            samesite="Lax",
            httponly=True,
        )
        return answer

    def send(kind, number=None):
        """Check a command, weigh the gate, and queue it. One shape for all.

        Nothing here calls the rig. A queued command is `202` and an id; the
        browser learns what actually happened from the next `/api/state`,
        never by assuming its own request succeeded.
        """
        actor, origin = who_is_asking()
        snapshot = rig.read()

        # The body is read before the gates rather than after them, because
        # one command's gate depends on what it says: the supply's output off
        # is a safety press and on is a setter. A body that says nothing
        # legible is refused on its own terms below, with the same words it
        # always was.
        try:
            value = command_desk.validate(kind, _json_body(), number=number)
        except command_desk.Invalid as reason:
            return jsonify({"reason": str(reason)}), 400

        # Every refusal from here on is a press a person made and was turned
        # away from, and leaves a Log line (`refuse`); a body that says
        # nothing the rig accepts, above, is a page's mistake and does not.
        refused = command_desk.refusal(
            kind,
            snapshot.get("remote"),
            actor,
            origin=origin,
            control=desk.control,
            value=value,
        )
        if refused:
            return refuse(kind, value, refused, 403, gate_words(refused, actor, origin))
        # The lab's word stands beside the switch, and behind it: a rig whose
        # switch is off says so first, because that is the fact a person can
        # do something about by walking to the machine.
        refused = fence_refusal(kind, value)
        if refused:
            return refuse(kind, value, refused, 403, fence_words())
        # Nothing is switched on that cannot be seen: closing the supply's
        # output needs a measurement of the supply to close it against, and a
        # rig whose telemetry is idle, stale or lost has none.
        if kind == "cathode_output" and value.get("on"):
            telemetry = snapshot.get("kikusui") or {}
            if telemetry.get("output_on") not in (0, 1):
                return refuse(kind, value, command_desk.NO_SUPPLY_ANSWER, 409)
        if command_desk.needs_acquisition(kind) and not snapshot.get("acquiring"):
            return refuse(kind, value, command_desk.NO_ACQUISITION, 409)
        # Starting is the one command that means something only while idle,
        # so it is the one refused for the opposite fact.
        if command_desk.needs_idle(kind) and snapshot.get("acquiring"):
            return refuse(kind, value, command_desk.ALREADY_ACQUIRING, 409)

        try:
            queued = desk.submit(kind, value, actor=actor, origin=origin)
        except command_desk.Invalid as reason:
            if str(reason) == command_desk.TOO_MANY:
                return refuse(kind, value, str(reason), 409)
            return jsonify({"reason": str(reason)}), 400

        return jsonify({"id": queued.id, "value": queued.summary()}), 202

    @app.route("/api/take-over", methods=["POST"])
    def take_over():
        """Move control of the rig to this browser, deliberately.

        The lock moves here, in the thread that was asked, so the answer is
        true when it is given; the main thread then logs it with the new
        name, where it came from and when, like any other command. Taking
        over when you already hold it changes nothing and says so.
        """
        actor, origin = who_is_asking()
        refused = command_desk.refusal("take_over", rig.read().get("remote"), actor)
        if refused:
            return refuse("take_over", {}, refused, 403)
        refused = fence_refusal("take_over")
        if refused:
            return refuse("take_over", {}, refused, 403, fence_words())
        changed, previous = desk.control.take_over(actor, origin)
        if changed:
            try:
                desk.submit("take_over", {"from": previous}, actor=actor, origin=origin)
            except command_desk.Invalid:
                # The queue is full of setpoints. Control has still moved;
                # only the log line for it is lost, which is not worth
                # refusing a person the rig in front of them.
                pass
        return jsonify({"changed": changed, "control": control_now()})

    @app.route("/api/stop-all", methods=["POST"])
    def stop_all():
        return send("stop_all")

    @app.route("/api/acquisition/start", methods=["POST"])
    def acquisition_start():
        return send("start")

    @app.route("/api/acquisition/stop", methods=["POST"])
    def acquisition_stop():
        return send("stop")

    @app.route("/api/sampling", methods=["POST"])
    def sampling():
        return send("sampling")

    @app.route("/api/mfc/<int:number>", methods=["POST"])
    def mfc(number):
        return send("mfc", number=number)

    @app.route("/api/plasma-current", methods=["POST"])
    def plasma_current():
        return send("plasma")

    @app.route("/api/cathode", methods=["POST"])
    def cathode():
        """The other way to drive the cathode: a millivolt value the DAC
        holds with the PID off, which is the knob the rig's own screen has
        always had (owner direction 2026-09-09, "just cathode incandescence
        current control"). Gated exactly as `plasma` is.
        """
        return send("cathode")

    @app.route("/api/cathode-output", methods=["POST"])
    def cathode_output():
        """The supply's own output, the one thing the Kikusui link writes.

        `{"on": false}` is a safety press of the same shape as Stop all
        outputs — no switch, no name, no word, no run needed — because the
        cathode DAC and the supply's output are two different wires and a
        person must be able to open the second one whatever the first holds
        (owner decision 2026-09-15, live). `{"on": true}` is a setter and is
        gated like every other setter, and refused while the telemetry
        cannot see the supply.
        """
        return send("cathode_output")

    @app.route("/api/gauge", methods=["POST"])
    def gauge():
        return send("gauge")

    @app.route("/api/sync", methods=["POST"])
    def sync():
        return send("sync")

    @app.route("/api/zero", methods=["POST"])
    def zero():
        return send("zero")

    return app


def _json_body():
    """The request's JSON object, or an empty one; never an exception."""
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _bounded_int(text, default, low, high):
    """An integer query value clamped to [low, high], or the default."""
    try:
        value = int(text)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def _epoch(text):
    """An epoch-seconds query value, or `None` when there is not one.

    `None` is the whole point: it is how the series route tells "this
    browser holds nothing yet, give it the ring" from "this browser has
    seen everything up to here".
    """
    if text is None or text == "":
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return max(0.0, value)


def quiet_request_log():
    """Keep Werkzeug's per-request lines out of stderr; warnings still pass."""
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def serve_in_thread(status, commands=None, host=DEFAULT_HOST, port=DEFAULT_PORT):
    """Start the web view on a daemon thread and return the thread.

    A daemon thread simply stops answering when the process ends, so the
    hardware-first shutdown order the Qt side owns is left exactly as it was.

    The request log is quiet: Werkzeug prints one line per request to
    stderr, and from 4.11.0 the launcher keeps stderr in a file beside the
    data, which a browser polling every two seconds filled at a line each
    (seen on the rig within a minute of the first start). Warnings and
    errors still reach the file; a served poll is not news.
    """
    quiet_request_log()
    app = create_app(status, commands=commands)

    def run():
        app.run(host=host, port=port, threaded=True, debug=False, use_reloader=False)

    thread = threading.Thread(target=run, name="webview", daemon=True)
    thread.start()
    return thread
