// What the Link fields of a form and of Quick Entry offer (siraj-link-filters.js).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const DOCTYPES = 'siraj_research/siraj_research/doctype';

function load() {
	const forms = {};
	class QuickEntryForm {
		constructor(doc) { this.doc = doc; this.queries = {}; }
		set_query(field, query) { this.queries[field] = query; }
		render_dialog() { this.rendered = true; }
	}
	const ui = { form: { QuickEntryForm, on(doctype, events) { forms[doctype] = events; } } };
	vm.runInNewContext(fs.readFileSync('siraj_research/public/js/siraj-link-filters.js', 'utf8'), { frappe: { ui } });
	const plain = value => JSON.parse(JSON.stringify(value));
	return {
		/** What the field of an open form asks for. */
		form(doctype, field, doc) {
			const queries = {};
			forms[doctype].setup({ set_query(name, query) { queries[name] = query; } });
			return plain(queries[field](doc));
		},
		quickEntry(name, field, doc) {
			const dialog = new ui.form[`${name}QuickEntryForm`](doc);
			dialog.render_dialog();
			assert.ok(dialog.rendered);
			return plain(dialog.queries[field](doc));
		},
	};
}

test('a form offers only the records that fit', () => {
	const { form } = load();
	assert.deepEqual(form('Command Appointment', 'commander', {}), { filters: { category: 'Military' } });
	assert.deepEqual(form('Military Unit', 'commander', {}), { filters: { category: 'Military' } });
	assert.deepEqual(form('Mission', 'deployment', { unit: 'MIL-UNIT-0001' }), { filters: { unit: 'MIL-UNIT-0001' } });
	assert.deepEqual(form('Place', 'parent_place', { name: 'PLC-0001' }), { filters: { name: ['!=', 'PLC-0001'] } });
});

test('Quick Entry offers the same, and the governorates of the chosen country', () => {
	const { quickEntry } = load();
	assert.deepEqual(quickEntry('CommandAppointment', 'commander', {}), { filters: { category: 'Military' } });
	assert.deepEqual(quickEntry('Place', 'governorate', { country: 'Iraq' }), { filters: { country: 'Iraq' } });
	assert.deepEqual(quickEntry('Place', 'governorate', {}), { filters: {} });
});

test('no DocType uses link_filters, which Frappe cannot read back from PostgreSQL', () => {
	const using = fs.readdirSync(DOCTYPES).filter(name => {
		const file = path.join(DOCTYPES, name, `${name}.json`);
		return fs.existsSync(file) && JSON.parse(fs.readFileSync(file, 'utf8')).fields?.some(field => field.link_filters);
	});
	assert.deepEqual(using, []);
});
