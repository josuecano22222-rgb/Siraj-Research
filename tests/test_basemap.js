// The map below the records (siraj-basemap.js) with Leaflet and a bench that can fail.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const DRAWN = 510, REAL = 256;
const LAYERS = [
	{ key: 'standard', label: 'OpenStreetMap', attribution: 'OSM', minZoom: 0, maxZoom: 19, overlay: false },
	{ key: 'aerial', label: 'Esri', attribution: 'ESRI', minZoom: 0, maxZoom: 19, overlay: false },
	{ key: 'local', label: 'Local map', attribution: 'NATURAL EARTH', minZoom: 0, maxZoom: 19, overlay: false },
];

function page(bench) {
	const dom = new JSDOM('<!doctype html><div id="map"></div>', {
		url: 'https://bench.example/desk', runScripts: 'outside-only', pretendToBeVisual: true,
	});
	const w = dom.window, timers = new Map(), tiles = [], asked = [];
	let id = 0, now = 0;
	// Time passes when the test says so.
	w.setTimeout = (run, wait) => { timers.set(++id, { run, at: now + (wait || 0) }); return id; };
	w.clearTimeout = number => timers.delete(number);
	w.requestAnimationFrame = run => w.setTimeout(run, 0);
	for (const [name, value] of [['clientWidth', 512], ['clientHeight', 512]]) {
		Object.defineProperty(w.document.getElementById('map'), name, { value });
	}
	Object.defineProperty(w.HTMLImageElement.prototype, 'src', {
		set(url) {
			if (!url.includes('tile_cache.tile')) return;
			tiles.push(url);
			const width = bench.tile(url);
			Object.defineProperty(this, 'naturalWidth', { value: width, configurable: true });
			queueMicrotask(() => this.dispatchEvent(new w.Event(width ? 'load' : 'error')));
		},
	});
	w.fetch = async url => {
		asked.push(url);
		if (url.includes('countries-110m')) return { ok: true, json: async () => ({ objects: {} }) };
		const answer = bench.answer(url);
		return answer ? { ok: true, json: async () => ({ message: answer }) } : { ok: false, status: 502 };
	};
	w.__ = text => text;
	w.frappe = { boot: { lang: 'en' }, utils: { escape_html: text => text.replace(/</g, '&lt;') } };
	w.topojson = { feature: () => ({ type: 'FeatureCollection', features: [] }) };
	w.AbortSignal.timeout = () => undefined;
	w.eval(fs.readFileSync('siraj_research/public/vendor/leaflet/leaflet.js', 'utf8'));
	w.eval(fs.readFileSync('siraj_research/public/js/siraj-server.js', 'utf8'));
	w.eval(fs.readFileSync('siraj_research/public/js/siraj-basemap.js', 'utf8'));
	const map = w.L.map('map', { zoomAnimation: false, fadeAnimation: false }).setView([33, 44], 5);
	const settle = () => new Promise(done => setImmediate(done));
	return {
		w, map, tiles, asked, settle,
		basemap: () => w.SirajBasemap.attach(map),
		notice: () => w.document.querySelector('.siraj-map-notice'),
		text: selector => [...w.document.querySelectorAll(selector)].map(node => node.textContent),
		async pass(seconds) {
			const end = now + seconds * 1000;
			for (;;) {
				const [next] = [...timers].filter(([, timer]) => timer.at <= end).sort((a, b) => a[1].at - b[1].at);
				if (!next) break;
				timers.delete(next[0]);
				now = next[1].at;
				next[1].run();
				await settle();
			}
			now = end;
			await settle();
		},
	};
}

/** A bench whose provider can be switched. */
function bench(state) {
	return {
		tile: () => (state.provider === 'ready' ? REAL : DRAWN),
		answer(url) {
			if (state.down) return null;
			if (url.includes('active_layer')) return { layers: state.layers || LAYERS };
			if (url.includes('.provider')) {
				return state.provider === 'ready' ? { state: 'ready' }
					: { state: state.provider, text: 'No internet.', retry_in: 30 };
			}
			if (url.includes('.labels')) return [{ name_en: 'Iraq <b>', lat: 33, lon: 44, level: 0 }];
			return null;
		},
	};
}

