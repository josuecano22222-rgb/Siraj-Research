// Picking a linked Place must fill the administrative levels of a record that
// has no location of its own, and must leave every other record alone.
//   node tests/test_linked_place_location.js
const assert = require('assert');
const fs = require('fs');
const { JSDOM } = require('jsdom');

const { window } = new JSDOM('<html><body></body></html>', { runScripts: 'dangerously', url: 'http://example.test/app' });
const handlers = {};
const places = {
  Mapped: { latitude: 33.315, longitude: 44.366, coordinate_origin_confirmed: 0 },
  Unmapped: { latitude: 0, longitude: 0, coordinate_origin_confirmed: 0 },
  Origin: { latitude: 0, longitude: 0, coordinate_origin_confirmed: 1 },
};
window.$ = () => ({ on() {} });
window.sirajCoordinateDocs = { Person: { linked_place_field: 'birthplace' } };
window.frappe = {
  ui: { form: { on: (doctype, events) => { handlers[doctype] = events; } } },
  // Like Frappe: the promise resolves to the whole response, not to the values.
  db: { get_value: async (doctype, name) => ({ message: places[name] || {} }) },
};
const resolved = [];
window.SirajCoordinateMap = { resolveAndApply: (frm, cfg, lat, lon) => resolved.push([lat, lon]) };
for (const file of ['siraj-geopoint-core.js', 'siraj-geopoint.js']) {
  window.eval(fs.readFileSync(`siraj_research/public/js/${file}`, 'utf8'));
}

async function pick(birthplace, own = {}) {
  resolved.length = 0;
  const saved = [];
  const doc = { doctype: 'Person', birthplace, latitude: 0, longitude: 0, ...own };
  await handlers.Person.birthplace({ doc, fields_dict: {}, set_value: async values => { saved.push(values); } });
  assert.deepEqual(saved, [], 'the coordinates of the Place are not copied');
  return JSON.stringify(resolved);
}

window.document.addEventListener('DOMContentLoaded', async () => {
  try {
    assert.equal(await pick('Mapped'), '[[33.315,44.366]]');
    assert.equal(await pick('Unmapped'), '[]', '0, 0 means that the Place has no location');
    assert.equal(await pick('Origin'), '[[0,0]]');
    assert.equal(await pick(''), '[]');
    assert.equal(await pick('Mapped', { latitude: 31.5, longitude: 34.4 }), '[]', 'the record has its own location');
    assert.equal(await pick('Mapped', { latitude: 0, longitude: 32.6 }), '[]', 'the equator is a location');
    console.log('Linked place: levels are resolved from the Place, own coordinates are kept.');
    process.exit(0);
  } catch (error) {
    console.error(error);
    process.exit(1);
  }
});
