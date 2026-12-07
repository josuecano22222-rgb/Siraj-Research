/* Node tests for the map-extent wiring in coordinate_map.js
 *
 * The map is bidirectional. Clicking a point resolves the administrative
 * chain (covered by the Python suite); selecting an administrative unit must
 * focus the map on its extent. These checks pin the *wiring*, because the
 * arithmetic lives in siraj_research/api/geo_extent.py where it is unit
 * tested against Web-Mercator pixel geometry.
 *
 * The module must:
 *   - call the extent endpoint with the selected doctype/name
 *   - fit the map to the returned bbox and draw a highlight
 *   - never focus while the resolver is filling the chain (a map click must
 *     not zoom into a governorate by itself)
 *   - focus on a Link-field pick and from the Geography toolbar button
 *   - start a map-click resolution with no debounce
 *
 * Run with: node tests/test_map_extent_wiring.js
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const SOURCE = path.join(ROOT, 'siraj_research/public/js/coordinate_map.js');
const API = path.join(ROOT, 'siraj_research/api/geo_extent.py');

const source = fs.readFileSync(SOURCE, 'utf8');
const api = fs.readFileSync(API, 'utf8');

let passed = 0;
let failed = 0;

function check(name, condition, detail) {
  if (condition) {
    passed += 1;
    console.log('ok   ' + name);
  } else {
    failed += 1;
    console.log('FAIL ' + name + (detail ? '  (' + detail + ')' : ''));
  }
}

function has(pattern) {
  return new RegExp(pattern).test(source);
}

// --- The endpoint -----------------------------------------------------------
check('api.exposes_admin_extent', /def admin_extent\(/.test(api));
check('api.whitelisted', /@frappe\.whitelist\(methods=\["GET", "POST"\]\)\s*\n\s*def admin_extent/.test(api));
check('api.checks_permission', /has_permission\("Place", "read"\)/.test(api));
check('api.returns_found_false_instead_of_raising', /def not_found\(/.test(api));
check('api.uses_web_mercator_zoom', /_mercator_y/.test(api) && /math\.log2/.test(api));
check('api.bounds_zoom', /MIN_ZOOM = 3/.test(api) && /MAX_ZOOM = 15/.test(api));

// --- Client: the extent call ------------------------------------------------
check('client.calls_extent_endpoint',
  /frappe\.xcall\('siraj_research\.api\.geo_extent\.admin_extent', choice\)/.test(source));
check('client.fits_the_bbox',
  /fitBounds\(\[\[south, west\], \[north, east\]\]/.test(source));
check('client.draws_a_highlight',
  /L\.rectangle\(\[\[south, west\], \[north, east\]\]/.test(source));

// --- Client: the guard ------------------------------------------------------
check('client.has_suppression_flag', /let focusSuppression = 0;/.test(source));
check('client.suppresses_during_chain_fill',
  /function applyAdminChain\(frm, cfg, res\) \{\s*\n\s*focusSuppression \+= 1;/.test(source));
check('client.guards_focus_on_suppression',
  /async function focusAdminExtent\(frm, cfg, target\) \{\s*\n\s*if \(focusSuppression\) return null;/.test(source));
check('client.decrements_suppression',
  /focusSuppression = Math\.max\(0, focusSuppression - 1\)/.test(source));

// --- Client: the entry points ----------------------------------------------
check('client.binds_link_change', /\$input\.on\('change', \(\) => \{ focusAdminExtent\(frm, cfg\); \}\)/.test(source));
check('client.bind_is_idempotent', /siraj-focus-bound/.test(source));
check('client.picks_deepest_unit', /best = \{ doctype: field\.df\.options, name: String\(value\) \}/.test(source));
check('client.has_toolbar_button', /label: t\('Zoom to unit'\)/.test(source));
check('client.exports_focus', /focusAdminExtent, adminFocusTarget,/.test(source));

// --- Client: click immediacy ------------------------------------------------
check('click_passes_zero_delay',
  /map\.on\('click', e => \{[\s\S]{0,400}writePoint\(frm, cfg, e\.latlng, true, \{ delay: 0 \}\)/.test(source));
check('pick_passes_zero_delay',
  /onPick: latlng => \{ if \(current\.editable\) writePoint\(frm, cfg, latlng, true, \{ delay: 0 \}\); \}/.test(source));
check('typing_still_debounced',
  /const delay = options && Number\.isFinite\(options\.delay\) \? Math\.max\(0, options\.delay\) : 350;/.test(source));

// --- Client: the outline (v2.7.0) ------------------------------------------
check('client.fetches_one_outline_on_selection',
  /frappe\.xcall\('siraj_research\.api\.geo_extent\.admin_outline'/.test(source));
check('client.has_draw_helper', /async function drawUnitOutline\(state, code, opts\)/.test(source));
check('client.draws_geojson', /L\.geoJSON\(outline\.geojson/.test(source));
check('client.outline_is_not_interactive',
  /interactive: false,[\s\S]{0,80}bubblingMouseEvents: false/.test(source));
check('client.outline_never_blocks_the_fit',
  /drawUnitOutline\(state, extent\.pcode \|\| choice\.name, \{ dashed: viaAncestor \}\);/.test(source));
check('client.outline_failure_is_quiet', /\[SIRAJ coord\] outline lookup failed/.test(source));
check('client.has_depth_sentence', /function depthSentence\(depth\)/.test(source));
check('client.depth_names_the_frontier',
  /catalogued without geometry/.test(source));
check('client.falls_back_to_the_ancestor',
  /extent\.found === false && extent\.fallback/.test(source));
check('client.draws_the_ancestor_dashed', /dashArray: '5 4'/.test(source));
check('client.names_the_substitution',
  /No boundary is stored for \{0\} — showing \{1\} instead\./.test(source));

// --- Server: the outline endpoint ------------------------------------------
check('api.has_outline_builder', /def build_outline\(/.test(api));
check('api.has_outline_whitelist', /def admin_outline\(pcode=None, dataset=None, max_points=None\)/.test(api));
check('api.outline_has_a_point_budget', /OUTLINE_MAX_POINTS = \d+/.test(api));
check('api.outline_has_a_byte_budget', /OUTLINE_MAX_BYTES = \d+/.test(api));
check('api.drops_insignificant_parts', /def _significant_parts\(/.test(api));
check('api.reports_area_retained', /"area_retained": round\(area_ratio, 4\)/.test(api));

// --- Client: detected-but-unregistered (Option C) ---------------------------
check('client.shows_detected_entries', /function detectedNote\(res\)/.test(source));
check('client.detected_reads_server_block', /Array\.isArray\(res\.detected\)/.test(source));
check('client.detected_names_its_source',
  /parts = \[deepest\.level_label, deepest\.dataset\]/.test(source));
check('client.explains_nearest_country', /Nearest country only/.test(source));

console.log('');
console.log('========================================');
console.log('Passed: ' + passed + ', Failed: ' + failed);
console.log('========================================');
process.exit(failed > 0 ? 1 : 0);
