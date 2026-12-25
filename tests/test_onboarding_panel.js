// The floating onboarding panel and the guided field tour, in jsdom.
//
// The Python contract (tests/test_onboarding.py) pins the records; this file
// pins the presentation: progress, next-step selection, optional/view-only
// labels, collapse/close/hide, skip-all, and the tour's Back/Next/close/save
// behaviour. The data is deliberately generic so the same component could be
// reused for another module.
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { JSDOM } = require('jsdom');

const scriptPath = path.join(
	__dirname,
	'..',
	'siraj_research',
	'public',
	'js',
	'siraj-onboarding-panel.js',
);
const source = fs.readFileSync(scriptPath, 'utf8');

const DATA = {
	name: 'Demo Setup',
	title: 'Demo Setup',
	is_complete: 0,
	steps: [
		{
			name: 'First',
			title: 'Create the first record',
			description: 'A first real record.',
			action: 'Create Entry',
			reference_document: 'Source',
			is_optional: 0,
			is_complete: 1,
			is_skipped: 0,
			can_action: 1,
		},
		{
			name: 'Second',
			title: 'Add the second record',
			description: 'The next step.',
			action: 'Create Entry',
			reference_document: 'Place',
			is_optional: 0,
			is_complete: 0,
			is_skipped: 0,
			can_action: 1,
		},
		{
			name: 'Optional',
			title: 'Review the settings',
			description: 'Optional and read-only.',
			action: 'Update Settings',
			reference_document: 'Demo Settings',
			is_optional: 1,
			is_complete: 0,
			is_skipped: 0,
			can_action: 0,
		},
	],
};

function settle() {
	return new Promise((resolve) => setImmediate(resolve));
}

function boot() {
	const dom = new JSDOM('<!doctype html><html><body></body></html>', {
		url: 'https://example.test/desk',
		runScripts: 'outside-only',
	});
	const w = dom.window;
	const calls = { xcall: [], route: [], alerts: [], confirms: [] };
	let route = ['workspace', 'siraj-research'];
	w.__ = (text, values) =>
		(values || []).reduce((line, value, index) => line.replace(`{${index}}`, value), text);
	w.frappe = {
		session: { user: 'tester@example.test' },
		get_route: () => route.slice(),
		set_route: (...args) => calls.route.push(args),
		route_hooks: {},
		show_alert: (alert) => calls.alerts.push(alert),
		msgprint: (message) => calls.alerts.push(message),
		confirm: (message, yes) => {
			calls.confirms.push(message);
			yes();
		},
		router: { on() {}, off() {} },
		xcall: async (method, args) => {
			calls.xcall.push([method, args]);
			if (method.endsWith('get_onboarding')) return JSON.parse(JSON.stringify(DATA));
			if (method.endsWith('skip_all')) {
				const done = JSON.parse(JSON.stringify(DATA));
				done.steps.forEach((step) => (step.is_skipped = 1));
				done.is_complete = 1;
				return done;
			}
			if (method.endsWith('update_onboarding_step')) return 1;
			throw new Error(`unexpected method ${method}`);
		},
	};
	w.eval(source);
	return {
		dom,
		w,
		calls,
		set_route: (next) => {
			route = next;
		},
	};
}

test('progress counts required steps and ignores optional ones', () => {
	const { w, dom } = boot();
	const stats = w.SirajOnboarding.utils.progress(DATA.steps);
	assert.equal(stats.total, 2);
	assert.equal(stats.done, 1);
	assert.equal(stats.percent, 50);
	assert.equal(stats.optional, 1);
	dom.window.close();
});

