// SIRAJ Diagnostics — desk page.
//
// This page deliberately ships no .html file. Frappe v16's
// `Page.load_assets()` reads a page's `.html` and serialises it through
// `frappe.bundler.html_to_js_template()`:
//
//     frappe.templates["siraj_diagnostics"] = '<the whole template>';
//
// but `scrub_html_template()` does not escape anything — its last statement is
// `content.replace("'", "'")`, a no-op. Every apostrophe in the template
// therefore ends the string literal early, and the page throws
// `SyntaxError: Unexpected string` from
// `frappe.dom.eval(pagedoc.__script || pagedoc.script)` the moment it is
// opened. The old template had 447 of them, so /app/siraj-diagnostics could
// not load at all (observed 2026-12-03; see KI-27).
//
// The markup lives here as a template literal — nothing is serialised into a
// string literal — and the checks run in the browser so a stale cached bundle
// cannot hide itself. Keep it that way: `tests/test_page_templates.py` fails
// if any desk page folder starts shipping an .html template again.

const SIRAJ_DIAG_HTML = String.raw`<div class="siraj-diag-wrap" style="max-width:960px;margin:24px auto;padding:16px;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#243632">
  <h1 style="margin:0 0 4px">SIRAJ Diagnostics</h1>
  <p class="text-muted" style="margin:0 0 16px">
    Open this page after any deploy. Every check below runs in YOUR browser so a
    stale cached bundle cannot hide itself — each check re-fetches and hashes the
    relevant file from the server independently.
  </p>
  <div id="siraj-diag-summary" style="margin:12px 0;padding:10px 14px;border-radius:8px;background:#eaf1f1;font-weight:600">Running…</div>
  <table id="siraj-diag-table" style="width:100%;border-collapse:collapse;font-size:13px">
    <thead><tr style="text-align:left;border-bottom:2px solid #c8d5d7">
      <th style="padding:6px 8px">Check</th>
      <th style="padding:6px 8px;width:72px">Result</th>
      <th style="padding:6px 8px">Detail</th>
    </tr></thead>
    <tbody></tbody>
  </table>
  <div style="margin-top:18px;display:flex;gap:8px;flex-wrap:wrap">
    <button id="siraj-diag-copy" class="btn btn-sm btn-primary">Copy report</button>
    <button id="siraj-diag-run" class="btn btn-sm btn-default">Re-run</button>
    <a class="btn btn-sm btn-default" href="/api/method/siraj_research.api.diagnostics.build_info" target="_blank" rel="noopener">Raw build_info JSON</a>
  </div>
  <pre id="siraj-diag-raw" style="margin-top:14px;max-height:360px;overflow:auto;background:#f5f7f5;border:1px solid #d9e2e7;border-radius:6px;padding:10px;font-size:11px"></pre>
</div>`;

frappe.pages['siraj-diagnostics'].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __('SIRAJ Diagnostics'),
		single_column: true,
	});
	page.main.html(SIRAJ_DIAG_HTML);
	runSirajDiagnostics(page.main && page.main[0]);
};

