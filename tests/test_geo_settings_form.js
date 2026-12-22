// Geo Settings → Offline use: the list of resources, and following the preparation.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const IDLE = { active: false, status: '', stopping: false, step: '', problems: [] };
const DATA = {
	works_offline: false,
	preparation: IDLE,
	downloads: { allowed: true, layers: [], largest_zoom: null },
	servers: [{ host: 'tile.example.org', state: 'paused', text: 'The service does not answer.', answered_at: null }],
	resources: [
		{ group: 'Map tiles', name: 'Local map', state: 'local', text: '', size: null },
		{ group: 'Map tiles', name: '<img src=x onerror=alert(1)>', state: 'remote', text: 'No internet.', size: null },
		{ group: 'World map', name: 'Natural Earth 1:50', state: 'download', text: '', size: 5 * 1048576 },
	],
};

function form({ write = 1, answers = [DATA] } = {}) {
	const dom = new JSDOM('<!doctype html><div id="box"></div>', { runScripts: 'outside-only' });
	const w = dom.window, log = { calls: [], alerts: [], timers: [], shown: {}, prompts: [] };
	w.$ = w.jQuery = require('jquery')(w);
	w.__ = (text, values) => (values || []).reduce((line, value, i) => line.replace(`{${i}}`, value), text);
	w.setTimeout = run => log.timers.push(run);
	w.clearTimeout = () => {};
	let handlers, route = ['Form', 'Geo Settings'];
	const next = () => (answers.length > 1 ? answers.shift() : answers[0]);
	const answer = async (method, args) => {
		log.calls.push([method, args]);
		const data = next();
		if (data instanceof Error) throw data;
		return data;
	};
	w.frappe = {
		ui: { form: { on: (_doctype, given) => { handlers = given; } } },
		xcall: answer,
		datetime: { prettyDate: value => value },
		show_alert: alert => log.alerts.push(alert),
		get_route: () => route,
		confirm: (message, yes) => { log.prompts.push(message); yes(); },
		prompt: (fields, run) => { log.prompts.push(fields); run({ max_zoom: 7 }); },
	};
	w.SirajServer = { ask: answer };
	w.eval(fs.readFileSync('siraj_research/public/js/geo_settings.js', 'utf8'));
	const frm = {
		doctype: 'Geo Settings', doc: {}, perm: [{ write }], saves: 0,
		fields_dict: { offline_resources: { wrapper: w.document.querySelector('#box') } },
		toggle_display: (name, on) => { log.shown[name] = on; },
		refresh_field() {}, is_dirty: () => true, save: async () => { frm.saves += 1; },
	};
	const settle = () => new Promise(done => setImmediate(done));
	return { w, frm, log, run: async event => { handlers[event](frm); await settle(); await settle(); await settle(); },
		tick: async () => { log.timers.pop()(); await settle(); await settle(); },
		leave: () => { route = ['List', 'Person']; }, box: w.document.querySelector('#box') };
}
const during = (changes, preparation) => ({ ...DATA, ...changes, preparation: { ...IDLE, ...preparation } });

test('every resource shows where it is, as text', async () => {
	const p = form();
	await p.run('refresh');
	assert.deepEqual([...p.box.querySelectorAll('.indicator-pill')].map(pill => pill.textContent),
		['Does not answer', 'On this server', 'Other server', 'To be downloaded']);
	assert.equal(p.box.querySelector('img'), null, 'names from the database are not HTML');
	assert.match(p.box.textContent, /5 MB/);
	assert.deepEqual(p.log.shown, { run_online_setup: true, stop_bootstrap: false });
	assert.equal(p.log.timers.length, 0, 'an idle form asks nothing more');
});

test('a user without write permission causes no request', async () => {
	const p = form({ write: 0 });
	await p.run('refresh');
	assert.deepEqual(p.log.calls, []);
});

test('a running preparation is followed, through a restart of the bench, to its end', async () => {
	const running = during({}, { active: true, status: 'running', step: 'Layer USGS zoom 3: 64 tiles' });
	const p = form({ answers: [running, new Error('502'), during({}, { status: 'complete_with_failures', problems: ['wheels: no network'] })] });
	await p.run('refresh');
	assert.match(p.box.textContent, /zoom 3: 64 tiles/);
	assert.equal(p.log.shown.stop_bootstrap, true);
	await p.tick();
	assert.equal(p.log.timers.length, 1, 'an unreachable bench is asked again');
	await p.tick();
	assert.match(p.box.textContent, /wheels: no network/);
	assert.deepEqual(p.log.alerts.map(alert => alert.indicator), ['orange']);
	assert.equal(p.log.timers.length, 0);
});

test('a job whose worker died is not shown as running', async () => {
	const p = form({ answers: [during({}, { active: true, status: 'running' }), during({}, { status: 'interrupted' })] });
	await p.run('refresh');
	await p.tick();
	assert.match(p.log.alerts[0].message, /interrupted/);
	assert.equal(p.log.shown.run_online_setup, true);
});

test('another page ends the polling', async () => {
	const p = form({ answers: [during({}, { active: true, status: 'running' })] });
	await p.run('refresh');
	p.leave();
	await p.tick();
	assert.equal(p.log.calls.length, 1);
});

test('the preparation asks for a zoom only where a provider permits downloads', async () => {
	let p = form({ answers: [{ ...DATA, downloads: { allowed: true, layers: ['USGS Topo'], largest_zoom: 8 } }] });
	await p.run('refresh');
	await p.run('run_online_setup');
	const zoom = p.log.prompts[0].find(field => field.fieldname === 'max_zoom');
	assert.equal(zoom.default, 8);
	assert.equal(p.frm.saves, 1, 'changed settings apply to the run');
	assert.equal(p.log.calls[1][0], 'siraj_research.offline_bootstrap.run_online_setup');
	assert.equal(p.log.calls[1][1].max_zoom, 7);

	p = form();
	await p.run('refresh');
	await p.run('run_online_setup');
	assert.equal(p.log.prompts[0].some(field => field.fieldname === 'max_zoom'), false);

	p = form({ answers: [{ ...DATA, downloads: { allowed: false, layers: [], largest_zoom: null } }] });
	await p.run('refresh');
	await p.run('run_online_setup');
	assert.match(p.log.prompts[0], /Nothing is downloaded/);
});

test('the connection is checked only when somebody asks for it', async () => {
	const p = form();
	await p.run('refresh');
	p.box.querySelector('button').click();
	assert.equal(p.box.querySelector('button').disabled, true);
	assert.deepEqual(p.log.calls.map(call => call[0]), ['siraj_research.offline_resources.overview', 'siraj_research.offline_resources.check_connection']);
	const offline = form({ answers: [{ ...DATA, works_offline: true }] });
	await offline.run('refresh');
	assert.equal(offline.box.querySelector('button').disabled, true);
});