test('the panel renders progress, optional label, view-only note and the next step', async () => {
	const { w, dom, calls } = boot();
	const panel = new w.SirajOnboarding.Panel({
		onboarding: 'Demo Setup',
		workspace: 'siraj-research',
		heading: "Let's set up the demo",
		intro: 'A short checklist.',
		storage_key: 'test-panel',
	});
	panel.watch_route();
	panel.sync();
	await settle();
	await settle();

	const root = w.document.querySelector('.siraj-onboarding');
	assert.ok(root, 'the panel mounts on the workspace');
	assert.equal(root.querySelector('.siraj-onboarding-title').textContent, "Let's set up the demo");
	assert.equal(root.querySelectorAll('.siraj-onboarding-task').length, 3);
	assert.equal(root.querySelector('.siraj-onboarding-meter-fill').style.width, '50%');
	assert.match(root.querySelector('.siraj-onboarding-meter-meta').textContent, /1 of 2 required steps/);
	assert.match(root.querySelectorAll('.siraj-onboarding-task')[0].className, /is-done/);
	assert.match(root.querySelectorAll('.siraj-onboarding-task')[1].className, /is-next/);
	assert.ok(root.querySelectorAll('.siraj-onboarding-task')[1].querySelector('.siraj-onboarding-start'));
	assert.match(root.querySelectorAll('.siraj-onboarding-task')[2].textContent, /Optional/);
	assert.match(root.querySelectorAll('.siraj-onboarding-task')[2].textContent, /View only/);
	assert.equal(root.querySelectorAll('.siraj-onboarding-start').length, 1, 'only the next step starts');

	root.querySelector('.siraj-onboarding-start').click();
	assert.deepEqual(calls.route.at(-1), ['Form', 'Place', 'new']);
	assert.equal(typeof w.frappe.route_hooks.after_load, 'function');
	assert.equal(typeof w.frappe.route_hooks.after_save, 'function');
	dom.window.close();
});

test('collapse, close, the reopen pill and hide for a day', async () => {
	const { w, dom } = boot();
	const panel = new w.SirajOnboarding.Panel({
		onboarding: 'Demo Setup',
		workspace: 'siraj-research',
		heading: 'Demo',
		storage_key: 'test-panel-controls',
	});
	panel.watch_route();
	panel.sync();
	await settle();
	await settle();

	let root = w.document.querySelector('.siraj-onboarding');
	root.querySelector('.siraj-onboarding-controls button').click();
	root = w.document.querySelector('.siraj-onboarding');
	assert.match(root.className, /is-collapsed/);
	assert.equal(w.localStorage.getItem('test-panel-controls:collapsed:tester@example.test'), '1');

	root.querySelectorAll('.siraj-onboarding-controls button')[1].click();
	assert.equal(w.document.querySelector('.siraj-onboarding'), null);
	const pill = w.document.querySelector('.siraj-onboarding-pill');
	assert.ok(pill, 'closing leaves a way back');
	pill.click();
	await settle();
	await settle();
	assert.ok(w.document.querySelector('.siraj-onboarding'));
	assert.equal(w.document.querySelector('.siraj-onboarding-pill'), null);

	w.document.querySelector('.siraj-onboarding-footer button:last-child').click();
	assert.equal(w.document.querySelector('.siraj-onboarding'), null);
	assert.equal(w.document.querySelector('.siraj-onboarding-pill'), null);
	const until = Number(
		w.localStorage.getItem('test-panel-controls:hidden_until:tester@example.test'),
	);
	assert.ok(until > Date.now());
	dom.window.close();
});

test('skip all confirms, uses the step endpoint and hides when complete', async () => {
	const { w, dom, calls } = boot();
	const panel = new w.SirajOnboarding.Panel({
		onboarding: 'Demo Setup',
		workspace: 'siraj-research',
		heading: 'Demo',
		storage_key: 'test-panel-skip',
	});
	panel.watch_route();
	panel.sync();
	await settle();
	await settle();

	w.document.querySelector('.siraj-onboarding-footer button').click();
	await settle();
	await settle();
	assert.equal(calls.confirms.length, 1);
	assert.match(calls.confirms[0], /shared by everyone/);
	assert.ok(
		calls.xcall.some(([method]) => method === 'siraj_research.api.onboarding.skip_all'),
		'skip all goes through the server',
	);
	assert.equal(w.document.querySelector('.siraj-onboarding'), null);
	dom.window.close();
});

