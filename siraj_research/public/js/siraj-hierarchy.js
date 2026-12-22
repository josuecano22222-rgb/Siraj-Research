/* Universal administrative-hierarchy client.
 *
 * One implementation backs Desk forms (Person, Institution, Place, events,
 * units, deployments), the Siraj Explorer map, and manual coordinate fields.
 * The bench resolves points from its own data and creates/reuses hierarchy
 * records; if it does not answer, the package in the browser does (siraj-geo.js).
 * Missing levels are shown as gaps, never invented. Only the button in the panel
 * asks the geocoder of Geo Settings, after the local answer is on the screen.
 */
(() => {
  'use strict';
  const t = s => (typeof __ === 'function' ? __(s) : s);
  // The active Desk locale, so labels follow the user's language instead of
  // hard-prioritising one side of the bilingual payloads.
  const uiLang = () => (typeof frappe !== 'undefined' && frappe && frappe.boot && frappe.boot.lang) || 'en';
  // Arabic level labels mirroring the server's geo_hierarchy_ui.LEVEL_META;
  // the offline worker payload carries no level labels of its own.
  const LEVEL_LABELS_AR = {
    country: 'الدولة', governorate: 'المحافظة', district: 'المنطقة',
    municipality: 'البلدية', village: 'القرية', community: 'المجتمع',
  };
  const CHAIN = ['country', 'governorate', 'district', 'municipality', 'village', 'community'];
  // Codes are for machines and logs; the panel is read by researchers. A code
  // with no entry falls back to the old underscore-to-space rendering.
  const WARNING_TEXT = {
    no_active_dataset: t('No boundary dataset is active: only the first level below the country can be found.'),
    empty_dataset: t('The active boundary dataset has no polygons, so only the country could be resolved.'),
    country_from_natural_earth: t('Country taken from the bundled 1:110m world map — approximate near borders.'),
    world_pack_fallback: t('Taken from the world boundaries, which end at the first level below the country.'),
    world_pack_error: t('The world boundaries could not be read. See the Error Log.'),
    nearest_country: t('No country contains this point. This is the nearest one.'),
    far_from_boundary_polygon: t('This point is far from every boundary polygon.'),
    missing_geometry_lib: t('The server lacks the library shapely, so it cannot use the boundaries.'),
    coverage_hole_fallback: t('No boundary polygon here; filled from the nearest gazetteer place or governorate bounds.'),
    over_water_or_no_data: t('No boundary polygon at this point.'),
    near_boundary: t('This point is close to a boundary.'),
    boundary_ambiguity: t('This point is near a boundary; values may be inaccurate.'),
    no_index: t('The offline index is empty on this browser.'),
    outside_package: t('The boundaries in this browser do not cover this point.'),
    unresolved: t('Neither the server nor the offline index could resolve this point.'),
    online_fallback_failed: t('The geocoder did not answer. This is the local result.'),
    online_fallback_skipped: t('The geocoder was not asked for this point: too many at once.'),
    online_no_result: t('The geocoder knows nothing more about this point.'),
    slow_server: t('The server has not answered yet. The browser answers meanwhile.'),
    invalid_coordinates: t('Those coordinates are not valid.'),
    zero_pair: t('Latitude and longitude are both zero — an unset value, not a location.'),
  };
  const cache = new Map();
  const inflight = new Map();
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  function key(lat, lon, createMissing, useOnline, countryCode) {
    return [Number(lat).toFixed(5), Number(lon).toFixed(5), !!createMissing, !!useOnline, countryCode || ''].join('|');
  }

  async function fromWorker(lat, lon, countryCode) {
    if (!window.SirajGeo || !window.SirajGeo.resolve) return null;
    try { return await window.SirajGeo.resolve(lat, lon, { countryCode }); } catch (_) { return null; }
  }

  // Convert an offline resolver payload to the same shape as hierarchy_for_point.
  function normaliseOffline(raw, lat, lon, countryCode) {
    // Determine which chain levels to include based on country config.
    let applicableChain = CHAIN;
    if (countryCode && window.sirajCountryAdmin && window.sirajCountryAdmin.getCountryLevels) {
      applicableChain = window.sirajCountryAdmin.getCountryLevels(countryCode);
      // Always ensure country is first.
      if (!applicableChain.includes('country')) applicableChain = ['country', ...applicableChain];
    }
    const levels = applicableChain.map((field, level) => {
      const node = raw && raw.admin_chain && raw.admin_chain[field];
      const label = node && (node.name_ar || node.name_en);
      // The offline package carries the real DocType name when a hierarchy
      // row already exists. Only that value is safe to write into a Link
      // field; otherwise we display the label but leave the Link empty.
      const linkedName = node && node.linked_name ? node.linked_name : null;
      return {
        level, field,
        doctype: field === 'country' ? 'Country' : field[0].toUpperCase() + field.slice(1),
        label: field[0].toUpperCase() + field.slice(1),
        label_ar: LEVEL_LABELS_AR[field] || field,
        name: linkedName,
        label_en: node && node.name_en ? node.name_en : null,
        label_ar_value: node && node.name_ar ? node.name_ar : null,
        code: node && node.pcode ? node.pcode : null,
        confidence: 'medium',
        source: 'offline-worker',
        status: linkedName ? 'linked' : (label ? 'resolved' : 'gap'),
      };
    });
    const place = raw && raw.nearest_place;
    const result = {
      lat, lon, levels,
      by_field: Object.fromEntries(levels.map(r => [r.field, r])),
      gaps: levels.filter(r => r.status === 'gap'),
      nearest_place: place || null,
      nearest_place_name: place && (place.name_ar || place.name_en) || null,
      warnings: (raw && raw.warnings) || [],
      provenance: ['offline-worker'],
      ambiguous: !!(raw && raw.ambiguous),
      on_land: !!(raw && raw.on_land),
      source: 'offline',
      resolved_count: levels.filter(r => r.status !== 'gap').length,
      deepest_level: Math.max(-1, ...levels.filter(r => r.status !== 'gap').map(r => r.level)),
    };
    result.text_en = formatChain(result, 'en');
    result.text_ar = formatChain(result, 'ar');
    return result;
  }

  function formatChain(result, lang) {
    return (result.levels || []).map(r => (
      (lang === 'ar' ? (r.label_ar_value || r.label_ar) : (r.label_en || r.label)) || '—'
    )).join(' › ');
  }

  // Level caption (الدولة / Country) — picked by locale, not by field order.
  function levelLabel(row, lang) {
    const l = lang || uiLang();
    return (l === 'ar' ? (row.label_ar || row.label) : row.label) || '';
  }

  // Level value (the linked record's name) — Arabic names win in an Arabic
  // locale, English everywhere else, code only as a last resort.
  function levelValue(row, lang) {
    const l = lang || uiLang();
    const value = l === 'ar'
      ? (row.label_ar_value || row.label_en || row.code)
      : (row.label_en || row.label_ar_value || row.code);
    return value || '—';
  }

  async function fromServer(lat, lon, createMissing, useOnline, countryCode) {
    try {
      const result = await window.SirajServer.ask('siraj_research.geo_hierarchy_ui.hierarchy_for_point', {
        latitude: Number(lat), longitude: Number(lon),
        create_missing: createMissing ? 1 : 0, use_online: useOnline ? 1 : 0, country_code: countryCode,
      }, { post: true, seconds: useOnline ? 15 : 8 });
      return result && !result.error ? result : null;
    } catch (_) { return null; }
  }

  async function resolve(lat, lon, opts = {}) {
    const createMissing = opts.createMissing !== false;
    const useOnline = !!opts.useOnline;
    const countryCode = opts.countryCode || null;
    const k = key(lat, lon, createMissing, useOnline, countryCode);
    if (opts.force) cache.delete(k);
    if (cache.has(k)) return cache.get(k);
    if (inflight.has(k)) return inflight.get(k);
    const job = (async () => {
      const result = await fromServer(lat, lon, createMissing, useOnline, countryCode);
      if (result) {
        // Only this one is kept: the others are true for as long as the outage lasts.
        if (!useOnline) cache.set(k, result);
        return result;
      }
      const offline = await fromWorker(lat, lon, countryCode);
      return offline ? normaliseOffline(offline, lat, lon, countryCode) : {
        lat, lon, levels: [], by_field: {}, gaps: [], warnings: ['unresolved'],
        source: 'none', resolved_count: 0, deepest_level: -1, text_en: '', text_ar: '',
      };
    })();
    inflight.set(k, job);
    try { return await job; } finally { inflight.delete(k); }
  }

  // Levels are missing and the site has a geocoder: say so, and leave it to the user.
  function renderOffer($box, online, askOnline) {
    const $offer = $('<div class="siraj-hierarchy-online"></div>').appendTo($box);
    if (online.state === 'unavailable') {
      $offer.text(`${online.provider}: ${online.text}`);
      return;
    }
    const $button = $('<button type="button" class="btn btn-default btn-xs"></button>')
      .text(__('Ask {0} for more', [online.provider])).appendTo($offer);
    if (online.state === 'stored') $('<span></span>').text(t('The answer is on this server already.')).appendTo($offer);
    $button.on('click', () => {
      $button.prop('disabled', true).text(__('Asking {0}…', [online.provider]));
      askOnline();
    });
  }

  function render(target, result, opts = {}) {
    if (!target) return;
    try {
    const $box = target.jquery ? target : $(target);
    $box.empty().addClass('siraj-hierarchy').attr('data-hierarchy-build', window.SIRAJ_BUILD || '');
    const levels = result.levels || [];
    const head = $('<div class="siraj-hierarchy-head"></div>').appendTo($box);
    $('<strong></strong>').text(t('Administrative hierarchy')).appendTo(head);
    if (result.source === 'offline') {
      $('<span class="label label-warning"></span>').text(t('offline')).appendTo(head);
    } else if (result.source === 'online') {
      $('<span class="label label-warning"></span>').text(t('with online data')).appendTo(head);
    }
    const actions = $('<span class="siraj-hierarchy-actions"></span>').appendTo(head);
    $('<button type="button" class="btn btn-default btn-xs"></button>')
      .text(t('Copy')).on('click', () => {
        const text = uiLang() === 'ar'
          ? (result.text_ar || formatChain(result, 'ar'))
          : (result.text_en || formatChain(result, 'en'));
        if (navigator.clipboard) navigator.clipboard.writeText(text);
      }).appendTo(actions);
    if (opts.refresh) {
      $('<button type="button" class="btn btn-default btn-xs"></button>')
        .text(t('Refresh')).on('click', opts.refresh).appendTo(actions);
    }

    const chain = $('<div class="siraj-hierarchy-chain"></div>').appendTo($box);
    levels.forEach(row => {
      const $level = $('<div class="siraj-level"></div>')
        .addClass(row.status === 'gap' ? 'is-gap' : '')
        .addClass(row.confidence === 'medium' ? 'is-online' : '')
        .attr('data-field', row.field || '');
      $('<span class="siraj-level-label"></span>')
        .text(levelLabel(row)).appendTo($level);
      const label = levelValue(row);
      if (row.doctype && row.name) {
        $('<a class="siraj-level-value" href="#"></a>').text(label)
          .attr('title', `${row.doctype}: ${row.name}`)
          .on('click', ev => {
            ev.preventDefault();
            frappe.set_route('Form', row.doctype, row.name);
          }).appendTo($level);
      } else {
        $('<span class="siraj-level-value"></span>').text(label).appendTo($level);
      }
      if (row.code) $('<span class="siraj-level-code"></span>').text(row.code).appendTo($level);
      chain.append($level);
    });
    if (result.nearest_place_name) {
      $('<div class="siraj-hierarchy-summary"></div>')
        .text(`${t('Nearest place')}: ${result.nearest_place_name}`).appendTo($box);
    }
    if ((result.warnings || []).length) {
      $('<div class="siraj-hierarchy-warnings"></div>')
        .text(result.warnings
          .map(w => t(WARNING_TEXT[w] || String(w).replace(/_/g, ' ')))
          .filter((v, i, all) => all.indexOf(v) === i)
          .join(' · '))
        .appendTo($box);
    }
    if (result.online && opts.askOnline) renderOffer($box, result.online, opts.askOnline);
    return $box;
    } catch (err) {
      console.warn('[SIRAJ hierarchy] render failed:', err && err.message);
      return target && target.jquery ? target : $(target);
    }
  }

  // The latest question of each panel: a slow answer must not replace a newer one.
  const questions = new WeakMap();

  // After this time the user sees what the browser knows, until the bench answers.
  const SLOW_MS = 1500;

  /** Resolve a point and show it. The answer, also a later one, goes to opts.apply. */
  async function show(target, lat, lon, opts = {}) {
    const question = {};
    const current = () => questions.get(target[0]) === question;
    questions.set(target[0], question);
    let answered = false;
    const meanwhile = opts.useOnline ? null : setTimeout(async () => {
      const offline = await fromWorker(lat, lon, opts.countryCode || null);
      if (!offline || answered || !current()) return;
      const result = normaliseOffline(offline, lat, lon, opts.countryCode || null);
      render(target, { ...result, warnings: [...result.warnings, 'slow_server'] });
    }, SLOW_MS);
    const result = await resolve(lat, lon, opts);
    answered = true;
    clearTimeout(meanwhile);
    if (!current()) return null;
    render(target, result, {
      refresh: () => show(target, lat, lon, { ...opts, useOnline: false, force: true }),
      askOnline: () => show(target, lat, lon, { ...opts, useOnline: true }),
    });
    if (opts.apply) opts.apply(result);
    return result;
  }

  // Desk form integration: one panel per [frm, lat field, lon field].
  const formPanels = new WeakMap();
  async function refreshForm(frm, cfg, lat, lon, opts = {}) {
    if (!frm || !cfg || lat == null || lon == null) return null;
    const latField = frm.fields_dict && frm.fields_dict[cfg.lat_field];
    const lonField = frm.fields_dict && frm.fields_dict[cfg.lon_field];
    if (!latField || !lonField) return null;
    let panel = formPanels.get(frm);
    if (!panel || panel.attr('data-fields') !== `${cfg.lat_field}:${cfg.lon_field}`) {
      const $section = lonField.$wrapper.closest('.form-section').find('.section-body').first();
      panel = $('<div class="siraj-form-hierarchy"></div>')
        .attr('data-fields', `${cfg.lat_field}:${cfg.lon_field}`);
      if ($section.length) $section.append(panel);
      else lonField.$wrapper.after(panel);
      formPanels.set(frm, panel);
    }
    return show(panel, lat, lon, opts);
  }

  function showPoint(latlng, opts = {}) {
    const dlg = new frappe.ui.Dialog({
      title: t('Administrative hierarchy at this point'),
      fields: [{ fieldtype: 'HTML', fieldname: 'hierarchy' }],
      primary_action_label: t('Close'),
      primary_action: () => dlg.hide(),
    });
    const body = $(dlg.fields_dict.hierarchy.$wrapper).find('.like-disabled-input');
    const target = body.length ? body : $(dlg.body);
    target.html('<div class="siraj-hierarchy-loading">' + t('Resolving hierarchy…') + '</div>');
    dlg.show();
    show(target, Number(latlng.lat), Number(latlng.lng), opts);
    return dlg;
  }

  function showCoordinateDialog() {
    const dlg = new frappe.ui.Dialog({
      title: t('Resolve coordinates to hierarchy'),
      fields: [
        { fieldname: 'latitude', label: t('Latitude'), fieldtype: 'Float', reqd: 1,
          description: t('Accepts eastern-Arabic digits and decimal notation.') },
        { fieldname: 'longitude', label: t('Longitude'), fieldtype: 'Float', reqd: 1 },
        { fieldname: 'hierarchy', fieldtype: 'HTML' },
      ],
      primary_action_label: t('Resolve'),
      primary_action: values => {
        const lat = Number(values.latitude), lon = Number(values.longitude);
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
        const target = $(dlg.fields_dict.hierarchy.$wrapper).find('.like-disabled-input');
        show(target.length ? target : $(dlg.body), lat, lon, { force: true });
      },
    });
    dlg.show();
    return dlg;
  }

  const api = {
    resolve, render, formatChain, refreshForm, showPoint, showCoordinateDialog,
    uiLang, levelLabel, levelValue, normaliseOffline,
    clearCache: () => cache.clear(),
  };
  if (typeof window !== 'undefined') window.SirajHierarchy = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
