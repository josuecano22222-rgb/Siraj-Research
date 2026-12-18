/* Node test for C-06: data_group_scope.js binds per scoped DocType without touching cur_frm at load time.
 * Updated for A-30: the Data Group is never selectable (single fixed default)
 * and brand-new records pre-fill it from frappe.boot. */
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const scriptPath = path.join(__dirname, '..', 'siraj_research', 'public', 'js', 'data_group_scope.js');
const scriptSource = fs.readFileSync(scriptPath, 'utf8');

const hooksPath = path.join(__dirname, '..', 'siraj_research', 'hooks.py');
const hooksSource = fs.readFileSync(hooksPath, 'utf8');
const match = hooksSource.match(/SCOPED_DOCTYPES\s*=\s*\[([\s\S]*?)\]/);
assert.ok(match, 'SCOPED_DOCTYPES list must exist in siraj_research/hooks.py');
const expectedDoctypes = Array.from(match[1].matchAll(/"([^"]+)"/g), m => m[1]);
assert.ok(expectedDoctypes.length > 0, 'SCOPED_DOCTYPES must be non-empty');

const registered = new Map();
let curFrmAccessed = false;
const context = {
	frappe: {
		user_roles: [],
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

Object.defineProperty(context, 'cur_frm', {
	get() {
		curFrmAccessed = true;
		return undefined;
	},
});

vm.createContext(context);
vm.runInContext(scriptSource, context);
// Second load (e.g. opening another scoped DocType form in the same Desk tab) must be a no-op (H2).
vm.runInContext(scriptSource, context);

assert.equal(curFrmAccessed, false, 'data_group_scope.js must not access cur_frm at load time');
assert.deepEqual(
	Array.from(registered.keys()).sort(),
	[...expectedDoctypes].sort(),
	'data_group_scope.js must bind every SCOPED_DOCTYPE from hooks.py',
);

for (const dt of expectedDoctypes) {
	const handlerList = registered.get(dt);
	assert.equal(handlerList.length, 1, `${dt} must register exactly one handler across repeated loads`);
	assert.equal(typeof handlerList[0].refresh, 'function', `${dt} must register refresh handler`);
}

// Verify read_only toggling semantics across member vs official and new vs saved docs.
function runRefresh(doctype, roles, isNew) {
	context.frappe.user_roles = roles;
	const calls = [];
	registered.get(doctype)[0].refresh({
		doctype,
		is_new: () => isNew,
		set_df_property(fieldname, prop, value) {
			calls.push({ fieldname, prop, value });
		},
	});
	assert.equal(calls.length, 1);
	assert.equal(calls[0].fieldname, 'data_group');
	assert.equal(calls[0].prop, 'read_only');
	return calls[0].value;
}

assert.equal(runRefresh('Person', ['SIRAJ Researcher'], true), true);
assert.equal(runRefresh('Person', ['SIRAJ Researcher'], false), true);
// A-30: the single fixed default applies to every role — Officials no
// longer get a picker on brand-new records either.
assert.equal(runRefresh('Person', ['SIRAJ Official'], true), true);
assert.equal(runRefresh('Person', ['SIRAJ Official'], false), true);
assert.equal(runRefresh('Shared Record', ['SIRAJ Official'], true), true);

// A-30: a brand-new record with no group picks up the boot default so the
// required field is never blank.
context.frappe.boot = { siraj_default_data_group: 'GRP-DEFAULT' };
const prefillCalls = [];
const newDoc = { data_group: '' };
registered.get('Person')[0].refresh({
	doctype: 'Person',
	is_new: () => true,
	doc: newDoc,
	set_df_property(...args) { prefillCalls.push(args); },
	refresh_field(fieldname) { prefillCalls.push(['refresh_field', fieldname]); },
});
assert.equal(newDoc.data_group, 'GRP-DEFAULT', 'new records must pre-fill the fixed default');
assert.ok(
	prefillCalls.some((c) => c[0] === 'refresh_field' && c[1] === 'data_group'),
	'the data_group field must refresh after the pre-fill',
);
// Saved records keep their group (no overwriting).
const savedDoc = { data_group: 'GRP-EXISTING' };
registered.get('Person')[0].refresh({
	doctype: 'Person',
	is_new: () => false,
	doc: savedDoc,
	set_df_property() {},
	refresh_field() { throw new Error('saved records must not be touched'); },
});
assert.equal(savedDoc.data_group, 'GRP-EXISTING');

console.log('data_group_scope.js: bound per scoped DocType without cur_frm at load time.');
