// Natural Earth Vector Pack: names are text, and the form follows its job to the end.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const vm = require('vm');

const EVIL = '<img src=x onerror="alert(1)">';
const escapeHTML = value => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');

function form(doc, states = []) {
	const log = { buttons: {}, calls: [], messages: [], alerts: [], timers: [], intro: [], reloads: 0, confirmed: [] };
	let handlers, route = ['Form', 'Natural Earth Vector Pack', 'PACK-1'];
	const window = {
		SirajServer: { ask: async () => {
			log.calls.push('get_provision_status');
			const state = states.length > 1 ? states.shift() : states[0];
			if (state instanceof Error) throw state;
			return state;
		} },
	};
	const frm = {
		doc: { name: 'PACK-1', source: EVIL, status: 'Empty', ...doc }, perm: [{ write: 1 }],
		is_new: () => false, is_dirty: () => true, save: async () => { log.calls.push('save'); },
		add_custom_button: (label, run) => { log.buttons[label] = run; },
		reload_doc: async () => { log.reloads += 1; }, set_intro: text => log.intro.push(text), set_value() {},
	};
	vm.runInNewContext(fs.readFileSync('siraj_research/public/js/natural_earth_vector_pack.js', 'utf8'), {
		window, __: (text, values) => (values || []).reduce((line, value, i) => line.replace(`{${i}}`, value), text),
		setTimeout: run => log.timers.push(run), clearTimeout() {},
		frappe: {
			utils: { escape_html: escapeHTML }, ui: { form: { on: (_doctype, given) => { handlers = given; } } },
			get_route: () => route, msgprint: text => log.messages.push(text), show_alert: alert => log.alerts.push(alert),
			confirm: (text, yes) => { log.confirmed.push(text); yes(); },
			xcall: async method => {
				log.calls.push(method.split('.').pop());
				return { status: 'Failed', file_count: EVIL, available_scales: [EVIL], zip_ready: 1 };
			},
		},
	});
	const settle = () => new Promise(done => setImmediate(done));
	handlers.refresh(frm);
	return { frm, log, settle, leave: () => { route = ['List', 'Person']; } };
}

test('values from the server are shown as text', async () => {
	const { log, settle } = form({ scale_50m: 1 });
	log.buttons['Refresh status']();
	await settle();
	assert.doesNotMatch(log.messages[0], /<img/);
	log.buttons['Provision pack']();
	await settle();
	assert.doesNotMatch(log.confirmed[0], /<img/);
	assert.deepEqual(log.calls, ['refresh_status', 'save', 'run_provision'], 'changed scales are saved before the run');
});

test('an opened form follows a running job and tells the result', async () => {
	const { log, settle } = form({ status: 'Provisioning' }, [
		{ status: 'Provisioning', active: true, message: '3 of 45 layers are ready.' },
		new Error('502'),
		{ status: 'Ready', active: false, message: '' },
	]);
	await settle();
	assert.deepEqual(log.intro, ['3 of 45 layers are ready.']);
	log.timers.pop()();
	await settle();
	assert.equal(log.timers.length, 1, 'an unreachable bench is asked again');
	log.timers.pop()();
	await settle();
	assert.equal(log.alerts[0].indicator, 'green');
	assert.equal(log.reloads, 1);
	assert.equal(log.timers.length, 0);
});

test('a job whose worker was stopped ends as failed', async () => {
	const { log, settle } = form({ status: 'Provisioning' }, [{ status: 'Provisioning', active: false, message: '' }]);
	await settle(); await settle();
	assert.deepEqual(log.calls, ['get_provision_status', 'refresh_status']);
	assert.equal(log.alerts[0].indicator, 'red');
});

test('another page ends the polling', async () => {
	const { log, settle, leave } = form({ status: 'Provisioning' }, [{ status: 'Provisioning', active: true }]);
	leave();
	await settle();
	assert.equal(log.timers.length, 0);
});
