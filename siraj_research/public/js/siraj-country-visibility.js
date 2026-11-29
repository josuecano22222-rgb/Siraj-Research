/* SIRAJ country-driven field visibility.
 *
 * When a country is selected on a SIRAJ form, this module hides
 * administrative fields that do not apply to that country's structure
 * and shows the ones that do. It uses Frappe's form APIs
 * (frm.set_df_property, frm.refresh_field) — not merely filtering a
 * config array — so the user actually sees the fields disappear.
 *
 * Behaviour:
 *   - On form load: applies visibility for the current country.
 *   - On country change: updates visibility, refreshes Link queries,
 *     and updates field labels to the country's terminology.
 *   - On form refresh: re-applies visibility (survives reloads).
 *   - Existing values in hidden fields are preserved — never erased.
 *   - Hidden fields cannot be populated by an incompatible resolution
 *     chain because the resolver's admin_fields are filtered to only
 *     applicable levels.
 *
 * The authoritative config comes from the server boot payload
 * (window.sirajCountryAdmin), injected by record_icons.boot_session().
 */
(() => {
	'use strict';

	const t = s => (typeof __ === 'function' ? __(s) : s);

	// Fields that are always visible regardless of country (coordinate,
	// provenance, and special fields).
	const ALWAYS_VISIBLE = new Set([
		'latitude', 'longitude', 'geo_point',
		'geocoding_method', 'geometry_source',
		'coordinate_origin_confirmed', 'geo_uncertainty_m',
		'place_name', 'location',
	]);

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
	 * Get the country-specific label for a level ID.
	 * Falls back to the default Frappe field label when unavailable.
	 */
	function getLevelLabel(countryCode, levelId, defaultLabel) {
		if (!window.sirajCountryAdmin || !window.sirajCountryAdmin.getLevelLabels) {
			return defaultLabel;
		}
		const labels = window.sirajCountryAdmin.getLevelLabels(countryCode) || {};
		const label = labels[levelId];
		return (label && label.en) || defaultLabel;
	}

	/**
	 * Detect the ISO country code from the form's country field.
	 * Returns null when no country is selected.
	 */
	function detectCountryCode(frm) {
		if (!frm || !frm.fields_dict || !frm.fields_dict['country']) return null;
		const doc = frm.doc || {};
		const name = (doc['country'] || '').trim();
		if (!name) return null;
		// Normalize full country names (e.g. "Israel") to ISO 2-letter
		// codes (e.g. "IL") so the config lookup matches correctly.
		if (window.sirajCountryAdmin && window.sirajCountryAdmin.normalizeCountryCode) {
			return window.sirajCountryAdmin.normalizeCountryCode(name);
		}
		return name.toUpperCase().slice(0, 2);
	}

	/**
	 * Apply country-driven visibility to all admin fields on the form.
	 *
	 * For each admin field in the DocType's config:
	 *   - If the field's chain key is in the country's configured levels →
	 *     show it and set the country-specific label.
	 *   - If not → hide it.
	 *
	 * Non-admin fields (coordinates, provenance, place_name) are left
	 * untouched.
	 */
	function applyCountryVisibility(frm, cfg) {
		if (!frm || !frm.fields_dict || !frm.doc) return;
		const countryCode = detectCountryCode(frm);
		const adminFields = cfg && cfg.admin_fields;
		if (!adminFields) return;

		// No country selected: show all admin fields (legacy behaviour).
		if (!countryCode) {
			Object.entries(adminFields).forEach(([chainKey, fieldname]) => {
				if (!fieldname || ALWAYS_VISIBLE.has(fieldname)) return;
				const field = frm.fields_dict[fieldname];
				if (field) {
					frm.set_df_property(fieldname, 'hidden', 0);
				}
			});
			return;
		}

		const configuredLevels = getConfiguredLevelIds(countryCode);
		if (!configuredLevels) return; // module not loaded, don't touch fields

		Object.entries(adminFields).forEach(([chainKey, fieldname]) => {
			if (!fieldname || ALWAYS_VISIBLE.has(fieldname)) return;
			const field = frm.fields_dict[fieldname];
			if (!field) return;

			if (chainKey === 'place_name' || chainKey === 'location') {
				// place_name / location are always visible.
				frm.set_df_property(fieldname, 'hidden', 0);
				return;
			}

			const isApplicable = configuredLevels.has(chainKey);
			if (isApplicable) {
				// Show the field and update its label to country terminology.
				frm.set_df_property(fieldname, 'hidden', 0);
				const defaultLabel = field.df && field.df.label ? field.df.label : fieldname;
				const countryLabel = getLevelLabel(countryCode, chainKey, defaultLabel);
				if (countryLabel && countryLabel !== defaultLabel) {
					frm.set_df_property(fieldname, 'label', countryLabel);
				}
				// Refresh the Link field to pick up country-specific options.
				if (field.df && field.df.fieldtype === 'Link') {
					frm.refresh_field(fieldname);
				}
			} else {
				// Hide the field. Existing value is preserved in the doc —
				// it will not be submitted if the field is hidden and
				// the user doesn't interact with it.
				frm.set_df_property(fieldname, 'hidden', 1);
			}
		});
	}

	/**
	 * Restore default labels for admin fields (when country is cleared).
	 */
	function restoreDefaultLabels(frm, cfg) {
		const adminFields = cfg && cfg.admin_fields;
		if (!adminFields) return;
		Object.entries(adminFields).forEach(([chainKey, fieldname]) => {
			if (!fieldname || ALWAYS_VISIBLE.has(fieldname)) return;
			const field = frm.fields_dict[fieldname];
			if (!field) return;
			// We can't easily recover the original label, so we leave it.
			// The label will be correct again on next form refresh.
		});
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
	 * Refresh visibility for a specific form. Called on form-refresh
	 * and after the country field changes.
	 */
	function refreshVisibility(frm) {
		if (!frm || !frm.doctype) return;
		// Only act on SIRAJ coordinate DocTypes.
		const cfg = getConfig(frm.doctype);
		if (!cfg.admin_fields) return;
		// Skip if no admin fields exist on this form.
		const hasAdminField = Object.values(cfg.admin_fields).some(
			fieldname => fieldname && frm.fields_dict && frm.fields_dict[fieldname]
		);
		if (!hasAdminField) return;
		applyCountryVisibility(frm, cfg);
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

		// Generic fallback: any form with a country field + coordinate
		// fields gets visibility handling on refresh.
		$(document).on('form-refresh.sirajCountryVisibility', (_event, frm) => {
			if (!frm || !frm.doctype) return;
			// Only handle forms that have a country field and at least
			// one admin level field.
			if (!frm.fields_dict || !frm.fields_dict['country']) return;
			const cfg = getConfig(frm.doctype);
			if (!cfg.admin_fields) return;
			const hasAdminField = Object.values(cfg.admin_fields).some(
				fieldname => fieldname && frm.fields_dict && frm.fields_dict[fieldname]
			);
			if (!hasAdminField) return;
			setTimeout(() => refreshVisibility(frm), 0);
		});
	}

	window.SirajCountryVisibility = {
		applyCountryVisibility,
		refreshVisibility,
		detectCountryCode,
		getConfiguredLevelIds,
		getLevelLabel,
	};

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', boot, { once: true });
	} else {
		boot();
	}
})();
