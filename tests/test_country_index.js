/* Node tests for the country identity index used by siraj-record-meta.js.
 *
 * Regression suite for the "country field empties the form" defect: the
 * client normaliser used to fabricate an ISO code by truncating the country
 * name to two letters, so "United States" became "UN", "Germany" became "GE"
 * and a country with no configuration silently matched nothing — which the
 * form layer then read as "this country has no administrative levels".
 *
 * The normaliser must now resolve names, aliases, ISO2 and ISO3 codes from
 * the server-provided index and return '' for anything it cannot identify.
 *
 * Run with: NODE_PATH=/tmp/jsdt/node_modules node tests/test_country_index.js
 */

const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const ROOT = path.resolve(__dirname, '..');
const MODULE_PATH = path.join(ROOT, 'siraj_research/public/js/siraj-record-meta.js');

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  runScripts: 'outside-only',
  url: 'http://example.test/app',
});
const w = dom.window;

// The server ships this index at boot (record_icons.boot_session →
// country_admin_config["index"]). Keys are folded: lowercase, no accents,
// single spaces. A slice is enough to pin the matching rules.
const INDEX = {
  names: {
    'israel': 'IL',
    'israel palestine': 'IL',
    'palestinian territory occupied': 'PS',
    'occupied palestinian territory': 'PS',
    'state of palestine': 'PS',
    'palestine': 'PS',
    'west bank': 'PS',
    'فلسطين': 'PS',
    'إسرائيل': 'IL',
    'united states': 'US',
    'united states of america': 'US',
    'usa': 'US',
    'united kingdom': 'GB',
    'uk': 'GB',
    'netherlands': 'NL',
    'holland': 'NL',
    'nigeria': 'NG',
    'niger': 'NE',
    'cote d ivoire': 'CI',
    'turkiye': 'TR',
    'papua new guinea': 'PG',
    'guinea': 'GN',
    'il': 'IL',
    'ps': 'PS',
    'us': 'US',
    'isr': 'IL',
    'pse': 'PS',
  },
  by_code: {
    PS: { en: 'Palestine', ar: 'فلسطين' },
    IL: { en: 'Israel', ar: 'إسرائيل' },
    US: { en: 'United States', ar: 'الولايات المتحدة' },
    NG: { en: 'Nigeria', ar: '' },
  },
};

w.frappe = {
  boot: {
    siraj_record_meta: {
      country_admin_config: {
        countries: {
          PS: {
            name_en: 'Palestine', name_ar: 'فلسطين',
            levels: [
              { id: 'country', label_en: 'Country', label_ar: null, doctype: 'Country', field: 'country', parent: null, resolvable: false },
              { id: 'governorate', label_en: 'Governorate', label_ar: null, doctype: 'Governorate', field: 'governorate', parent: 'country', resolvable: true },
            ],
          },
          NL: {
            name_en: 'Netherlands', name_ar: 'هولندا',
            levels: [
              { id: 'country', label_en: 'Country', label_ar: null, doctype: 'Country', field: 'country', parent: null, resolvable: false },
              { id: 'governorate', label_en: 'Province', label_ar: null, doctype: 'Governorate', field: 'governorate', parent: 'country', resolvable: true },
            ],
          },
        },
        index: INDEX,
      },
    },
  },
};

w.eval(fs.readFileSync(MODULE_PATH, 'utf8'));

const admin = w.sirajCountryAdmin;
let passed = 0;
let failed = 0;
function check(cond, msg) {
  if (cond) { passed++; console.log('  PASS: ' + msg); }
  else { failed++; console.log('  FAIL: ' + msg); }
}
function eq(actual, expected, msg) {
  check(actual === expected, msg + ' (got ' + JSON.stringify(actual) + ', want ' + JSON.stringify(expected) + ')');
}

console.log('Test: the country-admin module is exposed');
check(Boolean(admin), 'window.sirajCountryAdmin exists');
check(admin && typeof admin.normalizeCountryCode === 'function', 'normalizeCountryCode is exported');
check(admin && admin.index && admin.index.names === INDEX.names, 'the server index is exposed');

console.log('Test: Palestine is Palestine, not Israel');
eq(admin.normalizeCountryCode('Palestinian Territory, Occupied'), 'PS', 'Palestinian Territory, Occupied → PS');
eq(admin.normalizeCountryCode('Occupied Palestinian Territory'), 'PS', 'Occupied Palestinian Territory → PS');
eq(admin.normalizeCountryCode('State of Palestine'), 'PS', 'State of Palestine → PS');
eq(admin.normalizeCountryCode('Palestine'), 'PS', 'Palestine → PS');
eq(admin.normalizeCountryCode('فلسطين'), 'PS', 'Arabic name → PS');
eq(admin.normalizeCountryCode('Israel'), 'IL', 'Israel → IL');
eq(admin.normalizeCountryCode('Israel/Palestine'), 'IL', 'the combined region label stays IL');

