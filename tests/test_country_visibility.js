/* Node tests for siraj-country-visibility.js
 *
 * Regression suite for the "everything after Country disappears" defect:
 * a SIRAJ form lost every administrative field as soon as a country was
 * selected, on every DocType that carries the location block.
 *
 * The module must:
 *   - hide only levels that a *configured* country declares it does not have
 *   - hide nothing at all for unknown / unconfigured countries
 *   - never hide `country`, `place_name`, coordinate fields or layout breaks
 *   - never hide a field that already holds a value
 *   - relabel fields to the country's terminology and restore the original
 *     labels when the country is cleared
 *   - be idempotent: an unchanged form receives no set_df_property writes
 *
 * Run with: node tests/test_country_visibility.js
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const MODULE_PATH = path.join(ROOT, 'siraj_research/public/js/siraj-country-visibility.js');

// Minimal DOM/jQuery stubs.
const _$handlers = {};
const $ = function (sel) {
  if (typeof sel === 'function') return $(document).on(sel);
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
  };
};

/**
 * Build a fake form.
 * `fields` may be a list of names (Data controls) or of
 * {fieldname, fieldtype, label} objects.
 */
function makeFrm(doctype, fields, doc) {
  const dfProps = {};
  let writes = 0;
  const controls = {};
  fields.forEach(spec => {
    const def = typeof spec === 'string'
      ? { fieldname: spec, label: spec, fieldtype: spec === 'country' ? 'Link' : 'Data' }
      : Object.assign({ label: spec.fieldname, fieldtype: 'Data' }, spec);
    controls[def.fieldname] = {
      df: { fieldname: def.fieldname, label: def.label, fieldtype: def.fieldtype },
      get_status: () => 'Write',
      $input: { val: () => (doc || {})[def.fieldname] || '' },
      $wrapper: $([]),
    };
  });
  return {
    doctype,
    doc: doc || {},
    fields_dict: controls,
    set_df_property: (name, prop, val) => {
      writes++;
      dfProps[name] = dfProps[name] || {};
      dfProps[name][prop] = val;
    },
    refresh_field: (name) => { dfProps[name] = dfProps[name] || {}; dfProps[name].refreshed = true; },
    _dfProps: dfProps,
    _writes: () => writes,
  };
}

// Load the module source and extract the exports + window.
const source = fs.readFileSync(MODULE_PATH, 'utf8');
const moduleWrap = `
(function() {
  var __ = function(s){ return s; };
  var frappe = { ui: { form: { on: function() {} } }, boot: { lang: 'en' } };
  var document = { readyState: 'complete', addEventListener: function() {} };
  var window = {};
  ${source}
  return { visibility: window.SirajCountryVisibility, window: window, frappe: frappe };
})();
`;
const _loaded = eval(moduleWrap); // eslint-disable-line no-eval
const SirajCountryVisibility = _loaded.visibility;
const window = _loaded.window;
const _frappe = _loaded.frappe;

// The module only writes when a value changes, so "visible" is a property of
// the control's df, not of the write log.
function visible(frm, name) {
  const control = frm.fields_dict[name];
  return !control || !control.df.hidden;
}
function hidden(frm, name) {
  const control = frm.fields_dict[name];
  return Boolean(control && control.df.hidden);
}
function labelOf(frm, name) {
  const control = frm.fields_dict[name];
  return control ? control.df.label : undefined;
}

let passed = 0, failed = 0;
function assert(cond, msg) {
  if (cond) { passed++; console.log('  PASS: ' + msg); }
  else { failed++; console.log('  FAIL: ' + msg); }
}

