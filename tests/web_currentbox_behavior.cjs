const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

/* The current box's card beside Ip and its entry on the folded line, as
   much of them as `paintCurrentBox` touches. queezz, 2026-12-13: "if it's
   not running or wired, we don't get noisy errors or empty columns". So a
   box never seen stays absent, and absent is not hidden-by-a-press: the
   pills that bring a hidden card back are repainted when it arrives. */
function page({seen = false} = {}) {
    const attrs = seen ? {} : {'data-absent': ''};
    const value = {innerHTML: '—'};
    const note = {textContent: ''};
    const card = {
        hidden: !seen, dataset: {},
        hasAttribute: (name) => Object.prototype.hasOwnProperty.call(attrs, name),
        setAttribute: (name, v) => { attrs[name] = v; },
        removeAttribute: (name) => { delete attrs[name]; },
        querySelector: (selector) => selector.indexOf('value') !== -1 ? value : note
    };
    const foldValue = {textContent: '—'};
    const fold = {hidden: !seen, querySelector: () => foldValue};
    let repaints = 0;
    const root = {querySelector(selector) {
        if (selector.indexOf('data-box-readout') !== -1) return card;
        if (selector.indexOf('data-fold-box') !== -1) return fold;
        return null;
    }};
    const timers = [];
    const window = {
        setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
        clearTimeout: (id) => { if (id && timers[id - 1]) timers[id - 1].fn = null; }
    };
    const context = vm.createContext({root, window,
        valueHtml: (v, unit) => (v === null ? '—' : String(v) + ' ' + unit),
        foldValue: (v) => v.toFixed(2),
        paintHidden: () => { repaints += 1; }});
    const source = fs.readFileSync(path.join(__dirname, '../controlunit/web/static/js/live.js'), 'utf8');
    vm.runInContext(source.slice(source.indexOf('    var BOX_TAGS'), source.indexOf('    function pollState()')), context);
    return {paint: context.paintCurrentBox, card, fold, attrs, timers,
        fire: () => { const live = timers.filter((x) => x.fn); const last = live[live.length - 1];
                      if (last) { const fn = last.fn; last.fn = null; fn(); } return last; },
        absent: () => Object.prototype.hasOwnProperty.call(attrs, 'data-absent'),
        value: () => value.innerHTML, word: () => note.textContent,
        folded: () => foldValue.textContent, repaints: () => repaints};
}

test('a box never seen stays absent, whatever its state says', () => {
    const p = page();
    p.paint({seen: false, status: 'searching', wire: ''});
    assert.equal(p.absent(), true);
    assert.equal(p.card.hidden, true);
    assert.equal(p.fold.hidden, true);
    assert.equal(p.repaints(), 0);
});

test('the first reading puts the card beside Ip and reads it with its wire', () => {
    const p = page();
    p.paint({seen: true, status: 'ok', current_a: 1.234, sample_status: 'ok', wire: 'anode'});
    assert.equal(p.absent(), false);
    assert.equal(p.fold.hidden, false);
    // The pills are repainted once, so the card joins the hide-and-show set
    // and a press can put it away like any other.
    assert.equal(p.repaints(), 1);
    assert.equal(p.value(), '1.234 A');
    assert.equal(p.word(), 'anode');
    assert.equal(p.folded(), '1.23 A');
    assert.equal(p.card.dataset.lost, 'false');
    p.paint({seen: true, status: 'ok', current_a: 1.3, sample_status: 'ok', wire: 'anode'});
    assert.equal(p.repaints(), 1);   // no repaint while nothing arrives or leaves
});

test('a box that went quiet keeps its card, with a dash and why', () => {
    const p = page({seen: true});
    for (const [status, word] of [['lost', 'lost'], ['stale', 'stale'], ['stopped', 'stopped'],
                                  ['searching', 'searching'], ['idle', 'stopped']]) {
        p.paint({seen: true, status, wire: 'anode'});
        assert.equal(p.value(), '—');
        assert.equal(p.word(), word);
        assert.equal(p.folded(), '—');
        assert.equal(p.card.dataset.lost, 'true');
        assert.equal(p.absent(), false);
    }
});

test('a bad sample is the box\'s own word and no number', () => {
    const p = page({seen: true});
    p.paint({seen: true, status: 'ok', current_a: null, sample_status: 'fault', wire: 'anode'});
    assert.equal(p.value(), '—');
    assert.equal(p.word(), 'fault');
});

test('a page that cannot reach the rig leaves the card where it was', () => {
    const p = page({seen: true});
    p.paint({status: 'unreachable'});
    assert.equal(p.absent(), false);
    assert.equal(p.word(), 'unreachable');
    const q = page();
    q.paint({status: 'unreachable'});
    assert.equal(q.absent(), true);
    assert.equal(q.repaints(), 0);
});

test('a restarted program that has not seen the box takes the card away again', () => {
    const p = page({seen: true});
    p.paint({seen: false, status: 'searching'});
    assert.equal(p.absent(), true);
    assert.equal(p.card.hidden, true);
    assert.equal(p.fold.hidden, true);
    assert.equal(p.repaints(), 1);
});

test('a fresh reading runs out on the page when no answer follows', () => {
    const p = page();
    p.paint({seen: true, status: 'ok', current_a: 0.5, sample_status: 'ok', wire: 'anode',
             age_s: 0.5, stale_after_s: 3.0});
    assert.equal(p.value(), '0.5 A');
    const timer = p.fire();
    assert.equal(timer.ms, 2500);
    assert.equal(p.value(), '—');
    assert.equal(p.word(), 'stale');
    assert.equal(p.card.dataset.lost, 'true');
    assert.equal(p.absent(), false);
});

test('a new answer cancels the old expiry', () => {
    const p = page({seen: true});
    p.paint({seen: true, status: 'ok', current_a: 0.5, sample_status: 'ok', age_s: 0, stale_after_s: 3});
    p.paint({seen: true, status: 'ok', current_a: 0.6, sample_status: 'ok', age_s: 0, stale_after_s: 3});
    assert.equal(p.timers.filter((x) => x.fn).length, 1);
});

test('a bad sample with no number is dimmed and says so', () => {
    const p = page({seen: true});
    p.paint({seen: true, status: 'ok', current_a: null, sample_status: 'garbled', wire: 'anode'});
    assert.equal(p.value(), '—');
    assert.equal(p.word(), 'garbled');
    assert.equal(p.card.dataset.lost, 'true');
});