console.log('Test: full country names resolve to real codes');
eq(admin.normalizeCountryCode('United States of America'), 'US', 'United States of America → US (not UN)');
eq(admin.normalizeCountryCode('United Kingdom'), 'GB', 'United Kingdom → GB');
eq(admin.normalizeCountryCode('Netherlands'), 'NL', 'Netherlands → NL');
eq(admin.normalizeCountryCode('Türkiye'), 'TR', 'Türkiye → TR (diacritics folded)');
eq(admin.normalizeCountryCode("Côte d'Ivoire"), 'CI', "Côte d'Ivoire → CI (apostrophe folded)");

console.log('Test: ISO codes resolve');
eq(admin.normalizeCountryCode('PS'), 'PS', 'PS → PS');
eq(admin.normalizeCountryCode('ps'), 'PS', 'ps → PS');
eq(admin.normalizeCountryCode('PSE'), 'PS', 'ISO3 PSE → PS');
eq(admin.normalizeCountryCode('US'), 'US', 'US → US');

console.log('Test: matching never guesses');
eq(admin.normalizeCountryCode('Atlantis'), '', 'an invented country → ""');
eq(admin.normalizeCountryCode('Chad'), '', 'Chad (absent from this slice) → "" rather than "CH"');
eq(admin.normalizeCountryCode('Germany'), '', 'Germany (absent from this slice) → "" rather than "GE"');
eq(admin.normalizeCountryCode(''), '', 'empty → ""');
eq(admin.normalizeCountryCode(null), '', 'null → ""');
eq(admin.normalizeCountryCode('   '), '', 'whitespace → ""');

console.log('Test: ambiguous names pick the whole word');
eq(admin.normalizeCountryCode('Nigeria'), 'NG', 'Nigeria → NG');
eq(admin.normalizeCountryCode('Niger'), 'NE', 'Niger → NE');
eq(admin.normalizeCountryCode('Papua New Guinea'), 'PG', 'Papua New Guinea → PG');
eq(admin.normalizeCountryCode('Guinea'), 'GN', 'Guinea → GN');

console.log('Test: embedded names still match on word boundaries');
eq(admin.normalizeCountryCode('Ramallah, State of Palestine (PS)'), 'PS', 'a decorated label still resolves');
eq(admin.normalizeCountryCode('  israel  '), 'IL', 'padded input resolves');

console.log('Test: getCountryConfig');
const psCfg = admin.getCountryConfig('Palestine');
check(psCfg.configured !== true, 'Palestine is configured (declared country)');
eq(psCfg.levels.length, 2, 'Palestine has the declared levels');
const nlCfg = admin.getCountryConfig('Holland');
eq(nlCfg.name_en, 'Netherlands', 'Holland resolves to the Netherlands config');
const unknownCfg = admin.getCountryConfig('Atlantis');
eq(unknownCfg.configured, false, 'unknown country config is marked unconfigured');
eq(unknownCfg.levels.length, 1, 'unknown country keeps only the country level');
const ngCfg = admin.getCountryConfig('Nigeria');
eq(ngCfg.configured, false, 'unconfigured known country is marked unconfigured');
eq(ngCfg.name_en, 'Nigeria', 'unconfigured country keeps its real name');
eq(ngCfg.code, 'NG', 'unconfigured country keeps its real code');

console.log('Test: isCountryConfigured');
check(admin.isCountryConfigured('PS') === true, 'PS is configured');
check(admin.isCountryConfigured('NL') === true, 'NL is configured');
check(admin.isCountryConfigured('NG') === false, 'NG is not configured');
check(admin.isCountryConfigured('') === false, 'no country is not configured');

console.log('Test: getApplicableFields');
const adminFields = {
  country: 'country', governorate: 'governorate', district: 'district', place_name: 'place_name',
};
const psFields = admin.getApplicableFields('Palestine', adminFields);
eq(Object.keys(psFields).sort().join(','), 'country,governorate,place_name', 'PS keeps its chain');
const ngFields = admin.getApplicableFields('Nigeria', adminFields);
eq(Object.keys(ngFields).sort().join(','), 'country,place_name', 'unconfigured country keeps country only');

console.log('Test: countryLabel');
eq(admin.countryLabel('PS'), 'Palestine', 'PS label is Palestine');
eq(admin.countryLabel('Nigeria'), 'Nigeria', 'unconfigured country label is its real name');

console.log('');
console.log('========================================');
console.log('Passed: ' + passed + ', Failed: ' + failed);
console.log('========================================');
process.exit(failed > 0 ? 1 : 0);
