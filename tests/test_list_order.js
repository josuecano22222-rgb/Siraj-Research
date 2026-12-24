// The order in which the Desk reads the pages of a list (siraj-list-order.js).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const vm = require('vm');

function order(doctype, module, order_by) {
	class BaseList {
		constructor() { this.doctype = doctype; this.meta = { module }; }
		get_args() { return { doctype, order_by }; }
	}
	vm.runInNewContext(fs.readFileSync('siraj_research/public/js/siraj-list-order.js', 'utf8'), { frappe: { views: { BaseList } } });
	return new BaseList().get_args().order_by;
}

test('equal values are followed by the name, so no page repeats or skips a record', () => {
	assert.equal(order('Person', 'Siraj Research', '`tabPerson`.`workflow_state` desc'),
		'`tabPerson`.`workflow_state` desc, `tabPerson`.`name` asc');
});

test('other lists stay as they are', () => {
	assert.equal(order('Person', 'Siraj Research', '`tabPerson`.`name` desc'), '`tabPerson`.`name` desc');
	assert.equal(order('ToDo', 'Desk', '`tabToDo`.`status` asc'), '`tabToDo`.`status` asc');
	assert.equal(order('Mission', 'Siraj Research', undefined), undefined, 'a Kanban board has no order');
});