// A stand-in for window.sirajCountryAdmin that mirrors the real module's
// contract, including the strict normaliser (unknown names → '').
function resetAdmin() {
  const NAMES = {
    'israel': 'IL',
    'palestinian territory occupied': 'PS',
    'palestine': 'PS',
    'state of palestine': 'PS',
    'netherlands': 'NL', 'holland': 'NL',
    'egypt': 'EG', 'iraq': 'IQ', 'lebanon': 'LB',
    'united states': 'US', 'germany': 'DE', 'jordan': 'JO',
    'il': 'IL', 'ps': 'PS', 'nl': 'NL', 'us': 'US', 'de': 'DE', 'jo': 'JO',
  };
  const CONFIGURED = { IL: 1, PS: 1, NL: 1, EG: 1, IQ: 1, LB: 1 };
  window.sirajCountryAdmin = {
    normalizeCountryCode: (value) => {
      const key = String(value || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
      if (!key) return '';
      if (NAMES[key]) return NAMES[key];
      const padded = ' ' + key + ' ';
      let best = '', bestLen = 0;
      for (const name of Object.keys(NAMES)) {
        if (name.length > bestLen && padded.indexOf(' ' + name + ' ') !== -1) {
          best = NAMES[name]; bestLen = name.length;
        }
      }
      return best; // unknown → '', never a fabricated code
    },
    getCountryLevels: (code) => {
      if (code === 'NL') return ['country', 'governorate', 'municipality'];
      if (code === 'IL' || code === 'PS') return ['country', 'governorate', 'district', 'municipality', 'village', 'community'];
      if (code === 'EG' || code === 'IQ') return ['country', 'governorate', 'district', 'municipality', 'village'];
      if (code === 'LB') return ['country', 'governorate', 'district', 'municipality'];
      return ['country'];
    },
    getLevelLabels: (code) => {
      if (code === 'NL') return {
        governorate: { en: 'Province', ar: 'المقاطعة' },
        municipality: { en: 'Municipality', ar: 'البلدية' },
      };
      if (code === 'IL' || code === 'PS') return {
        governorate: { en: 'Governorate', ar: 'المحافظة' },
        district: { en: 'District', ar: 'المنطقة' },
      };
      return {};
    },
    isCountryConfigured: (code) => Boolean(CONFIGURED[code]),
  };
}

// The field order of the shipped DocTypes: country is immediately followed
// by the whole administrative chain, then the rest of the record.
const PERSON_FIELDS = [
  { fieldname: 'sb_location', label: 'Location', fieldtype: 'Section Break' },
  'latitude', 'longitude', 'geo_point', 'country',
  'governorate', 'district', 'municipality', 'village', 'community',
  'place_name', 'position_title', 'source_document',
];

function personConfig(extra) {
  return {
    admin_fields: Object.assign({
      country: 'country', governorate: 'governorate', district: 'district',
      municipality: 'municipality', village: 'village', community: 'community',
      place_name: 'place_name',
    }, extra || {}),
  };
}

// --- Test 1: NL hides district/village/community, keeps its own levels ---
console.log('Test: NL hides only the levels it does not have');
resetAdmin();
let frm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
let result = SirajCountryVisibility.applyCountryVisibility(frm, personConfig());

assert(visible(frm, 'governorate'), 'NL governorate visible');
assert(visible(frm, 'municipality'), 'NL municipality visible');
assert(hidden(frm, 'district'), 'NL district hidden');
assert(hidden(frm, 'village'), 'NL village hidden');
assert(hidden(frm, 'community'), 'NL community hidden');
assert(result.country === 'NL' && result.code === 'NL' && result.configured === true,
  'result reports NL as configured');
assert(result.hidden.sort().join(',') === 'community,district,village', 'only 3 fields hidden');

// --- Test 2: label follows the country ---
console.log('Test: label follows the country');
assert(labelOf(frm, 'governorate') === 'Province', 'NL governorate labelled "Province"');

// --- Test 3: always-visible fields are never touched ---
console.log('Test: anchor fields are never touched');
assert(visible(frm, 'country'), 'country never hidden');
assert(visible(frm, 'place_name'), 'place_name never hidden');
assert(!frm._dfProps.latitude, 'latitude not touched');
assert(!frm._dfProps.longitude, 'longitude not touched');
assert(visible(frm, 'sb_location'), 'Section Break never hidden');

// --- Test 4: layout breaks named as admin fields are skipped ---
console.log('Test: layout breaks in admin_fields are skipped');
resetAdmin();
const layoutFrm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(layoutFrm, personConfig({ community: 'sb_location' }));
assert(visible(layoutFrm, 'sb_location'),
  'Section Break mapped as an admin field stays visible');
assert(!layoutFrm._dfProps.position_title, 'unrelated trailing field never touched');

// --- Test 5: IL/PS show the full six-level chain ---
console.log('Test: IL and PS show the full chain');
resetAdmin();
const ilFrm = makeFrm('Person', PERSON_FIELDS, { country: 'IL' });
SirajCountryVisibility.applyCountryVisibility(ilFrm, personConfig());
['governorate', 'district', 'municipality', 'village', 'community'].forEach(f => {
  assert(visible(ilFrm, f), 'IL ' + f + ' visible');
});
const psFrm = makeFrm('Person', PERSON_FIELDS, { country: 'Palestinian Territory, Occupied' });
const psResult = SirajCountryVisibility.applyCountryVisibility(psFrm, personConfig());
assert(psResult.code === 'PS', 'Palestinian Territory normalises to PS (not IL)');
assert(visible(psFrm, 'district'), 'PS keeps the district level');

// --- Test 6: THE REGRESSION — unknown country hides nothing ---
console.log('Test: unknown country hides nothing');
resetAdmin();
const unknownFrm = makeFrm('Person', PERSON_FIELDS, { country: 'Zzyzx' });
const unknownResult = SirajCountryVisibility.applyCountryVisibility(unknownFrm, personConfig());
assert(unknownResult.code === '', 'unknown country normalises to "" (no fabricated code)');
assert(unknownResult.configured === false, 'unknown country is not configured');
['country', 'governorate', 'district', 'municipality', 'village', 'community'].forEach(f => {
  assert(visible(unknownFrm, f), 'unknown: ' + f + ' stays visible');
});
assert(unknownResult.hidden.length === 0, 'unknown country hides no field at all');

// --- Test 7: unconfigured real country hides nothing either ---
console.log('Test: unconfigured real country hides nothing');
['United States', 'Germany', 'Jordan'].forEach(name => {
  resetAdmin();
  const f = makeFrm('Person', PERSON_FIELDS, { country: name });
  const r = SirajCountryVisibility.applyCountryVisibility(f, personConfig());
  assert(r.configured === false && r.hidden.length === 0,
    name + ' resolves to a real code but hides nothing');
});

// --- Test 8: a field holding data is never hidden ---
console.log('Test: a field holding data is never hidden');
resetAdmin();
const dataFrm = makeFrm('Person', PERSON_FIELDS, {
  country: 'NL', district: 'SomeOldDistrict', municipality: 'Amsterdam',
});
const dataResult = SirajCountryVisibility.applyCountryVisibility(dataFrm, personConfig());
assert(dataResult.hidden.indexOf('district') === -1, 'district with a value stays visible');
assert(visible(dataFrm, 'district'), 'district with a value stays visible');
assert(dataFrm.doc.district === 'SomeOldDistrict', 'value preserved');

// --- Test 9: idempotent — a second pass writes nothing ---
console.log('Test: idempotent');
resetAdmin();
const idemFrm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(idemFrm, personConfig());
const before = idemFrm._writes();
const second = SirajCountryVisibility.applyCountryVisibility(idemFrm, personConfig());
assert(idemFrm._writes() === before, 'second pass performs no set_df_property calls');
assert(second.hidden.length === 0 && second.shown.length === 0 && second.labelled.length === 0,
  'second pass reports no changes');

// --- Test 10: clearing the country restores fields and labels ---
console.log('Test: clearing the country restores fields and labels');
resetAdmin();
const clearFrm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(clearFrm, personConfig());
assert(labelOf(clearFrm, 'governorate') === 'Province', 'NL label applied');
clearFrm.doc.country = '';
const cleared = SirajCountryVisibility.applyCountryVisibility(clearFrm, personConfig());
assert(cleared.configured === false, 'cleared form is unconfigured');
assert(visible(clearFrm, 'district'), 'district visible again after clearing');
assert(labelOf(clearFrm, 'governorate') === 'governorate', 'original label restored');

// --- Test 10b: switching to an unconfigured country restores the fields ---
console.log('Test: switching NL → United States restores the hidden fields');
resetAdmin();
const switchFrm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(switchFrm, personConfig());
assert(hidden(switchFrm, 'district'), 'NL hides district');
switchFrm.doc.country = 'United States';
const switched = SirajCountryVisibility.applyCountryVisibility(switchFrm, personConfig());
assert(switched.code === 'US' && switched.configured === false, 'United States is not configured');
assert(visible(switchFrm, 'district'), 'district comes back');
assert(visible(switchFrm, 'village') && visible(switchFrm, 'community'), 'village and community come back');
assert(labelOf(switchFrm, 'governorate') === 'governorate', 'the Dutch label is gone');

// --- Test 11: detectCountryCode ---
console.log('Test: detectCountryCode');
resetAdmin();
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'NL' }, fields_dict: { country: {} } }) === 'NL', 'detects NL');
assert(SirajCountryVisibility.detectCountryCode({ doc: {}, fields_dict: {} }) === null, 'returns null for no country');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Israel' }, fields_dict: { country: {} } }) === 'IL', 'normalises Israel to IL');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Palestinian Territory, Occupied' }, fields_dict: { country: {} } }) === 'PS', 'normalises Palestinian Territory to PS');
assert(SirajCountryVisibility.detectCountryCode({ doc: { country: 'Nowhere' }, fields_dict: { country: {} } }) === '', 'unknown name → ""');

