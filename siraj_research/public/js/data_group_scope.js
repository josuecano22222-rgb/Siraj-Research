// Keep the Data Group server-controlled everywhere: it is a single fixed,
// system-managed default (A-30) and is never selectable on any form. The
// value is stamped server-side; here we only surface the default on
// brand-new records so the field is never blank.
(function () {
	if (typeof frappe !== "undefined" && frappe._sirajDataGroupScopeBound) {
		return;
	}
	if (typeof frappe !== "undefined") {
		frappe._sirajDataGroupScopeBound = true;
	}

	const SCOPED_DOCTYPES = [
		"Command Appointment",
		"Institution",
		"Institution Event",
		"Institution Location",
		"Institution Military Unit",
		"Military Unit",
		"Military Unit Event",
		"Military Unit Institution",
		"Military Unit Location",
		"Mission",
		"Operational Deployment",
		"Person",
		"Person Event",
		"Person Institution",
		"Person Location",
		"Person Military Unit",
		"Person Position",
		"Place",
		"Relationship",
		"Shared Record",
		"Siraj Event",
		"Siraj Event Institution",
		"Siraj Event Location",
		"Siraj Event Military Unit",
		"Siraj Event Person",
		"Source",
		"Training Exercise",
	];

	function syncDataGroupReadOnly(frm) {
		// Never selectable — not for Officials on new records either: the
		// single fixed default applies universally (A-30).
		frm.set_df_property("data_group", "read_only", true);
		// Surface the default on brand-new records so the required field is
		// never blank when the form is opened.
		if (frm.is_new() && frm.doc && !frm.doc.data_group
			&& frappe.boot && frappe.boot.siraj_default_data_group) {
			frm.doc.data_group = frappe.boot.siraj_default_data_group;
			frm.refresh_field("data_group");
		}
	}

	for (const doctype of SCOPED_DOCTYPES) {
		frappe.ui.form.on(doctype, {
			refresh: syncDataGroupReadOnly,
		});
	}
})();
