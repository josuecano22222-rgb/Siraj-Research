// Hierarchy of a point (siraj-hierarchy.js): the bench first, the package in the browser
// if it does not answer, and the geocoder only when the user asks for it.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const LEVELS = [
	{ field: 'country', label: 'Country', doctype: 'Country', name: 'Iraq', label_en: 'Iraq', status: 'linked', level: 0 },
	{ field: 'governorate', label: 'Governorate', doctype: 'Governorate', status: 'gap', level: 1 },
];
const local = { source: 'local', levels: LEVELS, warnings: [], online: { state: 'possible', provider: 'Nominatim' } };
const online = {
	source: 'online', warnings: [], online: null,
	levels: [LEVELS[0], { ...LEVELS[1], name: 'IQ-BG', label_en: 'Baghdad', status: 'linked' }],
};

/** ``answer(args)`` gives the message of the bench, or null if it cannot be reached. */
function page(answer, packaged = null) {
	const dom = new JSDOM('<!doctype html><div id="panel"></div>', { runScripts: 'outside-only' });
	const w = dom.window, asked = [];
	w.$ = w.jQuery = require('jquery')(w);
	w.console = { warn() {} };
	w.__ = (text, values) => (values || []).reduce((line, value, i) => line.replace(`{${i}}`, value), text);
	w.frappe = { csrf_token: 'token', boot: { lang: 'en' } };
	w.AbortSignal.timeout = () => undefined;
	w.SirajGeo = { resolve: async () => packaged };
	w.fetch = async (url, request) => {
		const args = Object.fromEntries(new URLSearchParams(String(request.body)));
		asked.push(args);
		assert.equal(request.headers['X-Frappe-CSRF-Token'], 'token');
		const message = await answer(args);
		if (message === null) throw new TypeError('Failed to fetch');
		return { ok: true, json: async () => ({ message }) };
	};
	for (const file of ['siraj-server.js', 'siraj-hierarchy.js']) {
		w.eval(fs.readFileSync(`siraj_research/public/js/${file}`, 'utf8'));
	}
	const latitude = { $wrapper: w.$('<div>') }, longitude = { $wrapper: w.$('<div>').appendTo('#panel') };
	const frm = { fields_dict: { latitude, longitude } };
	const cfg = { lat_field: 'latitude', lon_field: 'longitude' };
	const text = selector => [...w.document.querySelectorAll(selector)].map(node => node.textContent);
	return { w, asked, text, show: (lat, lon, opts) => w.SirajHierarchy.refreshForm(frm, cfg, lat, lon, opts) };
}
const settle = () => new Promise(done => setImmediate(done));

test('a point is answered from local data; the geocoder waits for the user', async () => {
	const applied = [];
	const p = page(args => (args.use_online === '1' ? online : local));
	await p.show(33.3, 44.4, { countryCode: 'Iraq', apply: result => applied.push(result.source) });
	assert.deepEqual(p.asked.map(args => args.use_online), ['0']);
	assert.deepEqual(p.text('.siraj-level-value'), ['Iraq', '—']);

	const button = p.w.document.querySelector('.siraj-hierarchy-online button');
	assert.equal(button.textContent, 'Ask Nominatim for more');
	button.click();
	assert.equal(button.disabled, true);
	assert.deepEqual(p.text('.siraj-level-value'), ['Iraq', '—'], 'the local answer stays while the geocoder works');
	await settle(); await settle();
	assert.equal(p.asked[1].country_code, 'Iraq');
	assert.deepEqual(p.text('.siraj-level-value'), ['Iraq', 'Baghdad']);
	assert.deepEqual(applied, ['local', 'online'], 'the form gets the later answer too');
	assert.equal(p.w.document.querySelector('.siraj-hierarchy-online'), null);
});

test('a geocoder that cannot be reached is named with the reason, not offered', async () => {
	const p = page(() => ({ ...local, online: { state: 'unavailable', provider: 'Nominatim', text: 'No internet.' } }));
	await p.show(33.3, 44.4);
	assert.deepEqual(p.text('.siraj-hierarchy-online'), ['Nominatim: No internet.']);
	assert.equal(p.w.document.querySelector('.siraj-hierarchy-online button'), null);
});

test('without the bench the package answers, and the bench is asked again afterwards', async () => {
	let reachable = false;
	const p = page(() => (reachable ? local : null), {
		on_land: true, warnings: [], admin_chain: { country: { name_en: 'Iraq', linked_name: 'Iraq' } },
	});
	const outage = await p.show(33.3, 44.4);
	assert.equal(outage.source, 'offline');
	assert.equal(outage.by_field.country.status, 'linked');
	assert.equal(p.text('.siraj-hierarchy-head .label')[0], 'offline');
	reachable = true;
	assert.equal((await p.show(33.3, 44.4)).source, 'local', 'an outage must not outlive itself in the cache');
	await p.show(33.3, 44.4);
	assert.equal(p.asked.length, 2, 'the answer of the bench is remembered');
});

test('with neither the panel says so', async () => {
	const p = page(() => null);
	const result = await p.show(33.3, 44.4);
	assert.equal(result.source, 'none');
	assert.match(p.text('.siraj-hierarchy-warnings')[0], /Neither the server nor the offline index/);
});

test('a slow answer does not replace that of a later point', async () => {
	const waiting = [];
	const p = page(args => new Promise(done => waiting.push([args.latitude, done])));
	const applied = [];
	const first = p.show(10, 10, { apply: () => applied.push('first') });
	const second = p.show(20, 20, { apply: () => applied.push('second') });
	await settle();
	waiting.find(([latitude]) => latitude === '20')[1](online);
	await second;
	waiting.find(([latitude]) => latitude === '10')[1](local);
	assert.equal(await first, null);
	assert.deepEqual(p.text('.siraj-level-value'), ['Iraq', 'Baghdad']);
	assert.deepEqual(applied, ['second']);
});

test('while the bench is slow the browser answers, and the fields wait for the bench', async t => {
	t.mock.timers.enable({ apis: ['setTimeout'] });
	let answer;
	const p = page(() => new Promise(done => { answer = done; }), {
		on_land: true, warnings: [], admin_chain: { country: { name_en: 'Iraq', linked_name: 'Iraq' } },
	});
	p.w.setTimeout = setTimeout;
	p.w.clearTimeout = clearTimeout;
	const applied = [];
	const shown = p.show(33.3, 44.4, { apply: result => applied.push(result.source) });
	t.mock.timers.tick(1600);
	await settle(); await settle();
	assert.equal(p.text('.siraj-level-value')[0], 'Iraq');
	assert.match(p.text('.siraj-hierarchy-warnings')[0], /has not answered yet/);
	assert.deepEqual(applied, []);
	answer(online);
	await shown;
	assert.deepEqual(p.text('.siraj-level-value'), ['Iraq', 'Baghdad']);
	assert.deepEqual(applied, ['online']);
});
