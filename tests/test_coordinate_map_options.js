/* Pure source pins for the form coordinate map (finding A-24).
 *
 * Two defects were reported from the live Desk: the map painted over the
 * sticky form tabs/navbar while scrolling (Leaflet z-indexes leaked into the
 * page stacking context), and wheel zoom was hard-disabled so only the dock
 * buttons worked — unlike every other map in the app.
 *
 * These checks pin the fixes at the source level so they cannot silently
 * regress. The DOM harness (test_coordinate_map.js) predates the map-init
 * size gate and is unwired; see the audit ledger's open items.
 *
 * Run with: node tests/test_coordinate_map_options.js
 */

const assert = require('assert');
const fs = require('fs');

let passed = 0;
function ok(cond, msg) {
  assert(cond, msg);
  passed++;
  console.log('  PASS: ' + msg);
}

const mapSrc = fs.readFileSync('siraj_research/public/js/coordinate_map.js', 'utf8');
const css = fs.readFileSync('siraj_research/public/css/siraj-icons.css', 'utf8');
const shared = fs.readFileSync('siraj_research/public/js/siraj-map/siraj-map.js', 'utf8');

ok(/scrollWheelZoom:\s*true/.test(mapSrc),
  'form coordinate map enables mouse-wheel zoom');
ok(!/scrollWheelZoom:\s*false/.test(mapSrc),
  'form coordinate map no longer hard-disables wheel zoom');
ok(/\.siraj-coordinate-map\s*\{[^}]*\bz-index:\s*0\b/.test(css),
  'form map box creates a stacking context (z-index:0) so map UI stays contained');
ok(/scrollWheelZoom:\s*opts\.scrollZoom !== false/.test(shared),
  'shared map factory keeps wheel zoom on by default (the parity target)');

console.log(`coordinate map options: ${passed} passed`);
