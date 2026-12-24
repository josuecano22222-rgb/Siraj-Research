/* What a Link field offers, by the rest of its record.
 *
 * `link_filters` in the DocType would say the same. On PostgreSQL, however,
 * Frappe 16 gets that column as a list where its own code expects text: the
 * browser ignores the filters, and the DocType can neither be customised nor
 * get a Custom Field. `siraj-cascade.js` filters the levels of a location.
 */
(() => {
	'use strict';
	const military = () => ({ category: 'Military' });
	const LINK_FILTERS = {
		'Command Appointment': { commander: military },
		'Military Unit': { commander: military },
		Mission: { deployment: doc => ({ unit: doc.unit || '' }) },
		Place: { parent_place: doc => ({ name: ['!=', doc.name] }) },
	};
	// Quick Entry runs no form scripts, so the cascade does not reach this one.
	const QUICK_ENTRY = {
		'Command Appointment': LINK_FILTERS['Command Appointment'],
		Place: { governorate: doc => (doc.country ? { country: doc.country } : {}) },
	};

	/** `target` is a form or a dialog; Frappe passes the record to the query. */
	function setQueries(target, filters) {
		for (const [field, filter] of Object.entries(filters)) {
			target.set_query(field, doc => ({ filters: filter(doc) }));
		}
	}

	for (const [doctype, filters] of Object.entries(LINK_FILTERS)) {
		frappe.ui.form.on(doctype, { setup: frm => setQueries(frm, filters) });
	}
	for (const [doctype, filters] of Object.entries(QUICK_ENTRY)) {
		frappe.ui.form[`${doctype.replaceAll(' ', '')}QuickEntryForm`] = class extends frappe.ui.form.QuickEntryForm {
			render_dialog() {
				super.render_dialog();
				setQueries(this, filters);
			}
		};
	}
})();
