// The region picker of the map search (public/js/siraj-map-search.js) shows one
// list per level that the chosen country really has.
//   node tests/test_region_cascade.js
const assert = require('assert');
const { JSDOM } = require('jsdom');

const { window } = new JSDOM('<main id="host"></main>');
Object.assign(global, { window, document: window.document, __: (s, args = []) => s.replace(/\{(\d)\}/g, (_, i) => args[i]) });
const search = require('../siraj_research/public/js/siraj-map-search.js');

const unit = (name, level) => ({ name, name_en: name, pcode: '', level, bbox: null, centroid: [null, null] });
const tree = {
  '': [0, 'Country', 'Netherlands', 'Iraq'],
  Netherlands: [1, 'Province', 'Flevoland'],
  Flevoland: [3, 'Municipality', 'Dronten'],       // no districts
  Iraq: [1, 'Governorate', 'Al Anbar'],
  'Al Anbar': [2, 'District', 'Ar-Rutbah'],
};
const calls = [];
const frappe = {
  call({ args, callback }) {
    calls.push(args);
    const [level, levelName, ...names] = tree[args.parent || ''] || [5, 'Community'];
    callback({ message: { level, level_name: levelName, children: names.map(name => unit(name, level)) } });
  },
};
const picked = [];
const host = document.getElementById('host');
const mounted = search.mount(host, { frappe, onJump: (...args) => picked.push(args) });
mounted.scopeSel.value = 'regions';
mounted.scopeSel.dispatchEvent(new window.Event('change'));

const lists = () => [...host.querySelectorAll('.sms-cascade-select')];
const choose = (index, name) => {
  const list = lists()[index];
  list.value = name;
  list.dispatchEvent(new window.Event('change'));
  return lists().map(l => l.getAttribute('aria-label'));
};
assert.deepEqual(lists().map(l => l.getAttribute('aria-label')), ['Country']);
assert.deepEqual(choose(0, 'Netherlands'), ['Country', 'Province']);
assert.deepEqual(choose(1, 'Flevoland'), ['Country', 'Province', 'Municipality']);
const { level, parent, parent_level: parentLevel, country } = calls.at(-1);
assert.deepEqual([level, parent, parentLevel, country], [2, 'Flevoland', 1, 'Netherlands']);
choose(2, 'Dronten');
assert.deepEqual([calls.at(-1).level, calls.at(-1).parent_level], [4, 3]);
assert.equal(picked.length, 3, 'every choice moves the map');

// Another country starts a new chain, and clearing a list removes those below it.
assert.deepEqual(choose(0, 'Iraq'), ['Country', 'Governorate']);
assert.deepEqual(choose(1, 'Al Anbar'), ['Country', 'Governorate', 'District']);
assert.deepEqual(choose(1, ''), ['Country', 'Governorate']);
assert.ok(calls[0].limit >= 250, 'all countries are listed');
console.log('Region picker: levels follow the country.');
