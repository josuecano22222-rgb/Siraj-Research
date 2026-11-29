/* Node tests for siraj-country-visibility.js
 *
 * Verifies that the country-driven field visibility module correctly:
 * - Hides admin fields not in the country's configured levels
 * - Shows admin fields that are in the country's configured levels
 * - Updates labels to country-specific terminology
 * - Preserves existing values in hidden fields (does not erase them)
 * - Works on form load, country change, and form refresh
 * - Skips non-admin fields (coordinates, provenance, place_name)
 *
 * Run with: node tests/test_country_visibility.js
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const MODULE_PATH = path.join(ROOT, 'siraj_research/public/js/siraj-country-visibility.js');

// Minimal DOM/jQuery stubs.
const _$handlers = {};
function $(sel) {
  if (typeof sel === 'function') return $(document).on(sel);
  if (sel && sel.__isEventTarget) return sel;
  return {
    on: (evt, fn) => { (_$handlers[evt] = _$handlers[evt] || []).push(fn); return this; },
    each: () => this,
    appendTo: () => this,
    empty: () => this,
    addClass: () => this,
    attr: () => this,
    remove: () => this,
    find: () => $([]),
    length: 0,
    $wrapper: { find: () => $([]) },
    df: null,
  };
}
function makeFrm(doctype, fields, doc) {
  const dfProps = {};
  const controls = {};
  fields.forEach(f => {
    controls[f] = {
      df: { fieldname: f, label: f, fieldtype: f === 'country' ? 'Link' : 'Data' },
      get_status: () => 'Write',
      $input: { val: () => doc[f] || '' },
      $wrapper: $([]),
    };
  });
  return {
    doctype,
    doc: doc || {},
    fields_dict: controls,
    set_df_property: (name, prop, val) => {
      dfProps[name] = dfProps[name] || {};
      dfProps[name][prop] = val;
    },
    refresh_field: (name) => { dfProps[name] = dfProps[name] || {}; dfProps[name].refreshed = true; },
    _dfProps: dfProps,
  };
}

// Load the module source and extract the exports + window.
const source = fs.readFileSync(MODULE_PATH, 'utf8');
const moduleWrap = `
(function() {
  var __ = function(s){ return s; };
  var frappe = { ui: { form: { on: function() {} } } };
  var document = { readyState: 'complete', addEventListener: function() {} };
  var window = {};
  // Set up sirajCountryAdmin with normalizeCountryCode, matching the
  // real siraj-record-meta.js boot payload.
  var COUNTRY_NAME_TO_CODE = {
    'israel': 'IL', 'israel/palestine': 'IL', 'palestine': 'IL',
    'palestinian territory, occupied': 'IL', 'state of palestine': 'IL',
    'egypt': 'EG', 'arab republic of egypt': 'EG',
    'iraq': 'IQ', 'republic of iraq': 'IQ',
    'lebanon': 'LB', 'republic of lebanon': 'LB',
    'netherlands': 'NL', 'the netherlands': 'NL', 'holland': 'NL',
  };
  function normalizeCountryCode(code) {
    var raw = (code || '').trim().toLowerCase();
    if (!raw) return '';
    if (COUNTRY_NAME_TO_CODE[raw]) return COUNTRY_NAME_TO_CODE[raw];
    for (var name in COUNTRY_NAME_TO_CODE) {
      if (raw.indexOf(name) !== -1) return COUNTRY_NAME_TO_CODE[name];
    }
    return raw.toUpperCase().slice(0, 2);
  }
  window.sirajCountryAdmin = { normalizeCountryCode: normalizeCountryCode };
  ${source}
  return { visibility: window.SirajCountryVisibility, window: window };
})();
`;
const _loaded = eval(moduleWrap);
const SirajCountryVisibility = _loaded.visibility;
const window = _loaded.window;

let passed = 0, failed = 0;

function resetAdmin() {
  window.sirajCountryAdmin = {
    normalizeCountryCode: (code) => {
      var raw = (code || '').trim().toLowerCase();
      if (!raw) return '';
      var map = {
        'israel': 'IL', 'palestinian territory, occupied': 'IL',
        'netherlands': 'NL', 'egypt': 'EG', 'iraq': 'IQ',
        'lebanon': 'LB',
      };
      if (map[raw]) return map[raw];
      for (var name in map) { if (raw.indexOf(name) !== -1) return map[name]; }
      return raw.toUpperCase().slice(0, 2);
    },
    getCountryLevels: (code) => {
      if (code === 'NL') return ['country', 'governorate', 'municipality'];
      if (code === 'IL') return ['country', 'governorate', 'district', 'municipality', 'village', 'community'];
      if (code === 'ZZ') return ['country'];
      return ['country'];
    },
    getLevelLabels: (code) => {
      if (code === 'NL') return {
        governorate: { en: 'Province', ar: 'المقاطعة' },
        municipality: { en: 'Municipality', ar: 'البلدية' },
      };
      if (code === 'IL') return {
        governorate: { en: 'Governorate', ar: 'المحافظة' },
        district: { en: 'District', ar: 'المنطقة' },
        municipality: { en: 'Municipality', ar: 'البلدية' },
        village: { en: 'Village', ar: 'القرية' },
        community: { en: 'Community', ar: 'المجتمع' },
      };
      return {};
    },
  };
}
function assert(cond, msg) {
  if (cond) { passed++; console.log('  PASS: ' + msg); }
  else { failed++; console.log('  FAIL: ' + msg); }
}

// --- Test 1: NL hides district, village, community ---
console.log('Test: NL hides district, village, community');
resetAdmin();
window.sirajCoordinateDocs = {
  'Person': {
    admin_fields: {
      country: 'country', governorate: 'governorate', district: 'district',
      municipality: 'municipality', village: 'village', community: 'community',
      place_name: 'place_name',
    },
  },
};

const fields = ['country', 'governorate', 'district', 'municipality', 'village', 'community', 'place_name', 'latitude', 'longitude'];
const frm = makeFrm('Person', fields, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(frm, window.sirajCoordinateDocs['Person']);

assert(frm._dfProps.governorate && frm._dfProps.governorate.hidden === 0, 'NL governorate is visible');
assert(frm._dfProps.municipality && frm._dfProps.municipality.hidden === 0, 'NL municipality is visible');
assert(frm._dfProps.district && frm._dfProps.district.hidden === 1, 'NL district is hidden');
assert(frm._dfProps.village && frm._dfProps.village.hidden === 1, 'NL village is hidden');
assert(frm._dfProps.community && frm._dfProps.community.hidden === 1, 'NL community is hidden');

// --- Test 2: NL updates governorate label to "Province" ---
console.log('Test: NL updates governorate label to "Province"');
assert(frm._dfProps.governorate && frm._dfProps.governorate.label === 'Province', 'NL governorate label is "Province"');

// --- Test 3: place_name always visible ---
console.log('Test: place_name always visible');
assert(!frm._dfProps.place_name || frm._dfProps.place_name.hidden !== 1, 'place_name is never hidden');

// --- Test 4: coordinate fields untouched ---
console.log('Test: coordinate fields untouched');
assert(!frm._dfProps.latitude, 'latitude field not touched');
assert(!frm._dfProps.longitude, 'longitude field not touched');

// --- Test 5: IL shows all six levels ---
console.log('Test: IL shows all six levels');
resetAdmin();

const frm2 = makeFrm('Person', fields, { country: 'IL' });
SirajCountryVisibility.applyCountryVisibility(frm2, window.sirajCoordinateDocs['Person']);

assert(frm2._dfProps.governorate.hidden === 0, 'IL governorate visible');
assert(frm2._dfProps.district.hidden === 0, 'IL district visible');
assert(frm2._dfProps.municipality.hidden === 0, 'IL municipality visible');
assert(frm2._dfProps.village.hidden === 0, 'IL village visible');
assert(frm2._dfProps.community.hidden === 0, 'IL community visible');

// --- Test 6: unknown country hides all admin levels except country ---
console.log('Test: unknown country hides all admin levels except country');
resetAdmin();

const frm3 = makeFrm('Person', fields, { country: 'ZZ' });
SirajCountryVisibility.applyCountryVisibility(frm3, window.sirajCoordinateDocs['Person']);

assert(frm3._dfProps.governorate.hidden === 1, 'ZZ governorate hidden');
assert(frm3._dfProps.district.hidden === 1, 'ZZ district hidden');
assert(frm3._dfProps.municipality.hidden === 1, 'ZZ municipality hidden');
assert(frm3._dfProps.village.hidden === 1, 'ZZ village hidden');
assert(frm3._dfProps.community.hidden === 1, 'ZZ community hidden');
assert(!frm3._dfProps.place_name || frm3._dfProps.place_name.hidden !== 1, 'ZZ place_name never hidden');

// --- Test 7: no country selected shows all admin fields ---
console.log('Test: no country selected shows all admin fields');
resetAdmin();

const frm4 = makeFrm('Person', fields, {}); // no country
SirajCountryVisibility.applyCountryVisibility(frm4, window.sirajCoordinateDocs['Person']);

assert(frm4._dfProps.governorate.hidden === 0, 'no country: governorate visible');
assert(frm4._dfProps.district.hidden === 0, 'no country: district visible');
assert(frm4._dfProps.community.hidden === 0, 'no country: community visible');

// --- Test 8: existing values preserved in hidden fields ---
console.log('Test: existing values preserved in hidden fields');
const frm5 = makeFrm('Person', fields, {
  country: 'NL',
  district: 'SomeOldDistrict',
  village: 'SomeOldVillage',
  municipality: 'Amsterdam',
});
SirajCountryVisibility.applyCountryVisibility(frm5, window.sirajCoordinateDocs['Person']);

assert(frm5.doc.district === 'SomeOldDistrict', 'hidden field value preserved in doc');
assert(frm5.doc.village === 'SomeOldVillage', 'hidden field value preserved in doc');
assert(frm5._dfProps.district.hidden === 1, 'district field is hidden');
assert(frm5._dfProps.village.hidden === 1, 'village field is hidden');

// --- Test 9: getConfiguredLevelIds ---
console.log('Test: getConfiguredLevelIds');
const ids = SirajCountryVisibility.getConfiguredLevelIds('NL');
assert(ids instanceof Set, 'returns a Set');
assert(ids.has('country'), 'contains country');
assert(ids.has('governorate'), 'contains governorate');
assert(ids.has('municipality'), 'contains municipality');
assert(!ids.has('district'), 'does not contain district');

// --- Test 10: getLevelLabel ---
console.log('Test: getLevelLabel');
const label = SirajCountryVisibility.getLevelLabel('NL', 'governorate', 'Governorate');
assert(label === 'Province', 'returns country-specific label');
const fallback = SirajCountryVisibility.getLevelLabel('ZZ', 'governorate', 'Governorate');
assert(fallback === 'Governorate', 'returns default label for unknown country');

// --- Test 11: detectCountryCode ---
console.log('Test: detectCountryCode');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'NL' }, fields_dict: { country: {} } }) === 'NL', 'detects NL');
assert(SirajCountryVisibility.detectCountryCode({ doc: {}, fields_dict: {} }) === null, 'returns null for no country');

// Full country names should normalize to ISO codes
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Israel' }, fields_dict: { country: {} } }) === 'IL', 'normalizes Israel to IL');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Netherlands' }, fields_dict: { country: {} } }) === 'NL', 'normalizes Netherlands to NL');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Palestinian Territory, Occupied' }, fields_dict: { country: {} } }) === 'IL', 'normalizes Palestinian Territory to IL');

// --- Summary ---
console.log('');
console.log('========================================');
console.log('Passed: ' + passed + ', Failed: ' + failed);
console.log('========================================');
process.exit(failed > 0 ? 1 : 0);
