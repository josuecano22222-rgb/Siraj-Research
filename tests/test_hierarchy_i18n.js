/* Pure Node regression for locale-aware hierarchy labels.
 *
 * The Desk panel used to render the level caption from `label_ar` first and
 * the value from `label_en` first regardless of the active locale, so an
 * English Desk always showed Arabic captions (الدولة / المحافظة / …) and an
 * Arabic Desk always showed English names. The offline normaliser made it
 * worse by storing the raw field name as `label_ar`.
 *
 * These checks pin the pickers: captions and values follow
 * `frappe.boot.lang`, the offline rows carry real Arabic level labels, and
 * the cascade chain summary picks the same way. No DOM, jQuery or Frappe
 * runtime required.
 *
 * Run with: node tests/test_hierarchy_i18n.js
 */

const assert = require('assert');

// The browser script assigns window.SirajHierarchy at load time; give Node
// a window so the module evaluates exactly as it does in the Desk.
globalThis.window = globalThis.window || globalThis;

const hierarchy = require('../siraj_research/public/js/siraj-hierarchy.js');
const core = require('../siraj_research/public/js/siraj-cascade-core.js');

let passed = 0;
function ok(cond, msg) {
  assert(cond, msg);
  passed++;
  console.log('  PASS: ' + msg);
}

// --- Server-shaped level rows (geo_hierarchy_ui._level_row) -----------------
const serverRow = {
  level: 1,
  field: 'governorate',
  doctype: 'Governorate',
  label: 'Governorate',
  label_ar: 'المحافظة',
  label_en: 'Irbid Governorate',
  label_ar_value: 'محافظة إربد',
  code: 'JO-JR',
  status: 'linked',
};

ok(hierarchy.levelLabel(serverRow, 'en') === 'Governorate',
  'English locale shows the English level caption');
ok(hierarchy.levelLabel(serverRow, 'ar') === 'المحافظة',
  'Arabic locale shows the Arabic level caption');
ok(hierarchy.levelLabel({ label: 'Village', label_ar: 'القرية' }, 'en') === 'Village',
  'English caption survives when only the fallback row is present');
ok(hierarchy.levelLabel({ label: 'Village', label_ar: 'القرية' }, 'ar') === 'القرية',
  'Arabic caption survives when only the fallback row is present');

ok(hierarchy.levelValue(serverRow, 'en') === 'Irbid Governorate',
  'English locale shows the English record name');
ok(hierarchy.levelValue(serverRow, 'ar') === 'محافظة إربد',
  'Arabic locale shows the Arabic record name');
ok(hierarchy.levelValue({ label: 'Village', label_ar: 'القرية' }, 'en') === '—',
  'a gap row with no code renders an em dash, not a caption leak');
ok(hierarchy.levelValue({ label: 'Village', label_ar: 'القرية', code: 'JO-V1' }, 'en') === 'JO-V1',
  'the code is the last resort for a nameless row');
ok(hierarchy.levelValue({ label: 'Village', label_ar: 'القرية', label_ar_value: 'قرية' }, 'ar') === 'قرية',
  'Arabic value wins over the code in an Arabic locale');

// --- uiLang: frappe.boot.lang with an English fallback -----------------------
ok(hierarchy.uiLang() === 'en', 'uiLang defaults to English without Frappe');
globalThis.frappe = { boot: { lang: 'ar' } };
ok(hierarchy.uiLang() === 'ar', 'uiLang reads frappe.boot.lang');
ok(hierarchy.levelLabel(serverRow) === 'المحافظة',
  'pickers default to the boot locale when no lang is passed');
ok(hierarchy.levelValue(serverRow) === 'محافظة إربد',
  'value picker defaults to the boot locale too');
delete globalThis.frappe;
ok(hierarchy.uiLang() === 'en', 'uiLang falls back to English again');

// --- Offline normaliser: real Arabic captions, not the field name ------------
const offlineRaw = {
  admin_chain: {
    country: { name_en: 'Jordan', name_ar: 'الأردن', linked_name: 'JO', pcode: 'JO' },
    governorate: { name_en: 'Irbid', name_ar: 'إربد', pcode: 'JO-JR' },
  },
};
const offline = hierarchy.normaliseOffline(offlineRaw, 31.5, 35.9, null);
ok(offline.levels[0].label === 'Country', 'offline country row keeps its English caption');
ok(offline.levels[0].label_ar === 'الدولة',
  'offline country row carries the Arabic caption, not "country"');
ok(offline.levels[1].label_ar === 'المحافظة',
  'offline governorate row carries the Arabic caption, not "governorate"');
ok(offline.levels[0].label_en === 'Jordan', 'offline country value keeps its English name');
ok(offline.levels[0].label_ar_value === 'الأردن', 'offline country value keeps its Arabic name');
ok(offline.levels[2].label_ar === 'المنطقة', 'unresolved offline levels still get Arabic captions');
ok(offline.text_en.startsWith('Jordan › Irbid'),
  'offline result precomputes the English chain');
ok(offline.text_ar.startsWith('الأردن › إربد'),
  'offline result precomputes the Arabic chain');
ok(hierarchy.formatChain(offline, 'en').startsWith('Jordan › Irbid'),
  'English chain starts with the English names');
ok(hierarchy.formatChain(offline, 'ar').startsWith('الأردن › إربد'),
  'Arabic chain starts with the Arabic names');

// --- Cascade chain summary (siraj-cascade-core.pickChainLabel) ---------------
const chainRow = { value: 'Governorate A', label_en: 'Governorate A', label_ar: 'محافظة أ', code: '' };
ok(core.pickChainLabel(chainRow, 'en') === 'Governorate A',
  'cascade summary picks the English name in an English locale');
ok(core.pickChainLabel(chainRow, 'ar') === 'محافظة أ',
  'cascade summary picks the Arabic name in an Arabic locale');
ok(core.pickChainLabel({ value: '' }, 'en') === null, 'empty chain rows contribute nothing');
globalThis.frappe = { boot: { lang: 'ar' } };
ok(core.pickChainLabel(chainRow) === 'محافظة أ',
  'cascade picker defaults to the boot locale');
ok(core.uiLang() === 'ar', 'core uiLang reads frappe.boot.lang');
delete globalThis.frappe;

console.log(`hierarchy i18n: ${passed} passed`);
