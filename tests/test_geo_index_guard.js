/* siraj-geo-worker.js — the offline reverse-geocoder's index and queries.
 *
 * The worker is loaded in a sandbox with a fake `self`, so the index-building
 * and point-in-polygon paths are exercised exactly as the browser runs them.
 *
 * Why these checks exist: `site1.local` reported
 *   [SIRAJ] offline geo index ready: 0 polygons, 0 places, version 0
 * — the client had loaded the empty package the server builds when no boundary
 * dataset is active, called it "ready", and then answered `no_index` to every
 * lookup, so country and governorate never filled and nothing said why. The
 * worker now reports `usable`, and the client refuses to treat an empty index
 * as an offline capability.
 */
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SOURCE = fs.readFileSync(
	path.join(__dirname, '..', 'siraj_research', 'public', 'js', 'siraj-geo-worker.js'),
	'utf8'
);

function boot() {
	const outbox = [];
	const sandbox = {
		self: {
			onmessage: null,
			postMessage: (msg) => outbox.push(msg),
		},
		console,
	};
	sandbox.self.self = sandbox.self;
	vm.createContext(sandbox);
	vm.runInContext(SOURCE, sandbox, { filename: 'siraj-geo-worker.js' });
	return {
		send: (msg) => sandbox.self.onmessage({ data: msg }),
		drain: () => outbox.splice(0, outbox.length),
	};
}

/* A 1x1 degree square, in the [level, pcode, parent, name_en, name_ar,
 * rings, linked_name] row shape build_package emits. */
const SQUARE = [
	1, 'PS-RAM', 'PS', 'Ramallah', 'رام الله',
	[[[[35.0, 31.9], [36.0, 31.9], [36.0, 32.9], [35.0, 32.9], [35.0, 31.9]]]],
	null,
];

let pass = 0;
const check = (name, fn) => {
	fn();
	pass += 1;
	console.log('  ok  ' + name);
};

check('an empty package reports itself as unusable', () => {
	const w = boot();
	w.send({ type: 'load', package: { polygons: [], places: [], version: 0 } });
	const [ready] = w.drain();
	assert.strictEqual(ready.type, 'ready');
	assert.strictEqual(ready.count, 0);
	assert.strictEqual(ready.places, 0);
	assert.strictEqual(ready.usable, false, '0 polygons must not look like a working index');
});

check('a package with geometry reports itself as usable', () => {
	const w = boot();
	w.send({ type: 'load', package: { polygons: [SQUARE], places: [], version: 7 } });
	const [ready] = w.drain();
	assert.strictEqual(ready.count, 1);
	assert.strictEqual(ready.version, 7);
	assert.strictEqual(ready.usable, true);
});

check('a query inside the polygon resolves the administrative row', () => {
	const w = boot();
	w.send({ type: 'load', package: { polygons: [SQUARE], places: [], version: 1 } });
	w.drain();
	w.send({ type: 'query', id: 1, lat: 32.4, lon: 35.5 });
	const [result] = w.drain();
	assert.strictEqual(result.type, 'result');
	assert.strictEqual(result.result.on_land, true);
	const row = result.result.admin_chain.governorate;
	assert.ok(row, 'the containing level must be returned');
	assert.strictEqual(row.pcode, 'PS-RAM');
	assert.strictEqual(result.result.source, 'offline-worker');
});

check('a query outside the polygon is not on land', () => {
	const w = boot();
	w.send({ type: 'load', package: { polygons: [SQUARE], places: [], version: 1 } });
	w.drain();
	w.send({ type: 'query', id: 2, lat: 10.0, lon: 10.0 });
	const [result] = w.drain();
	assert.strictEqual(result.result.on_land, false);
	assert.strictEqual(result.result.nearest_place, null);
});

check('a query with no index says so instead of pretending', () => {
	const w = boot();
	w.send({ type: 'clear' });
	w.drain();
	w.send({ type: 'query', id: 3, lat: 32.4, lon: 35.5 });
	const [result] = w.drain();
	assert.strictEqual(result.result.on_land, false);
	assert.ok(result.result.warnings.includes('no_index'), 'the caller must be able to tell why');
});

check('invalid coordinates are rejected, not resolved to 0,0', () => {
	const w = boot();
	w.send({ type: 'load', package: { polygons: [SQUARE], places: [], version: 1 } });
	w.drain();
	w.send({ type: 'query', id: 4, lat: 999, lon: 999 });
	const [result] = w.drain();
	assert.strictEqual(result.result.on_land, false);
	assert.ok(result.result.warnings.includes('invalid_coordinates'));
});

console.log('\nGeo worker index: ' + pass + '/' + pass + ' checks passed');
