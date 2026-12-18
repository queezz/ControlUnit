/* The Live tab: readouts, three strip charts, and the rails that drive them.
 *
 * No framework, nothing fetched from the internet. Every update writes into
 * elements that already exist and already have their room reserved in CSS,
 * so a value changing under the reader never moves anything.
 *
 * This page keeps its own history. It fills once from the rig's ring when it
 * opens (`window=0`), and after that asks only for what it has not seen
 * (`since=<newest stamp held>`), appending into a per-channel store capped at
 * a day. So the Pi is asked for a handful of rows a poll however long the
 * page has been open, and the window buttons cut what is already here rather
 * than sending anything: `Full` is what this browser has seen. A new run —
 * a different start time or a different file — empties the store and refills
 * it from the ring, because the old run's samples are not this run's.
 *
 * Two of the rail's choices are about how the page itself reads rather than
 * about what it draws. Big turns the five readouts into the column's lead,
 * for reading the rig from a metre away, and is remembered. Fast asks four
 * times a second instead of once or twice, for watching a value settle while
 * a gauge is zeroed at the rig, and is deliberately forgotten on reload: it
 * is for a few minutes under the desk, and a page left open overnight must
 * not keep hammering the Pi.
 *
 * The charts are plain <canvas> panels: a faint grid, the rig's own five pen
 * colours, and an emphasised end point. Three panels, because one pressure
 * axis could not serve both kinds of gauge — the ion gauges cross decades
 * and want a log axis, the Baratrons sit in a narrow band around their own
 * offset and want a linear one, and drawn together neither was readable.
 * Nothing animates.
 */