test('without its provider the map shows the local tiles, says so and credits their source', async () => {
	const state = { provider: 'paused' }, p = page(bench(state));
	p.basemap();
	await p.settle();
	assert.ok(p.tiles.length >= 4 && p.tiles.every(url => url.includes('layer=standard')));
	await p.pass(3);
	assert.equal(p.notice().hidden, false);
	assert.equal(p.notice().textContent, 'Local map. No internet.');
	assert.match(p.text('.leaflet-control-attribution')[0], /NATURAL EARTH/);
	assert.deepEqual(p.text('.siraj-map-name'), ['Iraq <b>'], 'names are text, not markup');
	assert.ok(p.asked.every(url => url.startsWith('/')), 'the browser asks nobody but the bench');
});

test('one tile finds out whether the provider is back, and then the others follow', async () => {
	const state = { provider: 'paused' }, p = page(bench(state));
	p.basemap();
	await p.settle();
	await p.pass(2);
	const shown = p.tiles.length;

	state.provider = 'trying';
	await p.pass(32);
	assert.equal(p.tiles.length, shown + 1, 'a dead provider is not asked for all tiles again');
	assert.equal(p.notice().hidden, false, 'nothing is better yet');

	state.provider = 'ready';
	await p.pass(6);
	assert.equal(p.tiles.length, 2 * shown + 1);
	assert.equal(p.notice().hidden, true);
	assert.deepEqual(p.text('.siraj-map-name'), []);
	assert.doesNotMatch(p.text('.leaflet-control-attribution')[0], /NATURAL EARTH/);

	const requests = p.asked.length;
	await p.pass(1000);
	assert.equal(p.asked.length, requests, 'a complete map asks nothing more');
});

test('a tile that the provider does not have is not asked for again and again', async () => {
	const p = page({ ...bench({ provider: 'ready' }), tile: () => DRAWN });
	p.basemap();
	await p.settle();
	const shown = p.tiles.length;
	await p.pass(1000);
	assert.equal(p.tiles.length, 3 * shown);
	assert.equal(p.notice().hidden, true, 'the provider works: there is nothing to say');
});

test('the outlines stay when the bench is gone, and the map comes back with it', async () => {
	const state = { provider: 'ready', down: true }, p = page(bench(state));
	p.basemap();
	await p.settle();
	assert.match(p.notice().textContent, /server does not answer/);
	assert.ok(p.map.getPane('sirajLand'));
	state.down = false;
	await p.pass(15);
	assert.ok(p.tiles.length >= 4);
	assert.equal(p.notice().hidden, true);
});

test('a reconnected browser does not wait for the next try', async () => {
	const state = { provider: 'paused' }, p = page(bench(state));
	p.basemap();
	await p.settle();
	await p.pass(2);
	state.provider = 'ready';
	p.w.dispatchEvent(new p.w.Event('online'));
	await p.pass(0);
	assert.equal(p.notice().hidden, true);
});

test('only the layers that the site offers can be chosen, and the choice is kept', async () => {
	const p = page(bench({ provider: 'ready' }));
	const basemap = p.basemap(), control = basemap.control().addTo(p.map);
	await p.settle();
	const buttons = () => [...control.getContainer().querySelectorAll('button')]
		.filter(button => !button.hidden).map(button => button.textContent);
	assert.deepEqual(buttons(), ['Standard', 'Satellite', 'Local map', 'Natural Earth Vector']);

	control.getContainer().querySelector('[data-basemap=satellite]').click();
	await p.settle();
	assert.match(p.tiles.at(-1), /layer=aerial/);
	assert.equal(p.w.localStorage.getItem('siraj.basemap.mode'), 'satellite');
	assert.equal(control.getContainer().querySelector('.is-active').textContent, 'Satellite');
});

test('a chosen layer that the site no longer offers gives way to the standard one', async () => {
	const p = page(bench({ provider: 'ready' }));
	p.w.localStorage.setItem('siraj.basemap.mode', 'hybrid');
	p.basemap();
	await p.settle();
	assert.match(p.tiles.at(-1), /layer=standard/);
});

test('a closed map asks nothing more', async () => {
	const p = page(bench({ provider: 'paused' }));
	p.basemap();
	await p.settle();
	p.map.remove();
	const requests = p.asked.length + p.tiles.length;
	await p.pass(1000);
	assert.equal(p.asked.length + p.tiles.length, requests);
});
