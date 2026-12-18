/* SIRAJ country-driven field visibility.
 *
 * When a country is selected on a SIRAJ form, this module shows the
 * administrative levels that country actually has and hides the ones it
 * does not — and it hides *only* those.  Everything else on the form,
 * including every field that already holds a value, stays visible.
 *
 * The rules below are deliberately conservative because a form that hides
 * too much is indistinguishable from a form that is broken:
 *
 *   1. A field is hidden only when the selected country is *configured*
 *      (has an entry in the server's COUNTRY_ADMIN_CONFIG) and that
 *      country's chain does not contain the field's level.
 *   2. An unknown or unconfigured country hides nothing.  Knowledge of a
 *      country's administrative structure is opt-in data; its absence is
 *      not evidence that the fields should go away.
 *   3. A field that already holds a value is never hidden.  Hiding data
 *      makes it invisible to the user who needs to correct it.
 *   4. Layout fields (Section / Column / Tab Break) are never touched, and
 *      `country` and the always-visible fields are never hidden — so the
 *      Location section can never become empty and therefore can never be
 *      collapsed by Frappe's own layout refresh (layout.js refresh_sections
 *      adds `.empty-section` to sections with no visible control, and
 *      Tab.refresh() hides a tab whose sections are all empty).
 *   5. Nothing is written when nothing changes: `set_df_property` triggers a
 *      full layout refresh per call, so an idempotent pass keeps the form
 *      still and the section/tab collapse cascade from ever starting.
 *
 * The authoritative config comes from the server boot payload
 * (window.sirajCountryAdmin), injected by record_icons.boot_session().
 */
