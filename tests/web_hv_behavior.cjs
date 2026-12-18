const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

/* The HV bias supply's two cards, as much of them as `paintHV` touches.
   The second Kikusui (2026-12-18): absent until it has answered, by the
   current box's rule, and its numbers never padded past the supply's own
   answer, because its meter is built for amperes and is read at a few
   milliamperes. */
function page({seen = false} = {}) {
    let repaints = 0;
    const cards = ['Uhv', 'Ihv'].map((key) => {
        const attrs = seen ? {} : {'data-absent': ''};
        const value = {textContent: '—'};
        const note = {textContent: ''};
        return {
            attrs, value, note, hidden: !seen, dataset: {hvReadout: key},
            hasAttribute: (name) => Object.prototype.hasOwnProperty.call(attrs, name),
            setAttribute: (name, v) => { attrs[name] = v; },
            removeAttribute: (name) => { delete attrs[name]; },
            querySelector: (selector) => selector.indexOf('value') !== -1 ? value : note
        };
    });
    const root = {querySelectorAll(selector) {
        return selector.indexOf('data-hv-readout') !== -1 ? cards : [];
    }};
    const context = vm.createContext({root, paintHidden: () => { repaints += 1; }});
    const source = fs.readFileSync(path.join(__dirname, '../controlunit/web/static/js/live.js'), 'utf8');
    vm.runInContext(source.slice(source.indexOf('    var HV_TAGS'), source.indexOf('    function pollState()')), context);
    const [volts, amps] = cards;
    return {paint: context.paintHV, short: context.shortNumber, volts, amps,
        absent: () => cards.every((c) => Object.prototype.hasOwnProperty.call(c.attrs, 'data-absent')),
        present: () => cards.every((c) => !Object.prototype.hasOwnProperty.call(c.attrs, 'data-absent')),
        repaints: () => repaints};
}

test('a supply never seen stays absent, whatever its state says', () => {
    const p = page();
    for (const status of ['idle', 'connecting', 'unavailable', 'stopped']) {
        p.paint({seen: false, status});
    }
    assert.equal(p.absent(), true);
    assert.equal(p.volts.hidden, true);
    assert.equal(p.amps.hidden, true);
    assert.equal(p.repaints(), 0);
});

test('the first answer brings both cards, once, with the output state', () => {
    const p = page();
    p.paint({seen: true, status: 'ok', voltage_v: 649.8, current_a: 0.0021, output_on: 1});
    assert.equal(p.present(), true);
    assert.equal(p.repaints(), 1);
    assert.equal(p.volts.value.textContent, ' 649.8');
    assert.equal(p.amps.value.textContent, ' 2.1');
    assert.equal(p.volts.note.textContent, 'output on');
    assert.equal(p.amps.dataset.lost, 'false');
    p.paint({seen: true, status: 'ok', voltage_v: 0, current_a: 0, output_on: 0});
    assert.equal(p.repaints(), 1);
    assert.equal(p.volts.value.textContent, '0');
    assert.equal(p.amps.note.textContent, 'output off');
});

test('the current is never written with digits the supply did not give', () => {
    const p = page();
    assert.equal(p.short(0.002, 1000), '2');
    assert.equal(p.short(0.0012, 1000), '1.2');
    assert.equal(p.short(0.00123, 1000), '1.23');
    assert.equal(p.short(650, 1), '650');
    assert.equal(p.short(-0.0000000001, 1000), '0');
    assert.equal(p.short(NaN, 1), null);
    assert.equal(p.short(undefined, 1), null);
});

test('a supply that went quiet keeps its cards, with a dash and why', () => {
    const p = page({seen: true});
    for (const [status, word] of [['unavailable', 'LAN lost'], ['stale', 'stale'],
                                  ['stopped', 'stopped'], ['idle', 'stopped'],
                                  ['connecting', 'connecting']]) {
        p.paint({seen: true, status});
        assert.equal(p.volts.value.textContent, '—');
        assert.equal(p.amps.value.textContent, '—');
        assert.equal(p.amps.note.textContent, word);
        assert.equal(p.volts.dataset.lost, 'true');
        assert.equal(p.present(), true);
    }
});

test('a page that cannot reach the rig leaves the cards where they were', () => {
    const p = page({seen: true});
    p.paint({status: 'unreachable'});
    assert.equal(p.present(), true);
    assert.equal(p.amps.note.textContent, 'unreachable');
    const q = page();
    q.paint({status: 'unreachable'});
    assert.equal(q.absent(), true);
});

test('simulated readings say so', () => {
    const p = page();
    p.paint({seen: true, status: 'dummy', voltage_v: 0, current_a: 0, output_on: 0});
    assert.equal(p.volts.note.textContent, 'SIM · output off');
});
