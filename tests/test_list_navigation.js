// Every standalone DocType with a review state shows it in its list.
//   node tests/test_list_navigation.js
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const app = path.resolve(__dirname, '../siraj_research');
const doctypes = path.join(app, 'siraj_research/doctype');
const reviewed = fs.readdirSync(doctypes)
  .map(slug => path.join(doctypes, slug, `${slug}.json`))
  .filter(file => fs.existsSync(file))
  .map(file => JSON.parse(fs.readFileSync(file, 'utf8')))
  .filter(meta => !meta.istable && !meta.issingle && meta.fields.some(f => f.fieldname === 'workflow_state'))
  .map(meta => meta.name);
assert(reviewed.length > 0, 'no eligible DocTypes found');

const context = { frappe: { listview_settings: { Person: { formatters: 'kept' } }, provide() {} }, __: s => s, Object };
vm.runInNewContext(fs.readFileSync(path.join(app, 'public/js/siraj-review-list.js'), 'utf8'), context);
const settings = context.frappe.listview_settings;
assert.deepEqual(Object.keys(settings).sort(), reviewed.sort());
assert.equal(settings.Person.formatters, 'kept');
for (const doctype of reviewed) {
  const { add_fields: fields, get_indicator: indicator } = settings[doctype];
  assert(fields.includes('workflow_state'));
  assert.equal(String(indicator({ workflow_state: 'Draft' })), 'Draft,gray,workflow_state,=,Draft');
  assert.equal(String(indicator({ workflow_state: 'Verified' })), 'Verified,green,workflow_state,=,Verified');
  assert.equal(indicator({ workflow_state: '<img onerror=alert(1)>' }), undefined);
  assert.equal(indicator({ workflow_state: '__proto__' }), undefined);
}
console.log(`Review-state list view settings passed for ${reviewed.length} DocTypes.`);