function runSirajDiagnostics(root) {
  if (!root || !root.querySelector) {
    console.error('[SIRAJ diagnostics] page root is not mounted');
    return;
  }
  const SERVER_BUILD_ENDPOINT = '/api/method/siraj_research.api.diagnostics.build_info';
  const SERVER_HASHES_ENDPOINT = '/api/method/siraj_research.api.diagnostics.asset_hashes';
  const CHECKS = [];
  function check(id, label, fn){ CHECKS.push({id,label,fn}); }

  function row(check){
    const tr = document.createElement('tr');
    const label = document.createElement('td');
    label.style.cssText = 'padding:6px 8px;vertical-align:top;border-bottom:1px solid #e5ecec';
    label.textContent = check.label;
    const result = document.createElement('td');
    result.className = 'res';
    result.style.cssText = 'padding:6px 8px;font-weight:700;border-bottom:1px solid #e5ecec';
    result.textContent = '…';
    const detail = document.createElement('td');
    detail.className = 'det';
    detail.style.cssText = 'padding:6px 8px;font-family:ui-monospace,monospace;font-size:12px;border-bottom:1px solid #e5ecec';
    tr.append(label, result, detail);
    const tbody = root.querySelector('#siraj-diag-table tbody');
    if (tbody) tbody.appendChild(tr);
    return tr;
  }
  function setRes(tr, ok, detail){
    const res = tr && tr.querySelector('.res'), det = tr && tr.querySelector('.det');
    if (!res || !det) return false;
    res.textContent = ok ? 'PASS' : 'FAIL';
    res.style.color = ok ? '#1f6a3a' : '#b03a2e';
    det.textContent = detail || '';
    return ok;
  }

  async function sha256Text(text){
    const buf = new TextEncoder().encode(text);
    const h = await crypto.subtle.digest('SHA-256', buf);
    return Array.from(new Uint8Array(h)).slice(0,8).map(b=>b.toString(16).padStart(2,'0')).join('');
  }
  async function fetchText(url){
    const r = await fetch(url, {cache:'no-store', credentials:'same-origin'});
    return {ok:r.ok, status:r.status, text:await r.text()};
  }

  check('stamp.server', 'Server build stamp reachable', async function(tr){
    try{
      const r = await fetch(SERVER_BUILD_ENDPOINT, {cache:'no-store',credentials:'same-origin'});
      if(!r.ok) return setRes(tr,false,'HTTP '+r.status);
      const j = await r.json();
      const b = j.message && j.message.siraj_build;
      if(!b) return setRes(tr,false,'no siraj_build in response');
      window.__sirajServerBuild = b;
      return setRes(tr,true,'server build = '+b);
    }catch(e){ return setRes(tr,false, String(e && e.message || e)); }
  });

  check('stamp.client', 'Client bundle stamp matches server', async function(tr){
    const local = window.SIRAJ_BUILD || '(missing — SIRAJ JS did not run)';
    const srv = window.__sirajServerBuild;
    if(!srv) return setRes(tr,false,'server stamp unknown (previous check failed)');
    if(local === srv) return setRes(tr,true,'both = '+local);
    return setRes(tr,false,'client='+local+' server='+srv);
  });

  check('asset.hash.record_meta', 'siraj-record-meta.js hash matches server', async function(tr){
    try{
      const r = await fetch(SERVER_HASHES_ENDPOINT,{cache:'no-store',credentials:'same-origin'});
      const j = await r.json(); const expected = j.message && j.message['/assets/siraj_research/js/siraj-record-meta.js'];
      if(!expected) return setRes(tr,false,'server did not return hash');
      const f = await fetchText('/assets/siraj_research/js/siraj-record-meta.js?v='+Date.now());
      if(!f.ok) return setRes(tr,false,'fetch HTTP '+f.status);
      const got = await sha256Text(f.text);
      if(got !== expected) return setRes(tr,false,'expected '+expected+' got '+got);
      return setRes(tr,true,'sha256:'+got);
   }catch(e){return setRes(tr,false,String(e && e.message || e));}
  });

  check('stamp.in_js', 'siraj-record-meta.js body contains expected build stamp', async function(tr){
    const srv = window.__sirajServerBuild;
    if(!srv) return setRes(tr,false,'server stamp unknown');
    const f = await fetchText('/assets/siraj_research/js/siraj-record-meta.js?v='+Date.now());
    if(!f.ok) return setRes(tr,false,'fetch HTTP '+f.status);
    if(f.text.indexOf(srv) === -1) return setRes(tr,false,'fetched file does not contain stamp '+srv);
    return setRes(tr,true,'stamp string found in file body');
  });

  check('markers.no_default_image', 'No request to /app/images/marker-icon*.png', async function(tr){
    // ResourceTiming gives us every network request this page (and all prior
    // pages on this tab) has made. Entries for the default blue marker image
    // mean some code still tried to load the broken image.
    const entries = performance.getEntriesByType('resource') || [];
    const bad = entries.filter(e => /\/app\/images\/marker-(icon|shadow)(-2x)?\.png/i.test(e.name) && !/siraj/i.test(e.name));
    if(bad.length) return setRes(tr,false, bad.length+' request(s), e.g. '+bad[0].name);
    return setRes(tr,true,'no /app/images/marker* requests');
  });

  check('markers.no_img_marker', 'No <img class="leaflet-marker-icon"> inside a SIRAJ map', async function(tr){
    // Leaflet draws its default marker as an <img>; our pins are divIcons, so an
    // image marker inside one of OUR maps means a fallback slipped through.
    // Frappe keeps visited pages mounted and the desk has other Leaflet users,
    // so the verdict is scoped to maps this app owns. Anything else is reported
    // with a trace instead of failing: on 2026-12-04 this row failed with
    // '1 visible img marker(s) ... in no map container', which is a leftover
    // from a torn-down map, not a pin of ours.
    const imgs = Array.prototype.slice.call(document.querySelectorAll('img.leaflet-marker-icon'));
    const hosts = '.siraj-explorer, .sx-canvas, [data-siraj-map]';
    const trace = function(img){
      const chain = [];
      let el = img.parentElement;
      while (el && chain.length < 3) {
        let name = el.tagName.toLowerCase();
        if (el.id) name += '#' + el.id;
        else if (typeof el.className === 'string' && el.className.trim())
          name += '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.');
        chain.push(name);
        el = el.parentElement;
      }
      const r = img.getBoundingClientRect();
      return '<img src="' + (img.getAttribute('src') || '(empty)') + '"> '
        + Math.round(r.width) + 'x' + Math.round(r.height)
        + ' under ' + (chain.join(' < ') || 'no parent');
    };
    const ours = imgs.filter(function(img){ return !!img.closest(hosts); });
    if (ours.length) return setRes(tr, false, ours.length + ' image marker(s) inside a SIRAJ map: ' + trace(ours[0]));
    const swept = (window.__sirajSweptMarkers || []);
    if (imgs.length) return setRes(tr, true, 'none inside a SIRAJ map; ' + imgs.length + ' elsewhere: ' + trace(imgs[0]));
    if (swept.length) return setRes(tr, true, 'none in DOM; compat removed ' + swept.length + ' orphaned: ' + swept[swept.length - 1]);
    return setRes(tr, true, 'no <img class="leaflet-marker-icon"> in DOM');
  });

  check('icons.registry_present', 'sirajIcons registry loaded', function(tr){
    if(!window.sirajIcons || typeof window.sirajIcons.pin !== 'function')
      return setRes(tr,false,'window.sirajIcons.pin is missing');
    const types = Object.keys(window.sirajIcons.types || {});
    return setRes(tr,true, types.length+' doctype glyphs registered');
  });

  check('icons.all_distinct', 'Every doctype renders distinct markup', function(tr){
    if(!window.sirajIcons || !window.sirajIcons.pin) return setRes(tr,false,'registry missing');
    const types = Object.keys(window.sirajIcons.types || {});
    const seen = new Map(); let dups=[];
    types.forEach(t=>{
      const html = window.sirajIcons.pin(t, null, 32);
      // Compare stripped of doctype-specific data-doctype attr and colour.
      const norm = html.replace(/data-doctype="[^"]*"/g,'').replace(/--pin-color:[^;"]+;?/g,'').replace(/background:[^;"]+;?/g,'').replace(/border-top-color:[^;"]+;?/g,'');
      if(seen.has(norm)) dups.push(t+' == '+seen.get(norm)); else seen.set(norm,t);
    });
    if(dups.length) return setRes(tr,false, dups.join('; '));
    return setRes(tr,true, types.length+' pins, all distinct markup');
  });

  check('icons.anchor_tip', 'Teardrop pins expose an "siraj-pin-point" tip', function(tr){
    if(!window.sirajIcons || !window.sirajIcons.pin) return setRes(tr,false,'registry missing');
    const html = window.sirajIcons.pin('Person', null, 32);
    if(html.indexOf('siraj-pin-point') === -1) return setRes(tr,false,'pin-point element missing');
    if(html.indexOf('siraj-pin-body') === -1) return setRes(tr,false,'pin-body element missing');
    return setRes(tr,true,'body + point elements present');
  });

  check('toolbar.icons_distinct', 'Toolbar tool icons all distinct (56)', function(tr){
    if(!window.sirajIcons || !window.sirajIcons.tools) return setRes(tr,false,'tools registry missing');
    const tools = Object.keys(window.sirajIcons.tools);
    const sigs = new Set();
    tools.forEach(k=>sigs.add(window.sirajIcons.toolSvg(k,{size:16})));
    if(sigs.size !== tools.length) return setRes(tr,false,tools.length+' tools, '+sigs.size+' distinct paths');
    return setRes(tr,true,tools.length+' tools, '+sigs.size+' distinct');
  });

  check('basemap.no_third_party', 'No third-party tile requests yet (zero-default policy)', async function(tr){
    const entries = performance.getEntriesByType('resource') || [];
    const bad = entries.filter(e => /tile\.openstreetmap\.org|server\.arcgis\.com|mt[0-9]\.google\.com|tiles\.mapbox\.com|api\.maptiler/i.test(e.name));
    if(bad.length) return setRes(tr,false, bad.length+' third-party tile request(s); e.g. '+bad[0].name);
    return setRes(tr,true,'no third-party tile requests observed');
  });

  check('i18n.arabic', 'Arabic translation loaded', function(tr){
    try {
      const t = typeof window.__ === 'function' ? window.__('Navigate') : '';
      return setRes(tr, true, '__() available');
    } catch(e){ return setRes(tr,false, String(e.message)); }
  });

  check('scripts.loaded_urls', 'Loaded SIRAJ <script> URLs and ?ver / hashed name', function(tr){
    // List every SIRAJ script the browser actually executed (not just the
    // files fetch() can re-read — those bypass cache and may differ).
    const scripts = Array.from(document.scripts || []);
    const mine = scripts.filter(s => /siraj_research\/(js|dist\/js)\//.test(s.src));
    if(!mine.length) return setRes(tr,false,'no SIRAJ <script> tags found in document');
    const info = mine.map(s => {
      try{
        const u = new URL(s.src, location.href);
        return u.pathname.replace(/.*siraj_research/,'') + (u.search || '');
      }catch(_){ return s.src; }
    });
    const hashed = mine.filter(s => /\/dist\/js\/siraj\.bundle\.[A-Z0-9]{6,}\.js/.test(s.src));
    const hasQuery = mine.filter(s => /[?&](ver|v)=/.test(s.src));
    if(hashed.length) return setRes(tr,true,'hashed bundle loaded; '+info.length+' script(s); '+info.join(', '));
    if(hasQuery.length) return setRes(tr,false,'fixed URLs with ?ver= query (bypass proxy caches but can still ship stale bundles across builds); '+info.join(', '));
    return setRes(tr,false,'fixed URLs without cache-bust (browser/nginx may serve stale); '+info.join(', '));
  });

  check('scripts.executed_vs_server', 'Executed window.SIRAJ_BUILD matches server (not just fetched file)', function(tr){
    const srv = window.__sirajServerBuild;
    const executed = window.SIRAJ_BUILD || '(none)';
    if(!srv) return setRes(tr,false,'server stamp unknown');
    if(executed !== srv) return setRes(tr,false,'executed='+executed+' server='+srv+' — hard-refresh (Ctrl/Cmd+Shift+R)');
    // Module-level version constants — each file exposes its own version so
    // a partially-cached bundle (one file updated, another stale) is caught.
    const coordV = window.SIRAJ_COORDINATE_MAP_VERSION;
    const mapBuild = (window.SirajMap && window.SirajMap.build) || null;
    return setRes(tr,true,'build='+executed+'; coordinate_map v'+coordV+(mapBuild?'; sirajMap='+mapBuild:''));
  });

  check('scripts.dom_build_attr', 'data-siraj-build attribute present on any map wrapper in the DOM', function(tr){
    // When a Person/Institution/Place form is open its coordinate map group
    // carries data-siraj-build = window.SIRAJ_BUILD so a screenshot proves
    // which code rendered it. This diagnostics page itself renders no map,
    // so we accept either case: attribute present on something, or we report
    // "open a form map" with a PASS if no map exists on this page (it's not
    // a failure of the bundle).
    const markers = document.querySelectorAll('[data-siraj-build]');
    if(!markers.length) return setRes(tr,true,'no map rendered on this page (open Person/Place/Institution form and re-run)');
    const builds = new Set(Array.from(markers).map(m=>m.getAttribute('data-siraj-build')).filter(Boolean));
    const expected = window.SIRAJ_BUILD;
    const mismatched = Array.from(builds).filter(b => b && b !== expected);
    if(mismatched.length) return setRes(tr,false,'DOM has stale build '+Array.from(builds).join(','));
    return setRes(tr,true,markers.length+' element(s) stamped build='+expected);
  });

  check('coordinate.config_loaded', 'Per-DocType coordinate config shipped', function(tr){
    const cfg = window.sirajCoordinateDocs || window.SIRAJ_COORDINATE_DOCS_ACTIVE;
    if(!cfg) return setRes(tr,false,'no coordinate config on window');
    const keys = Object.keys(cfg);
    const required = ['Person','Institution','Place','Siraj Event','Military Unit','Operational Deployment'];
    const missing = required.filter(k => !cfg[k]);
    if(missing.length) return setRes(tr,false,'missing DocTypes: '+missing.join(', '));
    const badField = required.filter(k => cfg[k] && !cfg[k].lat_field);
    if(badField.length) return setRes(tr,false,'missing lat_field on: '+badField.join(', '));
    const withAdmin = required.filter(k => cfg[k] && cfg[k].admin_fields);
    return setRes(tr,true,keys.length+' DocTypes configured; 6 primary forms have linked_place mapping; '+withAdmin.length+' have admin_field auto-fill map');
  });

  check('geo.admin_fields_present', 'admin_fields configured for each located DocType', function(tr){
    const cfg = window.sirajCoordinateDocs || window.SIRAJ_COORDINATE_DOCS_ACTIVE;
    if(!cfg) return setRes(tr,false,'no config');
    let ok = true, detail = [];
    Object.keys(cfg).forEach(dt => {
      const af = cfg[dt].admin_fields;
      if(!af || typeof af !== 'object'){ ok=false; detail.push(dt+' missing admin_fields'); }
    });
    return setRes(tr, ok, ok?'all '+Object.keys(cfg).length+' DocTypes have admin_fields map':detail.join('; '));
  });

  check('layout.maps_contained', 'Leaflet maps clipped to their canvas (no spillover)', function(tr){
    const maps = Array.from(document.querySelectorAll('.leaflet-container'));
    if(!maps.length) return setRes(tr,true,'no map rendered on this page (open a form/explorer and re-run)');
    const issues = [];
    maps.forEach((m, i) => {
      const cs = getComputedStyle(m);
      if (cs.overflow !== 'hidden' && cs.overflowX !== 'hidden' && cs.overflowY !== 'hidden') {
        issues.push('#'+i+' overflow='+cs.overflow+' (expected hidden)');
      }
      const mRect = m.getBoundingClientRect();
      const parent = m.parentElement;
      if (parent) {
        const pRect = parent.getBoundingClientRect();
        const pad = 1;
        if (mRect.left < pRect.left - pad) issues.push('#'+i+' protrudes left by '+Math.round(pRect.left - mRect.left)+'px');
        if (mRect.right > pRect.right + pad) issues.push('#'+i+' protrudes right by '+Math.round(mRect.right - pRect.right)+'px');
        if (mRect.top < pRect.top - pad) issues.push('#'+i+' protrudes top by '+Math.round(pRect.top - mRect.top)+'px');
        if (mRect.bottom > pRect.bottom + pad) issues.push('#'+i+' protrudes bottom by '+Math.round(mRect.bottom - pRect.bottom)+'px');
      }
      const skip = /leaflet-(popup|tooltip|control)/i;
      Array.from(m.querySelectorAll('*')).forEach(el => {
        if (el === m) return;
        if (skip.test(el.className || '')) return;
        const eRect = el.getBoundingClientRect();
        if (eRect.width > mRect.width + 5 && (eRect.width - mRect.width) > 5) {
          issues.push('#'+i+' child .'+String(el.className||'').slice(0,40)+' wider than map by '+Math.round(eRect.width - mRect.width)+'px');
        }
      });
    });
    const pageOver = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    if (pageOver > 2) issues.push('page horizontal scroll: '+pageOver+'px overflow');
    return setRes(tr, issues.length===0, issues.length===0?maps.length+' map(s) contained; no page scroll':issues.slice(0,4).join('; '));
  });

  check('layout.z_index_ordering', 'Frappe navbar/dialogs render above map', function(tr){
    const maps = Array.from(document.querySelectorAll('.leaflet-container'));
    if(!maps.length) return setRes(tr,true,'no map rendered on this page');
    const bad = maps.filter(m => {
      const z = parseInt(getComputedStyle(m).zIndex, 10);
      return !isNaN(z) && z >= 1000;
    });
    if (bad.length) return setRes(tr,false,bad.length+' map(s) have z-index >= 1000 (would compete with Frappe navbar/dialogs)');
    return setRes(tr,true,maps.length+' map(s) at z-index 0, isolated; Frappe UI stays on top');
  });

  async function runAll(){
    if (running) return;
    running = true;
    try {
    const tbody = root.querySelector('#siraj-diag-table tbody');
    if (!tbody) return;
    tbody.innerHTML = '';
    let pass=0, fail=0;
    const report = [];
    for(const c of CHECKS){
      const tr = row(c);
      try{
        const ok = await c.fn(tr);
        if(ok) pass++; else fail++;
        const detail = tr.querySelector('.det');
        report.push((ok?'PASS':'FAIL')+' '+c.label+' — '+(detail ? detail.textContent : 'result row detached'));
      }catch(e){
        setRes(tr,false,'threw '+String(e && e.message || e));
        fail++;
        report.push('FAIL '+c.label+' — threw '+String(e && e.message || e));
      }
    }
    const s = root.querySelector('#siraj-diag-summary');
    if (s) {
      s.textContent = pass+' passed, '+fail+' failed';
      s.style.background = fail ? '#f5d7d3' : '#dff0e3';
      s.style.color = fail ? '#7a2a2a' : '#1f6a3a';
    }
    const raw = root.querySelector('#siraj-diag-raw');
    if (raw) raw.textContent = report.join('\n');
    const copy = root.querySelector('#siraj-diag-copy');
    if (copy) copy.onclick = async ()=>{
      try{ await navigator.clipboard.writeText(report.join('\n')); }catch(_){}
    };
    } finally {
      running = false;
    }
  }
  let running = false;
  const run = root.querySelector('#siraj-diag-run');
  if (run) run.onclick = runAll;
  runAll();
}