// --- Test 12: standard Frappe forms with a lone country field are ignored ---
console.log('Test: forms with only a country field are ignored');
resetAdmin();
window.sirajCoordinateDocs = {};
const contactFrm = makeFrm('Contact', ['first_name', 'country', 'email'], { country: 'Germany' });
assert(SirajCountryVisibility.hasAdminFields(contactFrm, SirajCountryVisibility.getConfig('Contact')) === false,
  'Contact has no SIRAJ admin fields');
assert(SirajCountryVisibility.refreshVisibility(contactFrm) === null, 'refreshVisibility is a no-op');
assert(contactFrm._writes() === 0, 'no writes on a standard Frappe form');

// --- Test 13: getConfiguredLevelIds / getLevelLabel / isConfiguredCountry ---
console.log('Test: config helpers');
const ids = SirajCountryVisibility.getConfiguredLevelIds('NL');
assert(ids instanceof Set, 'returns a Set');
assert(ids.has('country') && ids.has('governorate') && ids.has('municipality'), 'contains NL levels');
assert(!ids.has('district'), 'does not contain district');
assert(SirajCountryVisibility.getLevelLabel('NL', 'governorate', 'Governorate') === 'Province', 'country-specific label');
assert(SirajCountryVisibility.getLevelLabel('ZZ', 'governorate', 'Governorate') === 'Governorate', 'default label for unknown country');
assert(SirajCountryVisibility.isConfiguredCountry('NL') === true, 'NL is configured');
assert(SirajCountryVisibility.isConfiguredCountry('US') === false, 'US is not configured');
assert(SirajCountryVisibility.isConfiguredCountry('') === false, 'no country is not configured');

