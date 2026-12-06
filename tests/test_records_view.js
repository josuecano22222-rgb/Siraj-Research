/* siraj-records-view.js — ordering, grouping and row markup for the Explorer's
 * Mapped-records list.
 *
 * These checks run against the real module with a jsdom document, so a
 * regression in "which record comes first", "does the header count match" or
 * "does an approximate pin say so" fails here rather than on the map.
 */
const assert = require('assert');
const path = require('path');
const { JSDOM } = require('jsdom');

const dom = new JSDOM('<!doctype html><html><body></body></html>');
global.window = dom.window;
global.document = dom.window.document;

const View = require(path.join(__dirname, '..', 'siraj_research', 'public', 'js', 'siraj-records-view.js'));

let pass = 0;
const check = (name, fn) => { fn(); pass += 1; console.log('  ok  ' + name); };

/* A translate() that marks what it touched, so we can prove every visible
 * string goes through it (Arabic is the shipped default locale). */
const seen = [];
const __ = (text, args) => {
	seen.push(text);
	return args && args.length ? text.replace(/\{(\d+)\}/g, (m, i) => String(args[Number(i)])) : text;
};

const TYPES = ['Parcel', 'Building', 'Well'];
const COLORS = { Parcel: '#2f7f8f', Building: '#b26a4c', Well: '#6a7a7e' };
const POINTS = [
	{ doctype: 'Building', name: 'BLD-10', label: 'House ten', latitude: 31.9, longitude: 35.2, geo_precision: 'exact', location_source: 'direct' },
	{ doctype: 'Parcel', name: 'PRC-2', label: 'Parcel two', latitude: 31.78, longitude: 35.23, geo_precision: 'approximate', geo_uncertainty_m: 250 },
	{ doctype: 'Parcel', name: 'PRC-10', label: 'Parcel ten', latitude: 31.79, longitude: 35.24, geo_precision: 'city', location_source: 'inferred_from_parent' },
	{ doctype: 'Well', name: 'WLL-1', label: '', latitude: 31.5, longitude: 35.0, geo_precision: 'exact' },
];

check('type mode orders by legend order, then name numerically', () => {
	const out = View.order(POINTS, { types: TYPES, mode: 'type' }).map(p => p.name);
	assert.deepStrictEqual(out, ['PRC-2', 'PRC-10', 'BLD-10', 'WLL-1']);
});

check('name mode ignores type and still sorts numerically', () => {
	const out = View.order(POINTS, { types: TYPES, mode: 'name' }).map(p => p.name);
	assert.deepStrictEqual(out, ['BLD-10', 'PRC-2', 'PRC-10', 'WLL-1']);
});

check('distance mode puts the nearest point first and breaks ties by name', () => {
	const out = View.order(POINTS, { types: TYPES, mode: 'distance', center: { lat: 31.782, lng: 35.232 } });
	assert.strictEqual(out[0].name, 'PRC-2');
	assert.strictEqual(out[out.length - 1].name, 'WLL-1');
});

check('an unknown DocType sorts after the known ones instead of being dropped', () => {
	const extra = POINTS.concat([{ doctype: 'Zzz', name: 'ZZZ-1', label: 'Later' }]);
	const out = View.order(extra, { types: TYPES, mode: 'type' });
	assert.strictEqual(out.length, extra.length);
	assert.strictEqual(out[out.length - 1].name, 'ZZZ-1');
});

check('order() never mutates the caller array', () => {
	const input = POINTS.slice();
	View.order(input, { types: TYPES, mode: 'name' });
	assert.deepStrictEqual(input.map(p => p.name), POINTS.map(p => p.name));
});

check('group() returns one run per DocType, in order', () => {
	const groups = View.group(View.order(POINTS, { types: TYPES, mode: 'type' }));
	assert.deepStrictEqual(groups.map(g => g.doctype), ['Parcel', 'Building', 'Well']);
	assert.deepStrictEqual(groups[0].points.map(p => p.name), ['PRC-2', 'PRC-10']);
});

check('flags() is silent for an exact, directly entered coordinate', () => {
	assert.deepStrictEqual(View.flags(POINTS[0], __), []);
});

check('flags() reports approximate precision with its uncertainty', () => {
	const flags = View.flags(POINTS[1], __);
	assert.strictEqual(flags.length, 1);
	assert.strictEqual(flags[0].kind, 'precision');
	assert.ok(/250/.test(flags[0].label), 'the metre figure must be visible');
	assert.ok(/250/.test(flags[0].title));
});

check('flags() marks inferred provenance separately from precision', () => {
	const kinds = View.flags(POINTS[2], __).map(f => f.kind);
	assert.deepStrictEqual(kinds, ['precision', 'provenance']);
});

const host = () => {
	const node = document.createElement('div');
	return node;
};

