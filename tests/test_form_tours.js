/* The guided-tour menu is the always-available way back to a form tour.
 *
 * Module Onboarding progress is site-wide in v16, so the checklist retires for
 * everyone once the required steps exist. Form tours keep no completion state
 * (only UI tours use User.onboarding_status), and this menu item is what keeps
 * a tour reachable. The rules:
 *
 *   - bind once per page, even if the script loads twice;
 *   - never start a tour on refresh (only when the menu item is clicked);
 *   - one menu item per form instance, despite refresh running on every save.
 */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const scriptPath = path.join(
	__dirname,
	'..',
	'siraj_research',
	'public',
	'js',
	'form_tours.js',
);
const scriptSource = fs.readFileSync(scriptPath, 'utf8');

const EXPECTED = {
	Source: 'Source essentials',
	Place: 'Place essentials',
	Person: 'Person essentials',
	Institution: 'Institution essentials',
	'Siraj Event': 'Event essentials',
};

function load() {
	const registered = new Map();
	const context = {
		__: (text) => text,
		frappe: {
			ui: {
				form: {
					on(doctype, handlers) {
						const list = registered.get(doctype) || [];
						list.push(handlers);
						registered.set(doctype, list);
					},
				},
			},
		},
	};
	vm.createContext(context);
	vm.runInContext(scriptSource, context);
	vm.runInContext(scriptSource, context);
	return registered;
}

function form() {
	const menuItems = [];
	const calls = { init: null, started: false };
	const frm = {
		page: {
			add_menu_item(label, click, standard) {
				menuItems.push({ label, click, standard });
			},
		},
		tour: {
			init(options) {
				calls.init = options;
				return Promise.resolve();
			},
			start() {
				calls.started = true;
			},
		},
	};
	return { frm, menuItems, calls };
}

test('binds exactly the five tour forms, once across repeated loads', () => {
	const registered = load();
	assert.deepEqual(Array.from(registered.keys()).sort(), Object.keys(EXPECTED).sort());
	for (const [doctype, handlers] of registered) {
		assert.equal(handlers.length, 1, `${doctype} must register exactly one handler`);
		assert.equal(typeof handlers[0].refresh, 'function');
	}
});

test('refresh adds one menu item and never starts a tour', () => {
	const registered = load();
	for (const doctype of Object.keys(EXPECTED)) {
		const { frm, menuItems, calls } = form();
		const handler = registered.get(doctype)[0];
		handler.refresh(frm);
		handler.refresh(frm);
		assert.equal(menuItems.length, 1, `${doctype}: the item must not duplicate on refresh`);
		assert.equal(menuItems[0].label, 'Take a guided tour');
		assert.equal(menuItems[0].standard, true);
		assert.equal(calls.started, false, `${doctype}: no tour on form load`);
		assert.equal(calls.init, null, `${doctype}: no tour initialised on form load`);
	}
});

test('the menu item starts the tour its DocType ships', async () => {
	const registered = load();
	for (const doctype of Object.keys(EXPECTED)) {
		const { frm, menuItems, calls } = form();
		registered.get(doctype)[0].refresh(frm);
		menuItems[0].click();
		await Promise.resolve();
		await Promise.resolve();
		// The options object was built in the vm realm, so compare its fields
		// rather than its prototype-sensitive shape.
		assert.equal(calls.init.tour_name, EXPECTED[doctype]);
		assert.deepEqual(Object.keys(calls.init), ['tour_name']);
		assert.equal(calls.started, true, `${doctype}: the menu item starts the tour`);
	}
});

test('a form without frm.tour or a page is left alone', () => {
	const registered = load();
	assert.doesNotThrow(() => registered.get('Source')[0].refresh({}));
	assert.doesNotThrow(() => registered.get('Source')[0].refresh({ page: {} }));
});