// --- Test 13b: country terminology follows the active locale ---
// The label picker used to return `label.en` for every user, so an Arabic
// Desk got English country terminology ("Province" instead of "المقاطعة").
console.log('Test: labels follow frappe.boot.lang');
_frappe.boot.lang = 'ar';
assert(SirajCountryVisibility.getLevelLabel('NL', 'governorate', 'Governorate') === 'المقاطعة',
  'Arabic locale gets the Arabic country-specific label');
assert(SirajCountryVisibility.getLevelLabel('ZZ', 'governorate', 'Governorate') === 'Governorate',
  'unknown country still falls back to the default label in Arabic');
resetAdmin();
const arFrm = makeFrm('Person', PERSON_FIELDS, { country: 'NL' });
SirajCountryVisibility.applyCountryVisibility(arFrm, personConfig());
assert(labelOf(arFrm, 'governorate') === 'المقاطعة',
  'form relabels to the Arabic terminology in an Arabic locale');
assert(visible(arFrm, 'municipality') && hidden(arFrm, 'district'),
  'visibility rules are unchanged in an Arabic locale');
_frappe.boot.lang = 'en';
assert(SirajCountryVisibility.getLevelLabel('NL', 'governorate', 'Governorate') === 'Province',
  'English locale restored after the Arabic pass');

// --- Test 14: no country selected shows every admin field ---
console.log('Test: no country selected shows every admin field');
resetAdmin();
const blankFrm = makeFrm('Person', PERSON_FIELDS, {});
SirajCountryVisibility.applyCountryVisibility(blankFrm, personConfig());
assert(visible(blankFrm, 'governorate'), 'no country: governorate visible');
assert(visible(blankFrm, 'community'), 'no country: community visible');

// --- Summary ---
console.log('');
console.log('========================================');
console.log('Passed: ' + passed + ', Failed: ' + failed);
console.log('========================================');
process.exit(failed > 0 ? 1 : 0);