(function () {
    "use strict";

    var STATE_MS = 1000;
    var SERIES_MS = 2000;
    var FAST_MS = 250;
    var STORE_KEY = "controlunit.live";

    /* The one fill on page open asks for the whole ring at this resolution;
       the polls after it ask `since` and are answered with what arrived. */
    var FILL_POINTS = 3000;

    /* How much history this browser keeps, and a hard cap under it. The day
       is the promise; the count is a guard, because a rig configured at
       10 Hz would put nearly a million points a channel behind that promise
       and no browser draws that. At the rig's own 0.1 Hz a day is 8 640. */
    var STORE_SECONDS = 24 * 60 * 60;
    var STORE_MAX = 20000;

    var root = document.querySelector("[data-live]") || document.getElementById("live");
    if (!root) return;

    var pens = {};
    try {
        JSON.parse(root.dataset.pens || "[]").forEach(function (pair) { pens[pair[0]] = pair[1]; });
    } catch (e) { /* the readouts still work without colour */ }

    var view = {
        window: Number(root.dataset.defaultWindow || 300),
        /* `Ic` is the cathode supply's own measured filament current, read
           over the LAN by the sidecar recorder and drawn on the plasma panel
           beside Ip so a reader can tell a dead discharge from a drifting
           Hall sensor (queezz, 2026-09-15). It is a curve like any other
           here: its own pill, its own switch, remembered the same way. */
        channels: {Ip: true, Ic: true, Pu: true, Pu2: true, Pd: true, Bu: true, Bd: true},
        pinned: {},
        igLog: true,
        barLog: false,
        /* The plasma panel's own left axis: `auto`, or one of the two fixed
           ranges. A steady 0.79 A discharge autoscales to ±0.02 A of noise
           filling the panel, which is what the owner was reading it through
           (2026-09-15: "plasma current when constant shows the noise instead
           of 0–1 or 0–3 A"). Ic's right axis is never touched by it. */
        plasmaScale: "auto",
        pressureGroup: "gauge",
        upstreamLog: true,
        downstreamLog: true,
        smooth: 0,
        monitorBig: true,
        big: false,
        /* The readout cards a reader pressed away, by the card's own key: an
           ADC channel's name, or the cathode supply's `voltage_v` /
           `current_a`. One set for all three modes; see `paintHidden`. */
        hiddenReadouts: []
    };

    /* What each fixed choice pins the left axis to, in amperes, and `null`
       for the autoscale. Zero is the floor of both: a negative unzeroed Ip
       sits below it and is clipped, which says what it is. */
    var PLASMA_SCALES = {auto: null, "0-1": [0, 1], "0-3": [0, 3]};

    /* The fast poll lives outside `view` on purpose: `view` is what is
       written to the browser's store, and fast is the one choice a reload
       must not bring back. */
    var fast = false;

    var SMOOTHING = [0, 5, 15, 51];

    /* A remembered window, channel set, axes, smoothing and readout size are
       conveniences, never facts: the page renders correctly with none of
       them stored. A store written before the pressure charts were split
       carries one `log` boolean for both; it is simply not read, and the two
       axes start at their own defaults. */
    function remember() {
        try { localStorage.setItem(STORE_KEY, JSON.stringify(view)); } catch (e) { /* fine */ }
    }
    function recall() {
        try {
            var kept = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
            if (!kept) return;
            if (typeof kept.window === "number") view.window = kept.window;
            if (kept.channels) Object.keys(view.channels).forEach(function (name) {
                if (typeof kept.channels[name] === "boolean") view.channels[name] = kept.channels[name];
            });
            if (kept.pinned) Object.keys(view.channels).forEach(function (name) {
                if (kept.pinned[name] === true) view.pinned[name] = true;
            });
            if (typeof kept.igLog === "boolean") view.igLog = kept.igLog;
            if (kept.pressureGroup === "vessel") view.pressureGroup = "vessel";
            if (typeof kept.upstreamLog === "boolean") view.upstreamLog = kept.upstreamLog;
            if (typeof kept.downstreamLog === "boolean") view.downstreamLog = kept.downstreamLog;
            if (typeof kept.barLog === "boolean") view.barLog = kept.barLog;
            if (Object.prototype.hasOwnProperty.call(PLASMA_SCALES, kept.plasmaScale))
                view.plasmaScale = kept.plasmaScale;
            if (SMOOTHING.indexOf(Number(kept.smooth)) > 0) view.smooth = Number(kept.smooth);
            if (typeof kept.monitorBig === "boolean") view.monitorBig = kept.monitorBig;
            if (typeof kept.big === "boolean") view.big = kept.big;
            // A store written before cards could be hidden has no list, and
            // reads as every card shown.
            if (Array.isArray(kept.hiddenReadouts))
                view.hiddenReadouts = kept.hiddenReadouts.filter(function (key) {
                    return typeof key === "string" && key;
                });
        } catch (e) { /* fine */ }
    }

    // -- the browser's own history ------------------------------------------

    /* name -> [[t, v], ...], oldest first. `newest` is the stamp every poll
       asks from; `run` is which run these samples belong to. */
    var store = {};
    var newest = null;
    var run = null;
    var filling = false;

    function runKey(state) {
        var r = (state && state.run) || {};
        return String(r.started_at) + "|" + String(r.file || "");
    }

    function forget() {
        store = {};
        newest = null;
    }

    function append(body) {
        var channels = body && body.channels;
        if (!channels) return;
        Object.keys(channels).forEach(function (name) {
            var kept = store[name] || (store[name] = []);
            channels[name].forEach(function (point) {
                var t = point[0];
                if (t === null || t === undefined || !isFinite(t)) return;
                if (kept.length && t <= kept[kept.length - 1][0]) return;
                kept.push([t, point[1]]);
            });
        });
        if (body.to !== null && body.to !== undefined && isFinite(body.to)) {
            if (newest === null || body.to > newest) newest = body.to;
        }
        trim();
    }

    /* A day of samples per channel, and never more points than a browser can
       draw. The day is cut from the oldest end. The count is not: a channel
       over the cap has the older half of what it holds thinned to every
       second point, so the recent stretch stays whole and the run stays on
       the chart from its start, at a resolution that falls with age.

       It used to drop the oldest points instead, and at the rig's fast
       0.1 s the cap is 33 minutes: an hour of plasma showed its last half
       hour (queezz, 2026-10-02: "1 hour plot cuts of data. Points limit? We
       need to do better. A bit better. Especially if we are running 1-2 hour
       plasmas"). */
    function trim() {
        if (newest === null) return;
        var oldest = newest - STORE_SECONDS;
        Object.keys(store).forEach(function (name) {
            var kept = store[name];
            var drop = 0;
            while (drop < kept.length && kept[drop][0] < oldest) drop++;
            if (drop > 0) kept = store[name] = kept.slice(drop);
            if (kept.length > STORE_MAX) {
                var half = kept.length >> 1;
                var thinned = [];
                for (var i = 0; i < half; i += 2) thinned.push(kept[i]);
                store[name] = thinned.concat(kept.slice(half));
            }
        });
    }

    function ask(query) {
        return fetch("/api/series?" + query, {headers: {Accept: "application/json"}})
            .then(function (r) { return r.ok ? r.json() : null; });
    }

    /* Everything the rig still holds, at full resolution, once. */
    function fillFromRing() {
        if (filling) return;
        filling = true;
        ask("window=0&points=" + FILL_POINTS)
            .then(function (body) {
                filling = false;
                forget();
                if (body) append(body);
                drawAll();
            })
            .catch(function () { filling = false; });
    }

    function pollSeries() {
        if (newest === null) { fillFromRing(); return; }
        ask("since=" + encodeURIComponent(newest) + "&points=" + FILL_POINTS)
            .then(function (body) {
                if (!body) return;
                append(body);
                drawAll();
            })
            .catch(function () { /* keep the last drawing */ });
    }

    // -- smoothing -----------------------------------------------------------

    /* A centred moving median over `size` samples. A median and not a mean
       because the plasma current's fault is spikes: a mean drags the whole
       neighbourhood towards one bad sample and smears a real step, a median
       ignores it and keeps the step square. The window is clipped at the
       ends of the slice rather than padded, so the line still starts and
       ends where the data does. */
    function median(points, size) {
        if (!size || size < 2 || points.length < 2) return points;
        var half = Math.floor(size / 2);
        var out = [];
        for (var i = 0; i < points.length; i++) {
            var from = Math.max(0, i - half);
            var to = Math.min(points.length - 1, i + half);
            var bag = [];
            for (var j = from; j <= to; j++) {
                var v = points[j][1];
                if (v !== null && v !== undefined && isFinite(v)) bag.push(v);
            }
            if (!bag.length) { out.push([points[i][0], null]); continue; }
            bag.sort(function (a, b) { return a - b; });
            out.push([points[i][0], bag[(bag.length - 1) >> 1]]);
        }
        return out;
    }

    /* What a readout shows while smoothing is on: the median of the newest
       `size` samples this browser holds for that channel. */
    function latestMedian(name, size) {
        var kept = store[name];
        if (!kept || !kept.length) return null;
        var bag = [];
        for (var i = Math.max(0, kept.length - size); i < kept.length; i++) {
            var v = kept[i][1];
            if (v !== null && v !== undefined && isFinite(v)) bag.push(v);
        }
        if (!bag.length) return null;
        bag.sort(function (a, b) { return a - b; });
        return bag[(bag.length - 1) >> 1];
    }

    // -- formatting ---------------------------------------------------------

    var SUPERS = {"0": "⁰", "1": "¹", "2": "²", "3": "³",
        "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷",
        "8": "⁸", "9": "⁹", "-": "⁻"};

    /* An exponent in real superscript glyphs, for the canvas, which has no
       markup to lift one with. */
    function superText(exponent) {
        return String(exponent).split("").map(function (c) {
            return SUPERS[c] || c;
        }).join("");
    }

    function exponential(value, digits) {
        var parts = value.toExponential(digits).split("e");
        return {mantissa: parts[0], exponent: Number(parts[1])};
    }

    function wantsExponent(value, unit) {
        var magnitude = Math.abs(value);
        if (magnitude === 0) return false;
        return unit === "Torr" || magnitude < 0.01 || magnitude >= 1e5;
    }

    function plain(value) {
        var magnitude = Math.abs(value);
        return value.toFixed(magnitude >= 100 ? 0 : magnitude >= 10 ? 1 : 3);
    }

    /* A readout, as markup, in three pieces on one baseline: the mantissa,
       then `×10-` small, then the decade at the mantissa's own size (owner,
       2026-09-15, on his sketch of the card: "×10⁻ small, the n in ×10⁻ⁿ is
       BIG"). Not `1.22e-5`, which he called ugly and is, and not a lifted
       superscript either — the two numbers a reader compares are the mantissa
       and the decade, so they are written equally loud and the multiplier
       between them is the quiet part.

       A negative carries its minus; a positive carries a blank of the same
       width in its place (a figure space, U+2007), so a value crossing zero
       moves no digit sideways and no pressure ever wears a plus sign, which
       reads as a warning (queezz, 2026-09-15: "No sign means +, no?").
       Zero reads `0`. Plain values — a current in amperes, a cathode volt —
       stay plain. */
    function valueHtml(value, unit) {
        if (value === null || value === undefined || !isFinite(value)) return "—";
        if (value === 0) return "0";
        var sign = value > 0 ? " " : "";
        if (!wantsExponent(value, unit)) return sign + plain(value);
        var e = exponential(value, 2);
        var decade = String(e.exponent), minus = "";
        if (decade.charAt(0) === "-") { minus = "-"; decade = decade.slice(1); }
        return sign + e.mantissa
            + '<span class="readout-times">×10' + minus + "</span>"
            + '<span class="readout-exp">' + decade + "</span>";
    }


    /* The same number for the strip's own folded line, where five of them
       and their names have to stand on one row of a 390px phone without
       wrapping and without being cut (queezz, 2026-09-14: "SHOW THEM small
       in a line with colors"). Two significant figures and a plain `e`
       exponent is what buys the room; the unit the pressures share is said
       once at the end of the line rather than four times along it. */
    function foldValue(value, unit) {
        if (value === null || value === undefined || !isFinite(value)) return "—";
        if (value === 0) return "0";
        if (!wantsExponent(value, unit)) {
            var magnitude = Math.abs(value);
            return value.toFixed(magnitude >= 100 ? 0 : magnitude >= 10 ? 1 : 2);
        }
        var e = exponential(value, 1);
        return e.mantissa + "e" + e.exponent;
    }

    /* The unit more than one channel shares, which is the one worth saying
       once at the end. Anything else keeps its unit beside its own number. */
    function sharedUnit(channels) {
        var count = {}, best = "", most = 1;
        channels.forEach(function (channel) {
            var unit = channel.unit || "";
            if (!unit) return;
            count[unit] = (count[unit] || 0) + 1;
            if (count[unit] > most) { most = count[unit]; best = unit; }
        });
        return best;
    }

    /* The same number for the canvas, where the exponent is glyphs. */
    function valueText(value, unit) {
        if (value === null || value === undefined || !isFinite(value)) return "—";
        if (value === 0) return "0";
        if (!wantsExponent(value, unit)) return plain(value);
        var e = exponential(value, 2);
        return e.mantissa + "×10" + superText(e.exponent);
    }

    /* One axis, one kind of number. The readout formatter is not that: below
       0.01 it turns exponential, so a linear pressure axis came out as
       1.00e-4, 2.00e-4 … above a plain 0.000, two notations on one scale.
       The tick step says how many decimals a label needs; only a step finer
       than a millionth falls back to an exponent, where a plain decimal
       would be unreadable anyway — and that exponent is written the way the
       readouts write theirs, 1.2×10⁻⁷, not 1.2e-7. */
    function fmtTick(value, step) {
        if (value === null || value === undefined || !isFinite(value)) return "";
        var size = Math.abs(step) || Math.abs(value) || 1;
        var decimals = -Math.floor(Math.log10(size));
        if (decimals > 6) {
            var e = exponential(value, 1);
            return e.mantissa + "×10" + superText(e.exponent);
        }
        return value.toFixed(Math.max(0, decimals));
    }

    function fmtSeconds(seconds) {
        if (seconds === null || seconds === undefined || !isFinite(seconds)) return "";
        if (seconds < 60) return seconds.toFixed(1) + " s";
        var minutes = Math.floor(seconds / 60);
        if (minutes < 60) return minutes + " m " + Math.floor(seconds % 60) + " s";
        var hours = Math.floor(minutes / 60);
        return hours + " h " + (minutes % 60) + " m";
    }

    function fmtClock(epoch) {
        var d = new Date(epoch * 1000);
        function two(n) { return (n < 10 ? "0" : "") + n; }
        return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
    }

    function fmtStarted(epoch, elapsed) {
        if (!epoch) return "—";
        return fmtClock(epoch) + ", " + fmtSeconds(elapsed) + " ago";
    }

    /* The run file's size, in the units Windows Explorer and `ls -lh` use
       (1 KB = 1024 bytes). Unknown is a dash, never 0. */
    function fmtBytes(bytes) {
        if (bytes === null || bytes === undefined || !isFinite(bytes)) return "—";
        var n = Number(bytes);
        if (n < 1024) return n + " B";
        if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10 * 1024 ? 1 : 0) + " KB";
        if (n < 1024 * 1024 * 1024) return (n / 1048576).toFixed(1) + " MB";
        return (n / 1073741824).toFixed(2) + " GB";
    }

    // -- state ---------------------------------------------------------------

    /* The ion gauges the rig has been told are switched off at their
       controllers, by channel name (queezz, 2026-10-07: "when I turn a gauge
       off and click in CU it off, it should be known that the signal on that
       channel is noise"). Read from the gauge's mode in the setpoints every
       poll; such a gauge's card reads `—` tagged `off`, and its curve is not
       drawn, until the mode is Torr or Pa again. */
    var gaugesOff = {};

    /* How near zero each channel's readings stay with nothing there, in its
       own unit, from settings `Quiet Within` via /api/state; 0 for a channel
       with no measured floor. Only Ip has one (queezz, 2026-09-07: the current
       plot with no plasma is "a noisy waste of space"). */
    var quietWithin = {};
    var channelUnits = {};

    function readGaugesOff(state) {
        var gauges = (state.setpoints || {}).gauges || {};
        var next = {};
        Object.keys(gauges).forEach(function (name) {
            if (gauges[name] && gauges[name].mode === "Off") next[name] = true;
        });
        var changed = Object.keys(next).sort().join() !== Object.keys(gaugesOff).sort().join();
        gaugesOff = next;
        return changed;
    }

    function paintState(state) {
        var key = runKey(state);
        if (run === null) run = key;
        else if (key !== run) { run = key; forget(); fillFromRing(); }
        var gaugesMoved = readGaugesOff(state);

        var zeros = state.zeros || {};
        var shared = sharedUnit(state.channels);
        state.channels.forEach(function (channel) {
            var within = Number(channel.quiet_within);
            quietWithin[channel.name] = within > 0 ? within : 0;
            channelUnits[channel.name] = channel.unit || "";
            var box = root.querySelector('.readout[data-readout="' + channel.name + '"]');
            if (!box) return;
            /* With smoothing on the readout is the median of the newest N
               samples this browser holds, so the number and the line beneath
               it are the same reading; with it off the readout is the value
               the rig last published, exactly as before. */
            var value = channel.value;
            if (view.smooth) {
                var smoothed = latestMedian(channel.name, view.smooth);
                if (smoothed !== null) value = smoothed;
            }
            var declaredOff = gaugesOff[channel.name] === true;
            if (declaredOff) value = null;   // its volts are noise, not a pressure
            /* The signed number and its unit, always, in the value's own
               size — a negative Baratron reads -5.00×10⁻³ Torr, not the word
               "Below zero" where its number should be (owner, 2026-09-10:
               "text jumps to numbers and back, terrible. We should keep that
               as a READOUT"). */
            box.querySelector('[data-role="value"]').innerHTML = valueHtml(value, channel.unit);
            box.querySelector('[data-role="unit"]').textContent = channel.unit || "";

            /* The same number, once more, on the strip's own folded line —
               painted by this poll like the card it belongs to, and hidden
               by CSS whenever the strip is open, so only one of the two is
               ever on the page. A channel whose unit the line says at its
               end does not repeat it here. */
            var folded = root.querySelector(
                '[data-fold-readout="' + channel.name + '"] [data-role="fold-value"]');
            if (folded) {
                var own = channel.unit && channel.unit !== shared ? " " + channel.unit : "";
                folded.textContent = foldValue(value, channel.unit) + own;
            }

            /* One tag in the card's top corner says what state the number
               is in, and there is exactly one such state left to say: a
               baseline is held for this channel. `below zero` used to ride
               here too and the owner struck it out (2026-09-15: "We have a
               sign for it… I know the - from +, don't I?") — every number on
               this strip is written with its sign, so a word saying the sign
               again was the second copy this page's own rule forbids. Empty
               otherwise, and empty it occupies no room. */
            var note = box.querySelector('[data-role="readout-note"]');
            if (note) note.textContent = declaredOff ? "off"
                : Number(zeros[channel.name] || 0) !== 0 ? "zeroed" : "";
        });
        // A gauge just declared off, or back on, leaves or rejoins its chart now.
        if (gaugesMoved) drawAll();
        var units = root.querySelector('[data-role="fold-units"]');
        if (units) units.textContent = shared;

        var runFacts = state.run || {};
        text("file", runFacts.file || "—");
        text("started", fmtStarted(runFacts.started_at, runFacts.elapsed));
        text("samples", runFacts.samples !== undefined ? String(runFacts.samples) : "—");
        text("size", fmtBytes(runFacts.bytes));
        text("rate", runFacts.rate || "—");
        text("hardware", state.dummy ? "dummy" : "real");

        var sp = state.setpoints || {};
        text("plasma", sp.plasma_a ? "on, " + Number(sp.plasma_a).toFixed(2) + " A" : "off");
        /* `mfc1_v` and `mfc2_v` are already millivolts, whatever the `_v` in
           their names suggests: the rig's own four spinboxes are read as
           1000/100/10/1 (`gas_flow.get_massflow_from_gui`) and that whole
           number is what the main thread records. The Control tab reads the
           same field as millivolts; this one multiplied by a thousand as
           well, so a 1234 mV setpoint read here as "1234000 mV". */
        var mfc1 = sp.mfc1_v !== undefined ? Math.round(Number(sp.mfc1_v)) : 0;
        var mfc2 = sp.mfc2_v !== undefined ? Math.round(Number(sp.mfc2_v)) : 0;
        text("mfc", "H₂ " + mfc1 + " mV · O₂ " + mfc2 + " mV");

        /* What the rig is doing, which is not what the acquisition flag
           says: gas and cathode can be held with nothing recording. The
           chip's class is the state with its space taken out, so `outputs
           live` wears `chip-outputs`. */
        var operating = state.operating || {};
        var doing = operating.state || "stopped";
        var rig = root.querySelector('[data-role="operating"]');
        if (rig) {
            rig.textContent = doing;
            rig.className = "chip chip-" + doing.split(" ")[0];
        }
        var outputs = root.querySelector('[data-role="operating-outputs"]');
        if (outputs) {
            var named = operating.outputs || [];
            outputs.textContent = named.length ? named.join(" · ") : "";
        }

        var data = state.data || {};
        var chip = root.querySelector('[data-role="data-state"]');
        if (chip) {
            chip.textContent = data.state || "idle";
            chip.className = "chip chip-" + (data.state || "idle");
        }
        /* `behind` is how long the newest delivery waited for the rig's own
           main thread: the readings are that much older than "ago" says, and
           it is zero whenever the rig keeps up. */
        var age = root.querySelector('[data-role="data-age"]');
        if (age) {
            age.textContent = (data.age === null || data.age === undefined ? "" : fmtSeconds(data.age) + " ago")
                + (Number(data.behind) > 0 ? " · " + fmtSeconds(Number(data.behind)) + " behind" : "");
        }
        var after = root.querySelector('[data-role="stale-after"]');
        if (after && data.stale_after) after.textContent = String(Number(data.stale_after));
    }

    function text(fact, value) {
        var el = root.querySelector('[data-fact="' + fact + '"]');
        if (el) el.textContent = value;
    }

    /* The cathode supply's own two numbers, painted into two cards of the
       readouts strip rather than a panel of its own (queezz, 2026-09-15: "it
       is the Cathode voltage current. That it happens to be kikusui and read
       differently is irrelevant for operation").

       What differs from an ADC channel is not the card but the tag on it: a
       number read over a LAN can be stale, missing or refused in ways a
       channel the rig samples itself cannot, and those are four different
       facts, never conflated and never rendered as a number. The word is
       short because it shares the name's row with the name and the unit; the
       long form of each is on the Log and in the docs, said once.

       A reading that goes missing is held for `KIKUSUI_HOLD_MS` before the
       cards give it up. The cards used to go to "—" the instant a reading
       was older than the recorder's own two seconds, on a page that polls
       once a second: one late poll and the cards and the lamp blinked, with
       the supply answering every one of the recorder's questions (queezz,
       2026-10-02: "We should not blink, and we shouldn't change state. But
       we can gray those Kikusui panels when there is no response for a
       reasonable time"). So a gap shorter than the hold changes nothing on
       the page, and a longer one turns the two cards grey with "—" and the
       word for why. The expiry below is what makes the second half true
       without another answer: a hung fetch or a lost Pi still ends in grey.

       What is held is a reading that went missing — late, the LAN lost, the
       rig not answering. A state the rig names outright (stopped, not
       recording, a press just sent) is painted at once: that is news, not
       a blink. */
    var CATHODE_TAGS = {idle: "not recording", disabled: "not configured",
        connecting: "connecting", unavailable: "LAN lost", stale: "stale",
        stopped: "stopped", error: "see Log", unreachable: "unreachable",
        /* The row a press leaves behind: the supply was switched, not
           measured, so the cards read "—" for one poll and say which of the
           two writes went out rather than falling back on "unavailable". */
        output_on: "output on sent", output_off: "output off sent",
        output_on_failed: "output on FAILED", output_off_failed: "output off FAILED"};
    var CATHODE_UNITS = {voltage_v: "V", current_a: "A"};
    var KIKUSUI_HOLD_MS = 10000;
    var KIKUSUI_MISSING = {stale: true, unavailable: true, unreachable: true, connecting: true};
    var kikusuiNow = function () { return Date.now(); };
    var kikusuiGood = null;
    var kikusuiExpiry = null;
    function paintKikusui(telemetry) {
        window.clearTimeout(kikusuiExpiry);
        var k = telemetry || {status: "disabled"};
        var fresh = (k.status === "ok" || k.status === "dummy")
            && typeof k.age_s === "number" && typeof k.stale_after_s === "number"
            && k.age_s <= k.stale_after_s
            && typeof k.voltage_v === "number" && isFinite(k.voltage_v)
            && typeof k.current_a === "number" && isFinite(k.current_a)
            && (k.output_on === 0 || k.output_on === 1);
        var status = k.status;
        if (!fresh && (status === "ok" || status === "dummy")) status = "stale";
        var holdLeft = 0;
        if (fresh) {
            kikusuiGood = {reading: k, at: kikusuiNow()};
        } else if (KIKUSUI_MISSING[status] && kikusuiGood) {
            holdLeft = KIKUSUI_HOLD_MS - (kikusuiNow() - kikusuiGood.at);
            if (holdLeft > 0) {
                // Nothing on the page changes: the last good reading stands.
                k = kikusuiGood.reading;
                status = k.status;
                fresh = true;
            }
        } else {
            kikusuiGood = null;
        }
        var lost = !fresh && Boolean(KIKUSUI_MISSING[status]);
        var tag = fresh
            ? (status === "dummy" ? "SIM · " : "") + "output " + (k.output_on === 1 ? "on" : "off")
            : (CATHODE_TAGS[status] || "unavailable");
        ["voltage_v", "current_a"].forEach(function (key) {
            var card = root.querySelector('.readout[data-cathode-readout="' + key + '"]');
            if (card) {
                if (card.dataset) card.dataset.lost = lost ? "true" : "false";
                /* Signed always, like every other number on the strip, so a
                   cathode reading crossing zero moves no digit sideways. */
                card.querySelector('[data-role="value"]').textContent =
                    fresh ? (k[key] > 0 ? " " : "") + k[key].toFixed(3) : "—";
                var note = card.querySelector('[data-role="readout-note"]');
                if (note) note.textContent = tag;
            }
            /* The same two numbers on the strip's own folded line, written by
               this paint like the cards are, and shown by CSS only while the
               strip is shut — two significant decimals there, because that
               row has a 320px phone to fit on. */
            var folded = root.querySelector(
                '[data-fold-cathode="' + key + '"] [data-role="fold-value"]');
            if (folded) {
                folded.textContent = fresh
                    ? k[key].toFixed(2) + " " + CATHODE_UNITS[key] : "—";
            }
        });
        /* The supply's own output, on the Cathode card's heading line. It is
           painted from this same telemetry — one reading, two places, so the
           lamp and the cards can never say different things — and pressed in
           control.js, where every other press of this page lives.

           The direction is decided here because freshness is: a green lamp
           presses off, a grey one presses on, and a dim one presses off,
           because off is the press that needs neither a measurement nor a
           gate. The off direction is re-enabled here too — this paint runs on
           its own expiry timer between polls, and a safety press must never
           be left switched off by a gate that has stopped applying to it. */
        var lamp = root.querySelector('[data-role="cathode-output"]');
        if (lamp) {
            var closed = fresh && k.output_on === 1;
            var next = fresh && !closed ? "on" : "off";
            lamp.dataset.lamp = fresh ? (closed ? "on" : "off") : "unknown";
            lamp.dataset.next = next;
            lamp.setAttribute("aria-label", "Turn the supply's output " + next);
            // Never a state display: what it says is in the word beside it,
            // and what a press does is in the label.
            lamp.setAttribute("aria-pressed", "false");
            if (next === "off") lamp.disabled = false;
            /* The word the lamp's colour stands for. It is written here and
               shown by a pointer rather than on the row, which has no width
               for it (see `.lamp-word` in the CSS); the same word is on the
               two readout cards this paint has just written. */
            lamp.title = tag;
            var word = lamp.querySelector('[data-role="cathode-output-word"]');
            if (word) word.textContent = tag;
        }
        if (holdLeft > 0) {
            // Held: look again when the hold runs out, answer or no answer.
            kikusuiExpiry = window.setTimeout(function () {
                paintKikusui({status: telemetry && telemetry.status === "unreachable" ? "unreachable" : "stale"});
            }, holdLeft + 1);
        } else if (fresh) {
            // Expire even when a fetch hangs or the browser loses the Pi.
            kikusuiExpiry = window.setTimeout(function () {
                paintKikusui({status: "stale"});
            }, Math.max(1, (k.stale_after_s - k.age_s) * 1000));
        }
    }

    /* The LabKeeper current box beside Ip (letter 20261209-632ab0c5-3d73e4).
       Its card and its entry on the folded line are on the page only once
       the box has answered a reading since the rig's program started; until
       then they are absent, and absent is not the same as hidden by a
       press: no pill brings back a card for a box that is not there
       (queezz, 2026-12-13: "if it's not running or wired, we don't get noisy
       errors or empty columns"). Once seen, the card stays and says in its
       tag why it has no number: the wire it is on while it reads, the box's
       own word for a bad sample, or stale, lost, searching, stopped. */
    var BOX_TAGS = {stale: "stale", lost: "lost", searching: "searching",
        connected: "connected", stopped: "stopped", idle: "stopped",
        unreachable: "unreachable"};

    /* When a fresh reading on the page runs out if no answer follows, as
       the cathode's cards do (`kikusuiExpiry`): a fetch that hangs, or a
       phone that lost the WiFi, still ends in a dash and "stale" rather
       than an old number standing as live (review of 2026-12-18). */
    function expiry(previous, reading, then) {
        window.clearTimeout(previous);
        if (typeof reading.age_s !== "number" || typeof reading.stale_after_s !== "number") return null;
        return window.setTimeout(then, Math.max(1, (reading.stale_after_s - reading.age_s) * 1000));
    }

    var boxExpiry = null;

    function paintCurrentBox(box) {
        var b = box || {status: "idle"};
        window.clearTimeout(boxExpiry);
        if (b.status === "ok") {
            boxExpiry = expiry(boxExpiry, b, function () {
                paintCurrentBox({seen: b.seen, status: "stale", wire: b.wire});
            });
        }
        var card = root.querySelector('.readout[data-box-readout]');
        var fold = root.querySelector('[data-fold-box]');
        /* A page that cannot reach the rig leaves the box where it was: it
           does not know whether the box was ever seen. */
        if (b.status !== "unreachable" && card) {
            var seen = b.seen === true;
            if (seen === card.hasAttribute("data-absent")) {
                if (seen) card.removeAttribute("data-absent");
                else { card.setAttribute("data-absent", ""); card.hidden = true; }
                paintHidden();
            }
            if (fold) fold.hidden = !seen;
        }
        var number = b.status === "ok" && typeof b.current_a === "number"
            && isFinite(b.current_a) ? b.current_a : null;
        var word = b.status === "ok"
            ? (b.sample_status && b.sample_status !== "ok" ? b.sample_status : b.wire || "")
            : BOX_TAGS[b.status] || "unavailable";
        if (card) {
            /* Dimmed whenever there is no number, a bad sample's included. */
            card.dataset.lost = number === null ? "true" : "false";
            card.querySelector('[data-role="value"]').innerHTML = valueHtml(number, "A");
            var note = card.querySelector('[data-role="readout-note"]');
            if (note) note.textContent = word;
        }
        var folded = fold && fold.querySelector('[data-role="fold-value"]');
        if (folded) folded.textContent = number === null ? "—" : foldValue(number, "A") + " A";
    }

    /* The HV bias supply, the second Kikusui: a PWR401H on the target, read
       over the LAN and never written to (2026-12-18). Its two cards are
       absent until the supply has answered a poll since the rig's program
       started, by the current box's rule, and then stay, saying in the tag
       why they have no number.

       The numbers are the fewest digits that keep the supply's own answer:
       the volts as given, the current in milliamperes. Its meter is built
       for amperes and the target draws 1 to 3 mA, so a fixed three
       decimals would show digits the supply never measured. */
    var HV_TAGS = {connecting: "connecting", unavailable: "LAN lost",
        stale: "stale", stopped: "stopped", idle: "stopped",
        unreachable: "unreachable"};

    function shortNumber(value, scale) {
        if (typeof value !== "number" || !isFinite(value)) return null;
        var rounded = Math.round(value * scale * 1e6) / 1e6;
        var text = String(Number(rounded.toPrecision(6)));
        return text === "-0" ? "0" : text;
    }

    var hvExpiry = null;

    function paintHV(hv) {
        var h = hv || {status: "idle"};
        window.clearTimeout(hvExpiry);
        if (h.status === "ok" || h.status === "dummy") {
            hvExpiry = expiry(hvExpiry, h, function () {
                paintHV({seen: h.seen, status: "stale"});
            });
        }
        var cards = Array.prototype.slice.call(
            root.querySelectorAll('.readout[data-hv-readout]'));
        /* A page that cannot reach the rig leaves the cards where they
           were: it does not know whether the supply was ever seen. */
        if (h.status !== "unreachable") {
            var seen = h.seen === true;
            var moved = false;
            cards.forEach(function (card) {
                if (seen !== card.hasAttribute("data-absent")) return;
                moved = true;
                if (seen) card.removeAttribute("data-absent");
                else { card.setAttribute("data-absent", ""); card.hidden = true; }
            });
            if (moved) paintHidden();
        }
        var fresh = h.status === "ok" || h.status === "dummy";
        var numbers = {
            Uhv: fresh ? shortNumber(h.voltage_v, 1) : null,
            Ihv: fresh ? shortNumber(h.current_a, 1000) : null
        };
        var tag = fresh
            ? (h.status === "dummy" ? "SIM · " : "")
                + (h.output_on === 1 ? "output on" : h.output_on === 0 ? "output off" : "")
            : HV_TAGS[h.status] || "unavailable";
        cards.forEach(function (card) {
            var text = numbers[card.dataset.hvReadout];
            if (card.dataset) card.dataset.lost = text === null ? "true" : "false";
            /* Signed like every number on the strip: a figure space where
               a minus would stand, so nothing moves sideways at zero. */
            card.querySelector('[data-role="value"]').textContent = text === null
                ? "—" : (Number(text) > 0 ? " " : "") + text;
            var note = card.querySelector('[data-role="readout-note"]');
            if (note) note.textContent = tag;
        });
    }

    function pollState() {
        fetch("/api/state", {headers: {Accept: "application/json"}})
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (state) {
                if (!state) {
                    paintKikusui({status: "unreachable"});
                    paintCurrentBox({status: "unreachable"});
                    paintHV({status: "unreachable"});
                    return;
                }
                paintKikusui(state.kikusui);
                paintCurrentBox(state.currentbox);
                paintHV(state.hv);
                paintState(state);
                root.dispatchEvent(new CustomEvent("controlunit:state", {detail: state}));
            })
            .catch(function () {
                paintKikusui({status: "unreachable"});
                paintCurrentBox({status: "unreachable"});
                paintHV({status: "unreachable"});
            });
    }

    // -- charts --------------------------------------------------------------

    var plasma = document.getElementById("chart-plasma");
    var gauges = document.getElementById("chart-ig");
    var baratrons = document.getElementById("chart-bar");

    // Move existing controls, preserving their handlers and channel choices.
    function applyPressureGrouping() {
        if (!gauges || !baratrons) return;
        var vessel = view.pressureGroup === "vessel";
        var upper = gauges.parentNode, lower = baratrons.parentNode;
        var groups = vessel ? [["Pu", "Pu2", "Bu"], ["Pd", "Bd"]] : [["Pu", "Pu2", "Pd"], ["Bu", "Bd"]];
        var titles = vessel ? ["Upstream · Pu + Pu2 + Bu", "Downstream · Pd + Bd"] : ["Ion gauges", "Baratrons"];
        [gauges, baratrons].forEach(function (canvas, i) {
            var section = canvas.parentNode;
            var legend = section.querySelector('.pen-legend');
            var scale = legend.querySelector('.chart-scale');
            groups[i].forEach(function (name) {
                legend.insertBefore(root.querySelector('[data-channel="' + name + '"]'), scale);
            });
            canvas.dataset.channels = groups[i].join(',');
            var heading = section.querySelector('h2');
            if (!heading.dataset.unitSuffix) heading.dataset.unitSuffix = heading.textContent.slice(heading.textContent.lastIndexOf(','));
            var title = titles[i] + heading.dataset.unitSuffix;
            heading.textContent = title;
            section.setAttribute('aria-label', title);
            legend.setAttribute('aria-label', 'Curves in ' + title);
            scale.setAttribute('aria-label', titles[i] + ' axis');
        });
        ['Bu', 'Bd'].forEach(function (name) {
            var button = root.querySelector('[data-zero="' + name + '"]');
            if (button) (vessel && name === 'Bu' ? upper : lower).querySelector('.chart-zero').appendChild(button);
        });
        press('[data-pressure-group]', 'pressureGroup', view.pressureGroup);
        reflectPressureAxes();
    }
    function reflectPressureAxes() {
        press('[data-scale-ig]', 'scaleIg', (view.pressureGroup === 'vessel' ? view.upstreamLog : view.igLog) ? 'log' : 'lin');
        press('[data-scale-bar]', 'scaleBar', (view.pressureGroup === 'vessel' ? view.downstreamLog : view.barLog) ? 'log' : 'lin');
    }

    function channelsOf(canvas) {
        return String((canvas && canvas.dataset.channels) || "").split(",");
    }

    function niceTicks(lo, hi, count) {
        if (!(hi > lo)) { hi = lo + 1; lo = lo - 1; }
        var span = hi - lo;
        var rough = span / Math.max(1, count);
        var power = Math.pow(10, Math.floor(Math.log10(rough)));
        var candidates = [1, 2, 5, 10];
        var step = candidates[0] * power;
        for (var i = 0; i < candidates.length; i++) {
            if (candidates[i] * power >= rough) { step = candidates[i] * power; break; }
        }
        var ticks = [];
        for (var v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(v);
        return ticks;
    }

    function timeTicks(from, to, count) {
        var span = Math.max(1, to - from);
        var steps = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200];
        var step = steps[steps.length - 1];
        for (var i = 0; i < steps.length; i++) {
            if (span / steps[i] <= count) { step = steps[i]; break; }
        }
        var ticks = [];
        for (var t = Math.ceil(from / step) * step; t <= to; t += step) ticks.push(t);
        return ticks;
    }

    /* The most a backing buffer may measure on either side. A browser
       refuses a canvas past a few thousand pixels and hands back a context
       that draws nothing, which a reader sees as a white panel. */
    var MAX_BUFFER = 8192;

    /* How tall a panel stands on the page, in CSS pixels.
     *
     * It is read from `data-height`, which nothing ever writes, and never
     * from the `height` attribute, which *is* the backing buffer: setting
     * `canvas.height` writes that attribute too. The old code read that
     * attribute back as if it were the layout height and multiplied it by
     * the device pixel ratio again on every redraw, so on a Retina Mac
     * (ratio 2) every panel doubled every draw. Measured on the owner's Mac
     * 2026-09-07: the plasma panel's height attribute at 1,802,240 px, the
     * document at 2,540,001 px, doubling once more when he chose the 20 s
     * window, then a white failed plot (PIHTI Log's audit, letter
     * 20260907-023785d0). At ratio 1 the same code was stable, which is why
     * the rig's own screen and every browser on this Windows box were fine.
     */
    /* Operate and Observe draw every chart at its declared height, the size
       that worked (queezz, 2026-11-18: "The plot view size was correct before
       your last commits"); a fold costs no row instead, its chart waiting as
       a chip. 4.33.0 grew the open charts into the room folds left, and on
       his big screen they ran past the window ("they would flow out of our
       laptop"); fitting them to the window instead shrank all three to 147px
       on that same screen and still did not fit a 768px laptop. Monitor alone
       shares the window among the open charts, at no less than 140px each. */
    var plotHeight = null;
    var FIT_FLOOR = 140;
    var FIT_GAP = 12;
    function logicalHeight(canvas) {
        var declared = Number(canvas.dataset.height);
        declared = (isFinite(declared) && declared > 0) ? declared : 220;
        return (mode === "monitor" && plotHeight !== null) ? plotHeight : declared;
    }

    /* The drawing context and the panel's size in CSS pixels, or null when
       this browser would give no context at all. Every input is layout or
       the device; nothing here reads back a value this function wrote. */
    function prepare(canvas) {
        var ratio = window.devicePixelRatio || 1;
        if (!isFinite(ratio) || ratio <= 0) ratio = 1;
        var width = canvas.clientWidth || canvas.parentNode.clientWidth || 600;
        if (!(width > 0)) width = 600;
        var height = logicalHeight(canvas);
        /* One scale for both sides, so a very wide window that would push
           the buffer past what is allowed shrinks it evenly rather than
           drawing the panel out of shape. */
        var scale = Math.min(ratio, MAX_BUFFER / width, MAX_BUFFER / height);
        if (!(scale > 0)) scale = 1;
        var wanted = {w: Math.max(1, Math.round(width * scale)),
                      h: Math.max(1, Math.round(height * scale))};
        canvas.style.height = height + "px";
        if (canvas.width !== wanted.w || canvas.height !== wanted.h) {
            canvas.width = wanted.w;
            canvas.height = wanted.h;
        }
        var ctx = canvas.getContext("2d");
        if (!ctx) return null;
        ctx.setTransform(scale, 0, 0, scale, 0, 0);
        return {ctx: ctx, width: width, height: height};
    }

    function styles() {
        var cs = getComputedStyle(document.documentElement);
        return {
            grid: cs.getPropertyValue("--line-soft").trim() || "rgba(255,255,255,0.06)",
            axis: cs.getPropertyValue("--line").trim() || "rgba(255,255,255,0.11)",
            text: cs.getPropertyValue("--dim").trim() || "rgba(236,233,226,0.42)",
            mono: cs.getPropertyValue("--mono").trim() || "monospace"
        };
    }

    /* The newest and the oldest stamp this browser holds, across every
       channel: the span `Full` means, and what a window is cut back from. */
    function bounds() {
        var first = null, last = null;
        Object.keys(store).forEach(function (name) {
            var kept = store[name];
            if (!kept || !kept.length) return;
            if (first === null || kept[0][0] < first) first = kept[0][0];
            if (last === null || kept[kept.length - 1][0] > last) last = kept[kept.length - 1][0];
        });
        return {first: first, last: last};
    }

    /* The samples of one channel inside [from, to], smoothed if asked. The
       slice is taken first, so the median costs what is on screen. */
    function slice(name, from, to) {
        var kept = store[name] || [];
        var out = [];
        for (var i = 0; i < kept.length; i++) {
            var t = kept[i][0];
            if (t < from) continue;
            if (t > to) break;
            out.push(kept[i]);
        }
        return median(out, view.smooth);
    }

    /* Draw one panel: the canvas's own channels, in their pens, `logScale`
       for the y axis. Each panel scales to the channels it draws and to
       nothing else, which is the whole reason there are three of them.

       `fixed` is `[lo, hi]` when this panel's left axis has been pinned to a
       range rather than autoscaled, and `null` otherwise.

       A panel may name some of its curves as belonging to its own right-hand
       axis (`data-right-axis`), which is its own scale in its own units. The
       plasma panel does: the filament current runs to tens of amperes while
       the plasma current sits at tenths of one, and on one axis Ip is a flat
       line on the floor — the very reading the second curve was added to
       make legible. */
    function draw(canvas, logScale, fixed) {
        var box = prepare(canvas);
        // No context, no panel. The page keeps working; the chart is blank
        // rather than the whole poll falling over on a thrown error.
        if (!box) return;
        var ctx = box.ctx;
        var st = styles();

        ctx.clearRect(0, 0, box.width, box.height);

        var held = bounds();
        var to = held.last, from = held.first;
        if (to === null) {
            to = Date.now() / 1000;
            from = to - (view.window || 300);
        }
        if (view.window > 0) from = Math.max(from, to - view.window);
        if (!(to > from)) to = from + 1;

        /* Gather every curve this panel could draw, then decide which of
           them the axis is for. A curve that is switched off, empty in this
           window, or flat is left out of the range as well as off the
           panel: the whole point of leaving it out is that the axis then
           belongs to the curves that are actually moving. */
        var rightNames = String((canvas && canvas.dataset.rightAxis) || "")
            .split(",").filter(function (name) { return name; });

        var series = [];
        var count = 0;      // ADC samples; a LAN reading is not one of them
        var extra = 0;      // points drawn against the right-hand axis
        channelsOf(canvas).forEach(function (name) {
            if (!name) return;
            var right = rightNames.indexOf(name) >= 0;
            var chosen = view.channels[name] !== false;
            // A gauge declared off draws nothing, whatever the reader chose.
            var declaredOff = gaugesOff[name] === true;
            var points = chosen && !declaredOff ? slice(name, from, to) : [];
            if (right) { if (points.length > extra) extra = points.length; }
            else if (points.length > count) count = points.length;
            var kept = [];
            var nonpositive = 0, gap = true;
            var lo = Infinity, hi = -Infinity;
            // A right-hand axis is this panel's own linear scale; the panel's
            // log choice belongs to the axis it was made for.
            var useLog = logScale && !right;
            points.forEach(function (p) {
                var v = p[1];
                if (v === null || v === undefined || !isFinite(v)) { gap = true; return; }
                if (useLog) {
                    if (!(v > 0)) { nonpositive += 1; gap = true; return; }
                    v = Math.log10(v);
                }
                kept.push([p[0], v, gap]);
                gap = false;
                if (v < lo) lo = v;
                if (v > hi) hi = v;
            });
            series.push({name: name, chosen: chosen && !declaredOff, right: right, points: kept,
                lo: lo, hi: hi, nonpositive: nonpositive});
        });

        /* Flat is decided against a curve's own size, not against a number
           picked here: a change of less than 2% of the value on a linear
           axis, or less than a twentieth of a decade on a log one. Both are
           far below anything a person would call a trend and far above the
           last digit of an ADC.

           Collapsing only ever happens while another curve on the same
           panel is still moving, so a panel never empties itself, and a
           reader can restore a flat curve explicitly with its own pill. */
        /* A curve on its own right-hand axis is never collapsed: collapsing
           exists so one motionless line cannot flatten the others sharing an
           axis, and a curve with an axis to itself shares none. A filament
           current holding steady is exactly what the reader is looking for. */
        series.forEach(function (s) {
            s.quiet = s.chosen && s.points.length > 0 && !view.pinned[s.name] && isQuiet(s, logScale);
        });
        var moving = series.filter(function (s) {
            return s.chosen && s.points.length && !s.right && !s.quiet && !isFlat(s, logScale);
        });
        series.forEach(function (s) {
            s.state = !s.chosen ? "off"
                : !s.points.length ? (s.nonpositive ? "nonpositive" : "absent")
                : s.quiet ? "quiet"
                : (!s.right && moving.length && !view.pinned[s.name] && isFlat(s, logScale)) ? "flat"
                : "drawn";
        });

        var lines = series.filter(function (s) { return s.state === "drawn"; });
        /* Nothing left to draw but a quiet curve: the panel gives up its
           drawing area, as one whose curves are switched off does, and takes
           it back at the first reading past the floor. */
        if (!lines.length && series.some(function (s) { return s.state === "quiet"; })) {
            return {from: from, to: to, count: count, extra: extra, series: series,
                    quiet: true, lo: null, hi: null, rlo: null, rhi: null};
        }
        var leftLines = lines.filter(function (s) { return !s.right; });
        var rightLines = lines.filter(function (s) { return s.right; });

        /* Room for a second column of tick labels only while there is
           actually a curve on that axis. A panel whose right-hand curve is
           switched off is the panel it always was. */
        var pad = {left: 64, right: rightLines.length ? 54 : 14, top: 10, bottom: 26};
        var plotW = box.width - pad.left - pad.right;
        var plotH = box.height - pad.top - pad.bottom;

        var lo = Infinity, hi = -Infinity;
        leftLines.forEach(function (s) {
            if (s.lo < lo) lo = s.lo;
            if (s.hi > hi) hi = s.hi;
        });

        if (logScale && !lines.length && series.some(function (s) { return s.nonpositive; })) {
            ctx.fillStyle = st.axis;
            ctx.textAlign = "center";
            ctx.fillText("No positive values for log scale — use lin", box.width / 2, box.height / 2);
            return {from: from, to: to, count: count, extra: extra, series: series};
        }
        if (fixed) { lo = fixed[0]; hi = fixed[1]; }
        else {
            if (!isFinite(lo)) { lo = logScale ? -8 : 0; hi = logScale ? 0 : 1; }
            if (hi - lo < 1e-12) { lo -= logScale ? 0.5 : (Math.abs(lo) * 0.05 || 0.5); hi += logScale ? 0.5 : (Math.abs(hi) * 0.05 || 0.5); }
            if (logScale) { lo = Math.floor(lo); hi = Math.ceil(hi); if (hi === lo) hi = lo + 1; }
            else { var margin = (hi - lo) * 0.08; lo -= margin; hi += margin; }
        }

        /* The right-hand axis scales to its own curves and to nothing else,
           whatever the left one has been pinned to. */
        var rlo = Infinity, rhi = -Infinity;
        rightLines.forEach(function (s) {
            if (s.lo < rlo) rlo = s.lo;
            if (s.hi > rhi) rhi = s.hi;
        });
        if (!isFinite(rlo)) { rlo = 0; rhi = 1; }
        if (rhi - rlo < 1e-12) {
            rlo -= Math.abs(rlo) * 0.05 || 0.5;
            rhi += Math.abs(rhi) * 0.05 || 0.5;
        } else { var rmargin = (rhi - rlo) * 0.08; rlo -= rmargin; rhi += rmargin; }

        function x(t) { return pad.left + (t - from) / (to - from) * plotW; }
        function y(v) { return pad.top + (hi - v) / (hi - lo) * plotH; }
        function yRight(v) { return pad.top + (rhi - v) / (rhi - rlo) * plotH; }

        // Grid and axes.
        ctx.font = "11px " + st.mono;
        ctx.fillStyle = st.text;
        ctx.strokeStyle = st.grid;
        ctx.lineWidth = 1;

        var yTicks = logScale ? niceTicks(lo, hi, 6).filter(function (v) { return Math.abs(v - Math.round(v)) < 1e-9; }) : niceTicks(lo, hi, 5);
        if (logScale && yTicks.length < 2) yTicks = niceTicks(lo, hi, 6);
        var yStep = yTicks.length > 1 ? yTicks[1] - yTicks[0] : 0;
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        yTicks.forEach(function (v) {
            var yy = Math.round(y(v)) + 0.5;
            ctx.beginPath(); ctx.moveTo(pad.left, yy); ctx.lineTo(pad.left + plotW, yy); ctx.stroke();
            var label = logScale ? "10" + superText(Math.round(v)) : fmtTick(v, yStep);
            ctx.fillText(label, pad.left - 8, yy);
        });

        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        timeTicks(from, to, Math.max(2, Math.floor(plotW / 90))).forEach(function (t) {
            var xx = Math.round(x(t)) + 0.5;
            ctx.beginPath(); ctx.moveTo(xx, pad.top); ctx.lineTo(xx, pad.top + plotH); ctx.stroke();
            ctx.fillText(fmtClock(t), xx, pad.top + plotH + 6);
        });

        ctx.strokeStyle = st.axis;
        ctx.beginPath();
        ctx.moveTo(pad.left + 0.5, pad.top); ctx.lineTo(pad.left + 0.5, pad.top + plotH + 0.5);
        ctx.lineTo(pad.left + plotW, pad.top + plotH + 0.5);
        ctx.stroke();

        /* The right-hand axis wears its curve's own pen — its ticks, its
           labels and its rule — because two scales on one panel are only
           readable while it is obvious which number belongs to which line.
           It draws no grid: the grid is the left axis's, and a second set of
           horizontal rules would say two different things at once. */
        if (rightLines.length) {
            var rightPen = pens[rightLines[0].name] || st.text;
            var rTicks = niceTicks(rlo, rhi, 5);
            var rStep = rTicks.length > 1 ? rTicks[1] - rTicks[0] : 0;
            ctx.strokeStyle = rightPen;
            ctx.fillStyle = rightPen;
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.beginPath();
            ctx.moveTo(pad.left + plotW + 0.5, pad.top);
            ctx.lineTo(pad.left + plotW + 0.5, pad.top + plotH + 0.5);
            ctx.stroke();
            rTicks.forEach(function (v) {
                var yy = Math.round(yRight(v)) + 0.5;
                if (yy < pad.top || yy > pad.top + plotH + 0.5) return;
                ctx.beginPath();
                ctx.moveTo(pad.left + plotW, yy);
                ctx.lineTo(pad.left + plotW + 4, yy);
                ctx.stroke();
                ctx.fillText(fmtTick(v, rStep), pad.left + plotW + 7, yy);
            });
        }

        /* The lines, and an emphasised end point on each, clipped to the
           plot area: a fixed axis is a claim about what the panel shows, and
           a value outside it belongs outside the frame rather than drawn
           over the ticks. */
        ctx.save();
        ctx.beginPath();
        ctx.rect(pad.left, pad.top, plotW, plotH);
        ctx.clip();
        lines.forEach(function (line) {
            if (!line.points.length) return;
            var scale = line.right ? yRight : y;
            ctx.strokeStyle = pens[line.name] || "#ffffff";
            ctx.fillStyle = ctx.strokeStyle;
            ctx.lineWidth = 1.5;
            ctx.lineJoin = "round";
            ctx.beginPath();
            line.points.forEach(function (p, i) {
                var xx = x(p[0]), yy = scale(p[1]);
                if (i === 0 || p[2]) ctx.moveTo(xx, yy); else ctx.lineTo(xx, yy);
            });
            ctx.stroke();
            var last = line.points[line.points.length - 1];
            ctx.beginPath();
            ctx.arc(x(last[0]), scale(last[1]), 3, 0, Math.PI * 2);
            ctx.fill();
        });
        ctx.restore();

        return {from: from, to: to, count: count, extra: extra,
                series: series, lo: lo, hi: hi, rlo: rlo, rhi: rhi};
    }

    /* A curve whose whole excursion over the drawn window is smaller than
       its own last digit of interest. On a log axis the points are already
       decades, so the bound is a span; on a linear one it is a fraction of
       the value itself, because 2% means nothing without a magnitude.

       Three points, not two: a pair that happens to be equal is not
       evidence of anything, and a curve that has only just started drawing
       must not be called flat before it has had room to move. */
    var FLAT_DECADES = 0.05;
    var FLAT_FRACTION = 0.02;

    /* A curve with a measured floor whose every reading in the window, seen
       through a 5-point median, stays within that floor of zero: noise with
       nothing behind it. The median is for the read glitch the quiet record
       of 2026-11-16 showed, single Ip readings about 55 mA low every twenty
       seconds or so, which are not current (docs/diagnostics/
       2026-11-18-quiet-rig-noise.md). Unlike flat, quiet needs no other curve
       moving beside it: a quiet curve alone on its panel lets the panel fold. */
    var QUIET_MEDIAN = 5;

    function isQuiet(s, logScale) {
        var within = quietWithin[s.name];
        if (!(within > 0) || logScale || s.right || s.points.length < 3) return false;
        return median(s.points, QUIET_MEDIAN).every(function (p) {
            return p[1] === null || Math.abs(p[1]) <= within;
        });
    }

    function isFlat(s, logScale) {
        if (s.points.length < 3) return false;
        var span = s.hi - s.lo;
        if (!isFinite(span)) return false;
        if (logScale) return span < FLAT_DECADES;
        var size = Math.max(Math.abs(s.hi), Math.abs(s.lo));
        if (!(size > 0)) return true;
        return span / size < FLAT_FRACTION;
    }

    /* Why a curve is not on its panel, beside its own name. `drawn` says
       nothing: a curve that is there needs no caption. The value is not
       repeated here — it is in that channel's readout card above, which is
       where every number on this page is read. */
    var LEGEND_ASIDE = {off: "off", absent: "no data", nonpositive: "≤0 on log", flat: "flat", drawn: ""};
    LEGEND_ASIDE.quiet = "quiet";

    /* A floor in the channel's own words: 0.06 A reads as 60 mA. */
    function fmtFloor(name) {
        var within = quietWithin[name] || 0;
        var unit = channelUnits[name] || "";
        return within < 1 ? "±" + Math.round(within * 1000) + " m" + unit
            : "±" + within + " " + unit;
    }

    function paintLegend(canvas, drawn) {
        if (!canvas || !drawn) return;
        var legend = canvas.parentNode.querySelector(".pen-legend");
        if (!legend) return;
        drawn.series.forEach(function (s) {
            var button = legend.querySelector('[data-channel="' + s.name + '"]');
            if (!button) return;
            button.setAttribute("aria-pressed", s.chosen ? "true" : "false");
            button.dataset.curveState = s.state;
            button.title = s.state === "flat" ? "Show this curve even when flat"
                : s.state === "quiet" ? "Within " + fmtFloor(s.name) + " of zero, its noise with nothing flowing: show it anyway"
                : "Show or hide this curve";
            var aside = button.querySelector('[data-role="pen-aside"]');
            if (aside) aside.textContent = s.state === "drawn" && s.nonpositive ? "≤0 omitted" : (LEGEND_ASIDE[s.state] || "");
        });
    }

    /* Whether any of a panel's own curves is switched on. A panel with none
       has nothing to draw and gives up its drawing area, which is what a
       preset that hides a chart actually does. */
    function anyChosen(canvas) {
        return channelsOf(canvas).some(function (name) {
            return name && view.channels[name] !== false;
        });
    }

    /* A collapsed panel's legend still says, per curve, that it is off: the
       switches stay exactly where the reader left them, so the panel comes
       back with the same press that sent it away. */
    function collapsedLegend(canvas) {
        var legend = canvas.parentNode.querySelector(".pen-legend");
        if (!legend) return;
        legend.querySelectorAll("[data-channel]").forEach(function (button) {
            button.setAttribute("aria-pressed", "false");
            button.dataset.curveState = "off";
            var aside = button.querySelector('[data-role="pen-aside"]');
            if (aside) aside.textContent = LEGEND_ASIDE.off;
        });
    }

    /* Measured, not summed: the column's own extent as laid out now, less
       the canvases it holds, is everything that is not a chart, so the room
       left for the charts is exact whatever sits above them. The first try,
       a sum of parts copied from Monitor, missed margins and ran 15px past
       the window. */
    function fitHeight() {
        if (mode !== "monitor") return null;
        var main = root.querySelector('.page-main');
        if (!main) return null;
        var open = [];
        var bottom = -Infinity;
        Array.prototype.forEach.call(main.children, function (child) {
            var style = getComputedStyle(child);
            if (style.display === "none" || style.position === "fixed" || style.position === "absolute") return;
            var rect = child.getBoundingClientRect();
            if (!rect.height) return;
            bottom = Math.max(bottom, rect.bottom + (parseFloat(style.marginBottom) || 0));
            if (child.classList.contains('chart') && child.open !== false) {
                var canvas = child.querySelector('canvas');
                if (canvas && anyChosen(canvas)) open.push(canvas);
            }
        });
        if (!open.length || !isFinite(bottom)) return null;
        var top = main.getBoundingClientRect().top;
        var charts = open.reduce(function (sum, canvas) {
            return sum + canvas.getBoundingClientRect().height;
        }, 0);
        var rest = bottom - top - charts;
        var room = window.innerHeight - (top + (window.scrollY || 0)) - FIT_GAP - rest;
        return Math.max(FIT_FLOOR, Math.floor(room / open.length));
    }

    function drawAll() {
        plotHeight = fitHeight();
        [[plasma, "span-plasma", false, PLASMA_SCALES[view.plasmaScale] || null],
         [gauges, "span-ig", view.pressureGroup === "vessel" ? view.upstreamLog : view.igLog, null],
         [baratrons, "span-bar", view.pressureGroup === "vessel" ? view.downstreamLog : view.barLog, null]].forEach(function (panel) {
            var canvas = panel[0];
            if (!canvas) return;
            var section = canvas.parentNode;
            var shown = anyChosen(canvas);
            if (section) section.classList.toggle("chart--collapsed", !shown);
            if (!shown) {
                collapsedLegend(canvas);
                span(panel[1], null);
                return;
            }
            var drawn = draw(canvas, panel[2], panel[3]);
            quietFold(section, drawn);
            span(panel[1], drawn);
            paintLegend(canvas, drawn);
        });
        paintChartChips();
        reflectPreset();
    }

    /* A panel with nothing to draw but a quiet curve folds itself - the same
       fold a press on its heading makes, one slim line - and opens again at
       the first reading past the floor. That fold is the page's, never the
       reader's: it is not remembered, and a fold the reader made is never
       undone here. Opening it by hand shows the quiet curve anyway, which is
       what pressing its pill does. `foldAuto` names the state the page last
       set, so the fold memory in control.js and the listener below can tell
       the page's own toggle from a press. */
    function quietFold(section, drawn) {
        if (!section || section.tagName !== "DETAILS") return;
        var quiet = Boolean(drawn && drawn.quiet);
        if (quiet && section.open) {
            section.dataset.quietFold = "folded";
            setFoldByPage(section, false);
        } else if (!quiet && section.dataset.quietFold === "folded") {
            section.dataset.quietFold = "";
            if (!section.open) setFoldByPage(section, true);
        }
    }

    function setFoldByPage(section, open) {
        section.dataset.foldAuto = open ? "1" : "0";
        section.open = open;
    }

    /* A folded chart leaves the column; the Charts row holds one switch per
       chart, always there and always in the same place, lit while the chart
       is shown and dimmed while it is folded, with `quiet` beside it when
       the page folded it for a quiet curve (queezz, 2026-11-18: "the
       collapsed bar still eats space", then, of a row that moved with the
       charts: "No JUMPING UI is my old and strong rule in the fleet!").
       Chips that came and went made their neighbours slide; a switch that
       only changes its own state moves nothing. A press folds or opens the
       chart where it stands, the same fold its heading makes. The switches
       are built once per set of names (By gauge and By vessel rename the
       pressure charts) and otherwise only repainted, so a switch under the
       pointer or the keyboard is never replaced. */
    var switchNames = null;

    function chartName(section) {
        var head = section.querySelector(".fold-name");
        var title = head ? head.textContent : section.getAttribute("aria-label") || "";
        return title.split(" \u00b7 ")[0].split(",")[0].trim();
    }

    function chartSections() {
        return [plasma, gauges, baratrons].map(function (canvas) {
            return canvas && canvas.parentNode;
        }).filter(function (section) { return section && section.tagName === "DETAILS"; });
    }

    function chartSwitch(section) {
        var button = document.createElement("button");
        button.type = "button";
        button.className = "pen chart-chip";
        button.dataset.unfold = section.dataset.fold;
        var name = document.createElement("span");
        name.textContent = chartName(section);
        var aside = document.createElement("span");
        aside.className = "pen-aside";
        aside.dataset.role = "chart-aside";
        button.appendChild(name);
        button.appendChild(aside);
        button.addEventListener("click", function () {
            section.open = !section.open;
        });
        return button;
    }

    function paintChartChips() {
        var host = root.querySelector('[data-role="chart-chips"]');
        if (!host) return;
        var sections = chartSections();
        var names = sections.map(chartName).join("|");
        if (names !== switchNames) {
            switchNames = names;
            while (host.firstChild) host.removeChild(host.firstChild);
            sections.forEach(function (section) { host.appendChild(chartSwitch(section)); });
        }
        host.hidden = sections.length === 0;
        sections.forEach(function (section) {
            var button = host.querySelector('[data-unfold="' + section.dataset.fold + '"]');
            if (!button) return;
            var quiet = section.dataset.quietFold === "folded" && !section.open;
            var name = chartName(section);
            button.setAttribute("aria-pressed", section.open ? "true" : "false");
            button.title = (section.open ? "Fold the " : "Show the ") + name + " chart";
            button.setAttribute("aria-label", button.title + (quiet ? "; its curve is quiet" : ""));
            // The word keeps its room whether it shows or not, on the switch of
            // a chart that has a quiet floor at all, so the switch never
            // changes width and its neighbours never move.
            var aside = button.querySelector('[data-role="chart-aside"]');
            var canvas = section.querySelector("canvas");
            var floored = canvas && channelsOf(canvas).some(function (name) {
                return quietWithin[name] > 0;
            });
            if (aside) {
                aside.textContent = "quiet";
                aside.hidden = !floored;
                aside.style.visibility = quiet ? "visible" : "hidden";
            }
        });
    }

    function watchQuietFold(canvas) {
        var section = canvas && canvas.parentNode;
        if (!section || section.tagName !== "DETAILS" || !section.addEventListener) return;
        section.addEventListener("toggle", function () {
            if (section.dataset.foldAuto === (section.open ? "1" : "0")) return;
            delete section.dataset.foldAuto;
            if (section.open && section.dataset.quietFold === "folded") {
                section.dataset.quietFold = "";
                channelsOf(canvas).forEach(function (name) {
                    if (quietWithin[name] > 0) view.pinned[name] = true;
                });
                remember();
            }
            drawAll();
            // Folded by a press on its heading, the chart has left the column:
            // its switch in the Charts row takes the focus, unless the press
            // was on that switch, which keeps it.
            if (!section.open) {
                var button = root.querySelector('[data-role="chart-chips"] [data-unfold="' + section.dataset.fold + '"]');
                if (button && button.focus && document.activeElement !== button) button.focus({preventScroll: true});
            }
        });
    }

    function span(role, drawn) {
        var el = root.querySelector('[data-role="' + role + '"]');
        if (el) el.textContent = spanLabel(drawn);
    }

    function spanLabel(drawn) {
        var tail = fast ? " · fast" : "";
        if (view.smooth) tail = " · median " + view.smooth + tail;
        if (!drawn) return "Click a pill to show a curve";
        if (drawn.quiet) {
            var quietNames = drawn.series.filter(function (s) { return s.state === "quiet"; })
                .map(function (s) { return s.name; }).join(", ");
            var rest = {};
            Object.keys(drawn).forEach(function (key) { rest[key] = drawn[key]; });
            rest.quiet = false;
            return quietNames + " quiet \u00b7 " + spanLabel(rest);
        }
        var seconds = Math.max(0, Math.round(drawn.to - drawn.from));
        /* `samples` means ADC samples and only those. The cathode supply is
           read over the LAN on its own clock at its own cadence, so its
           points are counted and named separately rather than swelling a
           number a reader uses to judge the rig's own sampling. */
        if (!drawn.count) {
            if (drawn.extra) {
                return "last " + fmtSeconds(seconds) + " · " + drawn.extra
                    + " cathode readings" + tail;
            }
            return "no samples yet" + tail;
        }
        return "last " + fmtSeconds(seconds) + " · " + drawn.count + " samples" + tail;
    }

    // -- presets -------------------------------------------------------------

    /* A preset is a named set of the per-curve switches and nothing else: it
       changes what this browser draws, never what the rig records, and it is
       remembered exactly the way the switches themselves already are —
       there is no second stored value to drift from them.

       So which preset is pressed is *derived* from the switches rather than
       kept beside them: turn one curve off by hand and the page simply
       stops claiming to be showing a preset, which is the honest answer. */
    function presetChannels(choice) {
        return String((choice && choice.dataset.channels) || "").split(",");
    }

    function matchesPreset(choice) {
        var wanted = presetChannels(choice);
        return Object.keys(view.channels).every(function (name) {
            return view.channels[name] === (wanted.indexOf(name) >= 0);
        });
    }

    /* Show is a pulldown whose first option, `custom`, can never be chosen:
       it is what the pulldown says while the curves on the page are not any
       named set, which is the honest answer once one is switched by hand. */
    function reflectPreset() {
        var select = displayTool("preset");
        if (!select) return;
        var named = "";
        Array.prototype.forEach.call(select.options, function (option) {
            if (!named && option.value && matchesPreset(option)) named = option.value;
        });
        if (select.value !== named) select.value = named;
    }

    /* Window, Median and Show, wherever the display tools stand. Looked up
       from the document and never from `root`: docked into the tab bar they
       are outside the page element (the mode switch's lesson, above
       `dockModes`). */
    function displayTool(role) {
        return document.querySelector('select[data-role="' + role + '"]');
    }

    function choose(role, value) {
        var select = displayTool(role);
        if (select && select.value !== String(value)) select.value = String(value);
    }

    function applyPreset(choice) {
        var wanted = presetChannels(choice);
        Object.keys(view.channels).forEach(function (name) {
            view.channels[name] = wanted.indexOf(name) >= 0;
        });
        view.pinned = {};
        remember();
        reflectChannels();
        drawAll();
    }

    function reflectChannels() {
        Object.keys(view.channels).forEach(function (name) {
            root.querySelectorAll('[data-channel="' + name + '"]').forEach(function (button) {
                button.setAttribute("aria-pressed", view.channels[name] ? "true" : "false");
            });
        });
    }

    // -- modes and the rails as drawers --------------------------------------

    /* The page's shape is in the address, so a laptop propped up beside the
       rig can be bookmarked in the shape it is wanted in. The server renders
       it on the first paint; a press moves the address with `pushState`, so
       Back, Forward and a reload all land on the mode a reader expects and
       the charts keep the history this browser has gathered. */
    function cleanMode(asked) {
        if (asked === "normal") return "observe";
        return asked === "monitor" || asked === "observe" ? asked : "operate";
    }
    var mode = cleanMode(document.body.dataset.mode);

    function modeInAddress() {
        var asked = new URLSearchParams(window.location.search).get("mode");
        return cleanMode(asked);
    }

    /* The switch's own three buttons, and only those: the ion-gauge Torr/Pa
       buttons carry a `data-mode` of their own (control.js), and a bare
       `[data-mode]` query once bound them to the view mode too, so a press
       on Torr in the Monitor drawer sent the page back to Operate (found
       2026-10-07). Looked up from the document, never from `root`: on a
       phone the switch is docked into the Menu, outside the page element. */
    var MODE_BUTTONS = '[data-role="mode-switch"] [data-mode]';

    function pressModes() {
        document.querySelectorAll(MODE_BUTTONS).forEach(function (button) {
            button.setAttribute("aria-pressed", button.dataset.mode === mode ? "true" : "false");
        });
    }

    function applyMode() {
        document.body.dataset.mode = mode;
        pressModes();
        var actions = root.querySelector('[data-role="mode-actions"]');
        if (actions) actions.hidden = mode !== "monitor";
        // Which strip a phone's mode switch rides in depends on the mode, so
        // it is settled here, every time the mode changes.
        dockModes();
        closeDrawers();
        applyDisplay();
        paintHidden();
        drawAll();   // the reading column just changed width
    }

    function setMode(next) {
        next = cleanMode(next);
        if (next === mode) return;
        mode = next;
        var url = new URL(window.location.href);
        url.pathname = "/";
        if (next === "operate") url.searchParams.delete("mode");
        else url.searchParams.set("mode", next);
        window.history.pushState({mode: next}, "", url.toString());
        applyMode();
    }

    function closeDrawers() {
        root.querySelectorAll(".rail.drawer-open").forEach(function (rail) {
            rail.classList.remove("drawer-open");
        });
        root.querySelectorAll("[data-drawer]").forEach(function (button) {
            button.setAttribute("aria-expanded", "false");
        });
        var backdrop = document.querySelector(".drawer-backdrop");
        if (backdrop) backdrop.hidden = true;
    }

    function openDrawer(id) {
        if (mode !== "monitor") return;   // the rails are on the page already
        closeDrawers();
        var rail = document.getElementById(id);
        var backdrop = document.querySelector(".drawer-backdrop");
        if (!rail || !backdrop) return;
        rail.classList.add("drawer-open");
        var button = root.querySelector('[data-drawer="' + id + '"]');
        if (button) button.setAttribute("aria-expanded", "true");
        backdrop.hidden = false;
        rail.setAttribute("tabindex", "-1");
        rail.focus({preventScroll: true});
    }

    /* The browser's own full screen, for the second laptop. It costs one
       call and one event; a browser that refuses is left exactly as it was
       rather than told anything, because nothing about the page depends on
       it. */
    function toggleFullscreen() {
        var page = document.documentElement;
        if (document.fullscreenElement) {
            if (document.exitFullscreen) document.exitFullscreen();
            return;
        }
        if (page.requestFullscreen) {
            var asked = page.requestFullscreen();
            if (asked && asked.catch) asked.catch(function () { /* refused */ });
        }
    }

    function reflectFullscreen() {
        var button = root.querySelector('[data-role="fullscreen"]');
        if (!button) return;
        var on = !!document.fullscreenElement;
        button.setAttribute("aria-pressed", on ? "true" : "false");
        button.textContent = on ? "Leave full screen" : "Full screen";
    }

    /* On a phone the mode switch rides in the same Menu the tabs do (queezz,
       2026-09-14, on his phone: the fixed Operate/Observe/Monitor bar "costs
       a permanent row… on mobile they belong maybe in the hamburger"). One
       element, moved between its two homes on the breakpoint — never a second
       copy, so the presses, the pressed state and the address all stay the
       one thing they already are. Above the breakpoint it is at the end of
       the status line at the head of the page, in every mode. */
    var PHONE = "(max-width: 620px)";

    /* Stop all outputs travels with it, and for the same reason: it is the
       rare press that zeroes gas and the cathode while a run keeps recording,
       so it stands at the foot of Operator and access on a desktop and in the
       Menu on a phone — never where a thumb finds it during a good run.

       `null` means "back where the page put you". */
    function dockTo(el, host) {
        if (!el) return;
        if (!el.homeSlot) {
            el.homeSlot = document.createComment("docked control");
            el.parentNode.insertBefore(el.homeSlot, el);
        }
        var wanted = host || el.homeSlot.parentNode;
        if (!wanted || el.parentNode === wanted) return;
        if (host) host.appendChild(el);
        else el.homeSlot.parentNode.insertBefore(el, el.homeSlot.nextSibling);
    }

    /* Where the mode switch stands on a phone — and it must be somewhere the
       mode it is in actually renders (queezz, 2026-09-14, on his phone:
       "Observe trapped me. No tri-state toggle anywhere"). Monitor takes the
       whole tab bar away, and 4.14.0 had just moved the switch into the Menu
       inside it, so Monitor became a room whose only door was the Escape key.
       Operate and Observe keep the bar, so there the Menu carries it;
       Monitor does not, so there it stays at home, at the end of the status
       line that Monitor keeps on the screen beside Display and Full screen
       (2026-10-07). One element, moved — never a second copy of a control
       that changes the page's shape. */
    function modeSwitchHost() {
        if (mode === "monitor") return null;   // no tab bar: home, on the strip
        if (window.matchMedia && window.matchMedia(PHONE).matches) {
            return document.getElementById("main-tabs");   // the phone's Menu
        }
        // A desktop in Operate or Observe: the tab bar's own right-end slot,
        // a row already on the screen, so the strip wraps for nothing.
        return document.querySelector('[data-role="tab-tools"]');
    }

    /* Where the four display tools stand (queezz, 2026-10-07: "Don't we have
       space somewhere on the top bar-ish for keeping 4 display pills there
       permanently?"). Beside the mode switch in the tab bar's slot on a
       desktop in Operate and Observe; at home on the strip in Monitor, which
       has no tab bar, and on any phone, where the Menu is navigation and
       these are not. */
    function displayToolsHost() {
        if (mode === "monitor") return null;
        if (window.matchMedia && window.matchMedia(PHONE).matches) return null;
        return document.querySelector('[data-role="tab-tools"]');
    }

    /* All of these are looked up from the document and never from `root`:
       once one has been docked into the Menu or the tab bar it is no longer
       inside the page element at all, and a `root`-scoped query would never
       find it again — which is exactly how Monitor kept the switch it had
       been told to give back. Sharing the tab bar's slot, the tools stand
       before the switch, whichever of the two arrived there first. */
    function dockModes() {
        var phone = Boolean(window.matchMedia && window.matchMedia(PHONE).matches);
        var menu = document.getElementById("main-tabs");
        var tools = document.querySelector('[data-role="display-tools"]');
        var toolsHost = displayToolsHost();
        var toggle = document.querySelector('[data-role="mode-switch"]');
        dockTo(tools, toolsHost);
        dockTo(toggle, modeSwitchHost());
        if (toolsHost && tools && toggle && toggle.parentNode === toolsHost) {
            toolsHost.insertBefore(tools, toggle);
        }
        dockTo(document.querySelector('[data-role="stop-all"]'), phone ? menu : null);
    }

    function setupModes() {
        var preset = displayTool("preset");
        if (preset) preset.addEventListener("change", function () {
            var chosen = preset.selectedIndex >= 0 ? preset.options[preset.selectedIndex] : null;
            if (chosen && chosen.value) applyPreset(chosen);
        });
        document.querySelectorAll(MODE_BUTTONS).forEach(function (button) {
            button.addEventListener("click", function () { setMode(button.dataset.mode); });
        });
        root.querySelectorAll('[data-role="leave-mode"]').forEach(function (button) {
            button.addEventListener("click", function () { setMode("observe"); });
        });
        root.querySelectorAll("[data-drawer]").forEach(function (button) {
            button.addEventListener("click", function () {
                var rail = document.getElementById(button.dataset.drawer);
                if (rail && rail.classList.contains("drawer-open")) closeDrawers();
                else openDrawer(button.dataset.drawer);
            });
        });
        root.querySelectorAll(".drawer-close").forEach(function (button) {
            button.addEventListener("click", closeDrawers);
        });
        var backdrop = document.querySelector(".drawer-backdrop");
        if (backdrop) backdrop.addEventListener("click", closeDrawers);
        var full = root.querySelector('[data-role="fullscreen"]');
        if (full) full.addEventListener("click", toggleFullscreen);
        document.addEventListener("fullscreenchange", reflectFullscreen);

        /* Escape always gets the reader out of wherever they are: out of an
           open drawer first, then one mode back towards Operate, so no mode
           is a room without a door. Monitor falls to Observe and Observe
           falls to Operate — a second, harmless way out beside the switch
           itself, which is on the screen in every mode.

           An open phone Menu is navigation.js's to close, and it says so by
           stopping the event; this only checks the same flag, in case the
           two listeners are registered the other way round. */
        document.addEventListener("keydown", function (event) {
            if (event.key !== "Escape") return;
            if (document.querySelector('.nav-toggle[aria-expanded="true"]')) return;
            if (root.querySelector(".rail.drawer-open")) { closeDrawers(); return; }
            if (mode === "monitor") setMode("observe");
            else if (mode === "observe") setMode("operate");
        });

        window.addEventListener("popstate", function () {
            mode = modeInAddress();
            applyMode();
        });
    }

    // -- rail controls -------------------------------------------------------

    function press(group, attribute, value) {
        root.querySelectorAll(group).forEach(function (button) {
            button.setAttribute("aria-pressed", String(button.dataset[attribute]) === String(value) ? "true" : "false");
        });
    }

    function setupRails() {
        [plasma, gauges, baratrons].forEach(watchQuietFold);
        /* The window cuts what this browser already holds. Nothing is asked
           of the rig: the samples are here, and Full is all of them. */
        var cut = displayTool("window");
        if (cut) cut.addEventListener("change", function () {
            view.window = Number(cut.value);
            remember();
            drawAll();
        });
        root.querySelectorAll("[data-channel]").forEach(function (button) {
            button.addEventListener("click", function () {
                var name = button.dataset.channel;
                // A deliberate restoration wins over automatic suppression.
                // Presets return every channel to its normal automatic policy.
                if (button.dataset.curveState === "flat" || button.dataset.curveState === "quiet") {
                    view.channels[name] = true;
                    view.pinned[name] = true;
                } else {
                    view.channels[name] = !view.channels[name];
                    view.pinned[name] = view.channels[name];
                }
                button.setAttribute("aria-pressed", view.channels[name] ? "true" : "false");
                remember();
                drawAll();
            });
        });
        root.querySelectorAll('[data-pressure-group]').forEach(function (button) {
            button.addEventListener('click', function () {
                view.pressureGroup = button.dataset.pressureGroup;
                applyPressureGrouping();
                remember();
                drawAll();
            });
        });
        root.querySelectorAll("[data-scale-ig]").forEach(function (button) {
            button.addEventListener("click", function () {
                view[view.pressureGroup === "vessel" ? "upstreamLog" : "igLog"] = button.dataset.scaleIg === "log";
                reflectPressureAxes();
                remember();
                drawAll();
            });
        });
        root.querySelectorAll("[data-scale-bar]").forEach(function (button) {
            button.addEventListener("click", function () {
                view[view.pressureGroup === "vessel" ? "downstreamLog" : "barLog"] = button.dataset.scaleBar === "log";
                reflectPressureAxes();
                remember();
                drawAll();
            });
        });
        /* The plasma panel's own left axis, pressed in its legend row. It
           redraws and nothing else: no request, no change to what is
           recorded, and the choice remembered with the rest of the view. */
        root.querySelectorAll("[data-scale-plasma]").forEach(function (button) {
            button.addEventListener("click", function () {
                view.plasmaScale = button.dataset.scalePlasma;
                press("[data-scale-plasma]", "scalePlasma", view.plasmaScale);
                remember();
                drawAll();
            });
        });
        var median = displayTool("smooth");
        if (median) median.addEventListener("change", function () {
            view.smooth = Number(median.value);
            remember();
            drawAll();
            pollState();   // the readouts follow the lines
        });
        root.querySelectorAll("[data-display]").forEach(function (button) {
            button.addEventListener("click", function () {
                if (mode === "monitor") view.monitorBig = button.dataset.display === "big";
                else view.big = button.dataset.display === "big";
                applyDisplay();
                remember();
                drawAll();
            });
        });
        /* One press, pressed for fast (queezz, 2026-10-07: "normal/fast is a
           toggle"). From the document: it travels with the display tools. */
        var poll = document.querySelector("[data-poll]");
        if (poll) poll.addEventListener("click", function () {
            fast = !fast;
            applyPoll();
            pollState();
            pollSeries();
            drawAll();   // the span labels say which rate is running
        });
    }

    /* Big is one class on the page: the charts keep their width, so there is
       nothing to redraw, and only the readout row's own height changes. */
    function applyDisplay() {
        var big = mode === "monitor" ? view.monitorBig : view.big;
        root.classList.toggle("live--big", big);
        press("[data-display]", "display", big ? "big" : "normal");
    }

    /* A press on a readout card hides it (queezz, 2026-10-07: "For some
       regimes I only need 2-3, so others get in the way on mobile"). The card
       stays where it is in the page and only its `hidden` flag changes, so
       one shown again stands at its own place in the grid. Each hidden card
       is said once more as a pill at the grid's end, in the card's pen, named
       as the folded row names it — the legend's own vocabulary: a dimmed pill
       is something switched off, and pressing it brings it back.

       All three modes share one hidden set, remembered with the rest of the
       view. Monitor was once exempt and showed every card; the same evening
       he asked for the selector there too ("The Monitor mode needs signal
       cards selector as all others do"). Nothing here touches the folded
       row, what is recorded, or the rig. */
    var CHIP_NAMES = {voltage_v: "Uc", current_a: "Ic"};

    function readoutKey(card) {
        return card.dataset.readout || card.dataset.cathodeReadout || card.dataset.boxReadout
            || card.dataset.hvReadout || "";
    }

    /* The cards a reader may hide and bring back: every card on the strip
       but one that is absent, the current box's before it has answered. */
    function readoutCards() {
        return Array.prototype.slice.call(
            root.querySelectorAll(".readouts > .readout:not([data-absent])"));
    }

    function readoutChip(card, key) {
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "pen readout-chip";
        chip.dataset.show = key;
        chip.setAttribute("aria-pressed", "false");
        var pen = card.style && card.style.getPropertyValue
            ? card.style.getPropertyValue("--pen").trim() : "";
        if (pen) chip.style.setProperty("--pen", pen);
        var dot = document.createElement("span");
        dot.className = "pen-dot";
        var name = document.createElement("span");
        name.textContent = CHIP_NAMES[key] || key;
        chip.appendChild(dot);
        chip.appendChild(name);
        chip.addEventListener("click", function () { showReadout(key); });
        return chip;
    }

    function paintHidden() {
        var chips = root.querySelector('[data-role="readout-chips"]');
        var count = 0;
        if (chips) while (chips.firstChild) chips.removeChild(chips.firstChild);
        readoutCards().forEach(function (card) {
            var key = readoutKey(card);
            var hidden = view.hiddenReadouts.indexOf(key) >= 0;
            card.hidden = hidden;
            card.setAttribute("aria-pressed", hidden ? "false" : "true");
            card.tabIndex = 0;
            card.removeAttribute("aria-disabled");
            if (hidden && chips) {
                chips.appendChild(readoutChip(card, key));
                count += 1;
            }
        });
        if (chips) chips.hidden = count === 0;
    }

    function focusOn(target) {
        if (target && target.focus) target.focus({preventScroll: true});
    }

    function hideReadout(key) {
        if (!key) return;
        if (view.hiddenReadouts.indexOf(key) < 0) view.hiddenReadouts.push(key);
        remember();
        paintHidden();
        // The card the reader was on has left; the pill that brings it back
        // takes the focus, so a keyboard is not dropped to the page's top.
        focusOn(root.querySelector('[data-role="readout-chips"] [data-show="' + key + '"]'));
    }

    function showReadout(key) {
        view.hiddenReadouts = view.hiddenReadouts.filter(function (kept) { return kept !== key; });
        remember();
        paintHidden();
        focusOn(readoutCards().filter(function (card) { return readoutKey(card) === key; })[0]);
    }

    function setupReadouts() {
        // Every card, an absent one too: it may arrive while the page is open.
        Array.prototype.slice.call(root.querySelectorAll(".readouts > .readout")).forEach(function (card) {
            card.addEventListener("click", function () { hideReadout(readoutKey(card)); });
            card.addEventListener("keydown", function (event) {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();   // a space would scroll the page
                hideReadout(readoutKey(card));
            });
        });
    }

    var stateTimer = null;
    var seriesTimer = null;

    function applyPoll() {
        var poll = document.querySelector("[data-poll]");
        if (poll) poll.setAttribute("aria-pressed", fast ? "true" : "false");
        if (stateTimer) window.clearInterval(stateTimer);
        if (seriesTimer) window.clearInterval(seriesTimer);
        // The readouts come from /api/state, so both have to speed up for a
        // number under the desk to keep pace with the chart beside it. The
        // series keeps whatever window the reader chose; fast is a rate, not
        // a view.
        stateTimer = window.setInterval(pollState, fast ? FAST_MS : STATE_MS);
        seriesTimer = window.setInterval(pollSeries, fast ? FAST_MS : SERIES_MS);
    }

    function reflectView() {
        choose("window", view.window);
        choose("smooth", view.smooth);
        reflectChannels();
        reflectPreset();
        press("[data-scale-ig]", "scaleIg", view.igLog ? "log" : "lin");
        press("[data-scale-bar]", "scaleBar", view.barLog ? "log" : "lin");
        press("[data-scale-plasma]", "scalePlasma", view.plasmaScale);
        applyDisplay();
    }

    function setup() {
        recall();
        reflectView();
        if (window.matchMedia) {
            var watch = window.matchMedia(PHONE);
            var moved = function () { dockModes(); };
            if (watch.addEventListener) watch.addEventListener("change", moved);
            else if (watch.addListener) watch.addListener(moved);
        }
        applyPressureGrouping();
        setupRails();
        setupModes();
        setupReadouts();
        applyMode();
        reflectFullscreen();
        root.addEventListener("controlunit:refresh", pollState);
        drawAll();
        pollState();
        fillFromRing();
        applyPoll();
        var pending = null;
        window.addEventListener("resize", function () {
            if (pending) window.clearTimeout(pending);
            pending = window.setTimeout(drawAll, 80);
        });
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
    else setup();
}());