check('render() draws a sticky group header with the true per-type total', () => {
	const node = host();
	const res = View.render(node, {
		points: POINTS, total: 4, limit: 100, mode: 'type',
		types: TYPES, colors: COLORS, translate: __,
	});
	assert.deepStrictEqual(res, { shown: 4, total: 4, hasMore: false });
	const heads = node.querySelectorAll('.sx-rec-group-head');
	assert.strictEqual(heads.length, 3);
	const parcel = node.querySelectorAll('.sx-rec-group')[0];
	assert.strictEqual(parcel.querySelector('.sx-rec-group-label').textContent, 'Parcel');
	assert.strictEqual(parcel.querySelector('.sx-rec-group-count').textContent, '2');
	assert.strictEqual(parcel.getAttribute('aria-label'), 'Parcel · 2');
	assert.strictEqual(parcel.querySelector('.sx-rec-swatch').style.background.includes('rgb(47, 127, 143)'), true);
});

check('render() puts the record name on every row, not just the label', () => {
	const node = host();
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __ });
	const names = Array.from(node.querySelectorAll('.sx-item-name')).map(n => n.textContent);
	assert.deepStrictEqual(names, ['PRC-2', 'PRC-10', 'BLD-10', 'WLL-1']);
});

check('render() falls back to the name when a record has no label', () => {
	const node = host();
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __ });
	const rows = node.querySelectorAll('.sx-record-item');
	const well = rows[rows.length - 1];
	assert.strictEqual(well.querySelector('.sx-item-label').textContent, 'WLL-1');
});

check('render() honours the limit and reports that more remain', () => {
	const node = host();
	const res = View.render(node, { points: POINTS, total: 4, limit: 2, mode: 'type', types: TYPES, colors: COLORS, translate: __ });
	assert.deepStrictEqual(res, { shown: 2, total: 4, hasMore: true });
	assert.strictEqual(node.querySelectorAll('.sx-record-item').length, 2);
});

check('render() marks the selected row for assistive tech', () => {
	const node = host();
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __, selected: POINTS[1] });
	const selected = node.querySelector('.sx-record-item.is-selected');
	assert.ok(selected, 'a selected row must be marked');
	assert.strictEqual(selected.getAttribute('aria-current'), 'true');
	assert.strictEqual(selected.getAttribute('data-sx-name'), 'PRC-2');
	assert.strictEqual(node.querySelectorAll('.sx-record-item.is-selected').length, 1);
});

check('render() shows a filtered-empty message distinct from an empty dataset', () => {
	const filtered = host();
	View.render(filtered, { points: [], total: 7, limit: 100, translate: __ });
	assert.ok(/No records match the filters/.test(filtered.textContent));
	assert.strictEqual(filtered.querySelector('button'), null, 'no clear button when nothing is filtered out to restore');

	const bare = host();
	View.render(bare, { points: [], total: 0, translate: __ });
	assert.ok(/No located records/.test(bare.textContent));
});

check('render() offers Clear filters only when data exists but is all filtered out', () => {
	const node = host();
	let cleared = 0;
	View.render(node, {
		points: [], total: 0, limit: 100, translate: __,
		hasUnfilteredData: true, onClearFilters: () => { cleared += 1; },
	});
	const btn = node.querySelector('.sx-rec-empty button');
	assert.ok(btn, 'the only way out of an empty list must be on the list');
	btn.dispatchEvent(new dom.window.MouseEvent('click'));
	assert.strictEqual(cleared, 1);
});

check('render() passes every visible string through translate()', () => {
	const node = host();
	seen.length = 0;
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __ });
	['Parcel', 'Building', 'Well', 'Approximate', 'City-level', 'Inferred'].forEach(s => {
		assert.ok(seen.indexOf(s) >= 0, s + ' was not translated');
	});
});

check('render() writes user data through textContent, never as markup', () => {
	const node = host();
	const nasty = [{ doctype: 'Parcel', name: '<img src=x onerror=alert(1)>', label: '<b>bold</b>', latitude: 1, longitude: 2 }];
	View.render(node, { points: nasty, total: 1, limit: 100, mode: 'name', types: TYPES, colors: COLORS, translate: __ });
	assert.strictEqual(node.querySelector('img'), null);
	assert.strictEqual(node.querySelector('b'), null);
	assert.strictEqual(node.querySelector('.sx-item-label').textContent, '<b>bold</b>');
});

check('render() on a missing host is a no-op rather than a crash', () => {
	assert.deepStrictEqual(View.render(null, { points: POINTS }), { shown: 0, total: 0, hasMore: false });
});

check('rows are buttons, so the list is keyboard reachable', () => {
	const node = host();
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __ });
	const rows = node.querySelectorAll('.sx-record-item');
	assert.strictEqual(rows.length, 4);
	Array.from(rows).forEach(r => {
		assert.strictEqual(r.tagName, 'BUTTON');
		assert.strictEqual(r.type, 'button');
	});
});

check('onSelect() receives the point, not the event', () => {
	const node = host();
	let got = null;
	View.render(node, { points: POINTS, total: 4, limit: 100, mode: 'type', types: TYPES, colors: COLORS, translate: __, onSelect: p => { got = p; } });
	node.querySelector('.sx-record-item').dispatchEvent(new dom.window.MouseEvent('click'));
	assert.strictEqual(got, POINTS[1]);
});

console.log('\nRecords list view: ' + pass + '/' + pass + ' checks passed');
