// The box below the Location fields (siraj-cascade.js): the units that can follow a choice.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const read = name => fs.readFileSync(`siraj_research/public/js/${name}`, 'utf8');
const option = (value, label) => ({ value, label_en: label, label_ar: label, label });

/** ``answer(args)`` is the message of the bench; null if it cannot be reached. */
function form(answer, pkg = null) {
	const dom = new JSDOM('<!doctype html><div class="form-section"><div class="section-body"></div></div>', { runScripts: 'outside-only' });
	const w = dom.window, asked = [];
	w.$ = w.jQuery = require('jquery')(w);
	w.__ = (text, values) => (values || []).reduce((line, value, i) => line.replace(`{${i}}`, value), text);
	w.frappe = { boot: { lang: 'en' }, ui: { form: { on() {} } } };
	w.sirajCountryAdmin = {
		isCountryConfigured: country => ['Netherlands', 'NL'].includes(country),
		getCountryLevels: () => ['country', 'governorate', 'municipality'],
	};
	w.SirajServer = { ask: async (_method, args) => { asked.push(args); const m = answer(args); if (!m) throw new Error('gone'); return m; } };
	w.SirajGeo = { ready: async () => pkg };
	w.eval(read('siraj-cascade-core.js'));
	w.eval(read('siraj-cascade.js'));
	const body = w.$('.section-body');
	const fields = ['country', 'governorate', 'district', 'municipality', 'longitude'];
	const frm = {
		doc: {}, set: [], set_query() {},
		fields_dict: Object.fromEntries(fields.map(name => [name, {
			df: { fieldtype: 'Link', label: name }, $wrapper: w.$('<div>').appendTo(body), get_status: () => 'Write' }])),
		set_value(values) { this.set.push(values); Object.assign(this.doc, values); },
	};
	const text = selector => [...w.document.querySelectorAll(selector)].map(node => node.textContent);
	return { w, frm, asked, text, choose: async (field, value) => {
		frm.doc[field] = value;
		await w.SirajCascade.onFieldChange(frm, field);
	} };
}
const chain = values => Object.fromEntries(Object.entries(values).map(([field, value]) => [field, option(value, value)]));

test('choosing a country offers its governorates, and a click fills in one', async () => {
	const p = form(() => ({
		field: 'country', chain: chain({ country: 'Iraq' }), next_field: 'governorate', total: 19,
		options: Array.from({ length: 19 }, (_, i) => option(`IQ-${i}`, `Governorate ${i}`)),
	}));
	await p.choose('country', 'Iraq');
	assert.deepEqual(p.text('.siraj-cascade-next'), ['19 available: governorate']);
	assert.equal(p.text('.siraj-cascade-option').length, 16);
	assert.deepEqual(p.text('.siraj-cascade-more'), [' +3 …']);
	p.w.document.querySelector('.siraj-cascade-option').click();
	assert.equal(p.frm.doc.governorate, 'IQ-0');
	assert.equal(p.frm.doc.country, 'Iraq');
});

test('the lowest level offers nothing more', async () => {
	const p = form(() => ({ field: 'municipality', chain: chain({ country: 'NL', municipality: 'Dronten' }), next_field: null, options: [], total: 0 }));
	await p.choose('municipality', 'Dronten');
	assert.deepEqual(p.text('.siraj-cascade-next'), []);
	assert.deepEqual(p.text('.siraj-cascade-chain'), ['NL › Dronten']);
});

test('without the bench the package answers in the same way', async () => {
	const unit = (level, pcode, parent, name) => [level, pcode, parent, name, '', [[[[0, 0]]]], name, 'Netherlands'];
	const p = form(() => null, { dataset: 'X', version: 1, polygons: [
		unit(1, 'NL-FL', 'Netherlands', 'Flevoland'), unit(3, 'GM0303', 'NL-FL', 'Dronten')] });
	await p.choose('country', 'Netherlands');
	assert.deepEqual(p.text('.siraj-cascade-next'), ['1 available: governorate']);
	assert.deepEqual(p.text('.siraj-cascade-option'), ['Flevoland']);
	await p.choose('governorate', 'Flevoland');
	assert.deepEqual(p.text('.siraj-cascade-next'), ['1 available: municipality'], 'the Netherlands have no districts');
	assert.deepEqual(p.text('.siraj-cascade-source'), ['offline data']);
});