test('the tour highlights a field, walks Back/Next and saves on the last step', async () => {
	const dom = new JSDOM(
		'<!doctype html><html><body>' +
			'<div class="frappe-control" data-fieldname="title"></div>' +
			'<div class="frappe-control" data-fieldname="place"></div>' +
			'</body></html>',
		{ url: 'https://example.test/desk', runScripts: 'outside-only' },
	);
	const w = dom.window;
	w.__ = (text, values) =>
		(values || []).reduce((line, value, index) => line.replace(`{${index}}`, value), text);
	w.frappe = {
		session: { user: 'tester@example.test' },
		router: { on() {}, off() {} },
		show_alert() {},
		msgprint() {},
	};
	w.eval(source);

	const wrappers = {};
	for (const name of ['title', 'place']) {
		wrappers[name] = w.document.querySelector(`[data-fieldname="${name}"]`);
		wrappers[name].getBoundingClientRect = () => ({
			left: 100,
			top: 100,
			right: 300,
			bottom: 130,
			width: 200,
			height: 30,
		});
	}
	const log = { saves: 0, closed: null };
	const frm = {
		doctype: 'Source',
		layout: { sections: [{ collapse() {} }] },
		get_field: (name) => ({
			wrapper: wrappers[name],
			tab: { is_active: () => true, set_active() {} },
		}),
		is_dirty: () => true,
		save: () => {
			log.saves += 1;
			return Promise.resolve();
		},
	};
	const tour = {
		name: 'Demo tour',
		save_on_complete: 1,
		steps: [
			{ title: 'Title', description: 'Name it.', fieldname: 'title' },
			{ title: 'Place', description: 'Attach it.', fieldname: 'place' },
		],
	};
	const instance = new w.SirajOnboarding.Tour(frm, tour, {
		onClose: (reason) => (log.closed = reason),
	});
	instance.start();
	await new Promise((resolve) => setTimeout(resolve, 450));

	assert.ok(w.document.querySelector('.siraj-tour'), 'the tour mounts');
	assert.ok(w.document.querySelector('.siraj-tour-highlight'));
	assert.equal(w.document.querySelector('.siraj-tour-title').textContent, 'Title');
	assert.equal(w.document.querySelectorAll('.siraj-tour-dot').length, 2);
	assert.equal(w.document.querySelector('.siraj-tour-button.is-subtle').disabled, true);

	w.document.querySelector('.siraj-tour-button.is-primary').click();
	await new Promise((resolve) => setTimeout(resolve, 450));
	assert.equal(w.document.querySelector('.siraj-tour-title').textContent, 'Place');
	assert.equal(w.document.querySelector('.siraj-tour-button.is-primary').textContent, 'Save & finish');

	w.document.querySelector('.siraj-tour-button.is-primary').click();
	await settle();
	assert.equal(log.saves, 1, 'the final step saves the record');
	assert.equal(log.closed, 'save');
	assert.equal(w.document.querySelector('.siraj-tour'), null);
	dom.window.close();
});

test('closing the tour is a dismissal and removes the overlay', async () => {
	const dom = new JSDOM(
		'<!doctype html><html><body><div class="frappe-control" data-fieldname="title"></div></body></html>',
		{ url: 'https://example.test/desk', runScripts: 'outside-only' },
	);
	const w = dom.window;
	w.__ = (text) => text;
	w.frappe = { session: { user: 'tester' }, router: { on() {}, off() {} }, show_alert() {}, msgprint() {} };
	w.eval(source);
	const wrapper = w.document.querySelector('[data-fieldname="title"]');
	wrapper.getBoundingClientRect = () => ({ left: 0, top: 0, right: 100, bottom: 20, width: 100, height: 20 });
	let closed = null;
	const frm = {
		layout: { sections: [] },
		get_field: () => ({ wrapper, tab: { is_active: () => true, set_active() {} } }),
		is_dirty: () => false,
	};
	const instance = new w.SirajOnboarding.Tour(
		frm,
		{ name: 'One', save_on_complete: 0, steps: [{ title: 'Only', description: '', fieldname: 'title' }] },
		{ onClose: (reason) => (closed = reason) },
	);
	instance.start();
	await new Promise((resolve) => setTimeout(resolve, 450));
	w.document.querySelector('.siraj-tour-close').click();
	assert.equal(closed, 'dismiss');
	assert.equal(w.document.querySelector('.siraj-tour'), null);
	dom.window.close();
});