(() => {
	'use strict';

	const t = s => (typeof __ === 'function' ? __(s) : s);

	// Fields that are always visible regardless of country (coordinate,
	// provenance, and special fields). `country` itself is the anchor of the
	// section: hiding it is what turns "some fields" into "the whole form".
	const ALWAYS_VISIBLE = new Set([
		'country',
		'latitude', 'longitude', 'geo_point',
		'geocoding_method', 'geometry_source',
		'coordinate_origin_confirmed', 'geo_uncertainty_m',
		'place_name', 'location',
	]);

	// Fieldtypes that own other fields. Hiding one of these hides a whole
	// block, so they are never candidates for visibility control.
	const LAYOUT_FIELDTYPES = new Set(['Section Break', 'Column Break', 'Tab Break']);

	// Original labels per form, so a label can be restored when the country
	// is cleared or changed to a country without that level.
	const originalLabels = new WeakMap();

	/**
	 * Get the set of level IDs configured for a country code.
	 * Returns null when the country-admin module is not loaded.
	 */
	function getConfiguredLevelIds(countryCode) {
		if (!window.sirajCountryAdmin || !window.sirajCountryAdmin.getCountryLevels) {
			return null;
		}
		return new Set(window.sirajCountryAdmin.getCountryLevels(countryCode));
	}

	/**
	 * True when the country declares its own administrative structure.
	 * Unknown / unconfigured countries return false, and the form then
	 * keeps every field visible.
	 */
	function isConfiguredCountry(countryCode) {
		if (!countryCode || !window.sirajCountryAdmin) return false;
		const admin = window.sirajCountryAdmin;
		if (typeof admin.isCountryConfigured === 'function') {
			return Boolean(admin.isCountryConfigured(countryCode));
		}
		// Older boot payloads: a country is configured iff its config carries
		// more than the country level.
		return (admin.getCountryLevels(countryCode) || ['country']).length > 1;
	}

	/**
	 * Get the country-specific label for a level ID.
	 * Falls back to the default Frappe field label when unavailable.
	 */
	function getLevelLabel(countryCode, levelId, defaultLabel) {
		if (!window.sirajCountryAdmin || !window.sirajCountryAdmin.getLevelLabels) {
			return defaultLabel;
		}
		const labels = window.sirajCountryAdmin.getLevelLabels(countryCode) || {};
		const label = labels[levelId];
		if (!label) return defaultLabel;
		const lang = (typeof frappe !== 'undefined' && frappe && frappe.boot && frappe.boot.lang) || 'en';
		return (lang === 'ar' ? (label.ar || label.en) : (label.en || label.ar)) || defaultLabel;
	}

	/**
	 * Detect the ISO country code from the form's country field.
	 * Returns null when no country is selected, '' when the name cannot be
	 * identified (both mean "apply no country-specific hiding").
	 */
	function detectCountryCode(frm) {
		if (!frm || !frm.fields_dict || !frm.fields_dict['country']) return null;
		const doc = frm.doc || {};
		const name = String(doc['country'] || '').trim();
		if (!name) return null;
		if (window.sirajCountryAdmin && window.sirajCountryAdmin.normalizeCountryCode) {
			return window.sirajCountryAdmin.normalizeCountryCode(name) || '';
		}
		return '';
	}

	/** Return the form control for a fieldname, or null. */
	function controlFor(frm, fieldname) {
		if (!frm || !frm.fields_dict || !fieldname) return null;
		const control = frm.fields_dict[fieldname];
		if (!control || !control.df) return null;
		return control;
	}

	/** True when the doc holds a non-empty value for the field. */
	function hasValue(frm, fieldname) {
		const value = frm && frm.doc ? frm.doc[fieldname] : undefined;
		if (value === undefined || value === null) return false;
		if (typeof value === 'string') return value.trim() !== '';
		return true;
	}

	/**
	 * Set `hidden` only when it actually changes. Every `set_df_property`
	 * call re-renders the field and re-runs the layout's section/tab
	 * visibility pass, so writing no-op values on every refresh is what
	 * makes a form flicker — or collapse.
	 */
	function setHidden(frm, fieldname, df, hidden, changed) {
		const current = df.hidden ? 1 : 0;
		if (current === hidden) return false;
		frm.set_df_property(fieldname, 'hidden', hidden);
		df.hidden = hidden;
		(hidden ? changed.hidden : changed.shown).push(fieldname);
		return true;
	}

	/** Apply (or restore) a field label, remembering the original one. */
	function setLabel(frm, fieldname, df, label, changed) {
		let store = originalLabels.get(frm);
		if (!store) {
			store = {};
			originalLabels.set(frm, store);
		}
		if (!Object.prototype.hasOwnProperty.call(store, fieldname)) {
			store[fieldname] = df.label;
		}
		const target = label || store[fieldname];
		if (!target || df.label === target) return false;
		frm.set_df_property(fieldname, 'label', target);
		df.label = target;
		changed.labelled.push(fieldname);
		return true;
	}

	/**
	 * Apply country-driven visibility to all admin fields on the form.
	 *
	 * Returns a summary of what happened:
	 *   { country, code, configured, hidden: [...], shown: [...], labelled: [...] }
	 * `hidden`/`shown`/`labelled` list only the fields actually changed, so a
	 * second call on an unchanged form returns three empty arrays.
	 */
	function applyCountryVisibility(frm, cfg) {
		const changed = { hidden: [], shown: [], labelled: [] };
		const adminFields = cfg && cfg.admin_fields;
		if (!frm || !frm.fields_dict || !frm.doc || !adminFields) {
			return Object.assign(changed, { country: null, code: null, configured: false });
		}

		const countryName = String(frm.doc['country'] || '').trim();
		const countryCode = detectCountryCode(frm);
		const configured = Boolean(countryCode) && isConfiguredCountry(countryCode);
		let configuredLevels = null;
		if (configured) {
			configuredLevels = getConfiguredLevelIds(countryCode);
			// The country-admin module is missing: leave the form alone rather
			// than guessing what to hide.
			if (!configuredLevels) {
				return Object.assign(changed, { country: countryName, code: countryCode, configured: false });
			}
		}

		Object.entries(adminFields).forEach(([chainKey, fieldname]) => {
			const control = controlFor(frm, fieldname);
			if (!control) return;
			const df = control.df;
			if (df.fieldtype && LAYOUT_FIELDTYPES.has(df.fieldtype)) return;

			const isAlways = ALWAYS_VISIBLE.has(fieldname) || chainKey === 'country';
			const applicable = configured && configuredLevels.has(chainKey);

			// Rule 1–3: hide only levels the country declares it does not
			// have, and never hide a field that carries data.
			let hidden = 0;
			if (!isAlways && configured && !applicable && !hasValue(frm, fieldname)) {
				hidden = 1;
			}
			setHidden(frm, fieldname, df, hidden, changed);

			// Labels follow the country's terminology; an unconfigured or
			// unknown country restores the DocType's own labels.
			const label = !isAlways && applicable
				? getLevelLabel(countryCode, chainKey, null)
				: null;
			setLabel(frm, fieldname, df, label, changed);
		});

		return Object.assign(changed, {
			country: countryName,
			code: countryCode,
			configured,
		});
	}

	/**
	 * Restore every admin field touched by this module to visible with the
	 * DocType's own label. Used when a form is re-opened for a different
	 * country and by tests; the same code path as "no country selected".
	 */
	function restoreDefaults(frm, cfg) {
		const doc = frm && frm.doc ? frm.doc : null;
		if (!doc) return null;
		const saved = doc['country'];
		doc['country'] = '';
		try {
			return applyCountryVisibility(frm, cfg);
		} finally {
			doc['country'] = saved;
		}
	}

	/**
	 * Get the coordinate config for a doctype, merging boot data with
	 * the standard fallback.
	 */
	function getConfig(doctype) {
		const fromBoot = (window.sirajCoordinateDocs && window.sirajCoordinateDocs[doctype]) || {};
		const standardAdminFields = {
			country: 'country', governorate: 'governorate', district: 'district',
			municipality: 'municipality', village: 'village', community: 'community',
			place_name: 'place_name',
		};
		return Object.assign({
			lat_field: 'latitude',
			lon_field: 'longitude',
			map_field: 'geo_point',
			origin_confirmed_field: 'coordinate_origin_confirmed',
			uncertainty_field: 'geo_uncertainty_m',
			admin_fields: standardAdminFields,
		}, fromBoot);
	}

	/**
	 * True when the form has administrative fields to manage. A form whose
	 * only administrative field is `country` (standard Frappe DocTypes such
	 * as Contact or Lead) is left completely alone.
	 */
	function hasAdminFields(frm, cfg) {
		const adminFields = (cfg && cfg.admin_fields) || {};
		return Object.entries(adminFields).some(([chainKey, fieldname]) => {
			if (chainKey === 'country' || !fieldname) return false;
			if (ALWAYS_VISIBLE.has(fieldname)) return false;
			return Boolean(controlFor(frm, fieldname));
		});
	}

	/**
	 * Refresh visibility for a specific form. Called on form-refresh
	 * and after the country field changes.
	 */
	function refreshVisibility(frm) {
		if (!frm || !frm.doctype) return null;
		const cfg = getConfig(frm.doctype);
		if (!cfg.admin_fields) return null;
		if (!hasAdminFields(frm, cfg)) return null;
		return applyCountryVisibility(frm, cfg);
	}

	// Track registered doctypes to avoid duplicate handlers.
	const registered = new Set();

	function register(doctype) {
		if (!frappe.ui.form || !frappe.ui.form.on) return;
		if (registered.has(doctype)) return;
		registered.add(doctype);

		frappe.ui.form.on(doctype, {
			// On form load: apply visibility for the current country.
			refresh(frm) {
				setTimeout(() => refreshVisibility(frm), 0);
			},
			// On country change: update visibility immediately.
			country(frm) {
				refreshVisibility(frm);
			},
		});
	}

	function boot() {
		// Register the 12 coordinate DocTypes.
		const docs = window.sirajCoordinateDocs || {};
		Object.keys(docs).forEach(dt => register(dt));

		// Fallback for DocTypes added as Custom DocTypes or renamed after the
		// bundle loaded. Only forms that actually carry SIRAJ administrative
		// fields are touched (see hasAdminFields), so standard Frappe forms
		// with a lone `country` field are never affected.
		$(document).on('form-refresh.sirajCountryVisibility', (_event, frm) => {
			if (!frm || !frm.doctype || !frm.fields_dict) return;
			if (!frm.fields_dict['country']) return;
			const cfg = getConfig(frm.doctype);
			if (!cfg.admin_fields) return;
			if (!hasAdminFields(frm, cfg)) return;
			setTimeout(() => refreshVisibility(frm), 0);
		});
	}

	window.SirajCountryVisibility = {
		applyCountryVisibility,
		refreshVisibility,
		restoreDefaults,
		detectCountryCode,
		getConfiguredLevelIds,
		isConfiguredCountry,
		getLevelLabel,
		getConfig,
		hasAdminFields,
		_internals: { ALWAYS_VISIBLE, LAYOUT_FIELDTYPES },
	};

	if (typeof document !== 'undefined' && document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', boot, { once: true });
	} else {
		boot();
	}
})();
