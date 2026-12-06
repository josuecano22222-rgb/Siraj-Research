// Copyright (c) 2026, SIRAJ and contributors
// For license information, please see license.txt
// "Decompose full name" is a *client* handler below. It used to be declared in
// person.json as action_type "Server Action", so Frappe POSTed
// /api/method/decompose_full_name — a bare name has no module path to import —
// and the server answered 417 "Failed to get method for command
// decompose_full_name". The JSON entry is gone; this installs the same action
// as a proper client button under the Name group.
function install_decompose_action(frm) {
	const label = __("Decompose full name into components");
	const group = __("Name");
	try {
		// A site that has not reloaded the DocType metadata yet still carries the
		// stale server action in its menu. Drop it so the broken entry cannot be
		// clicked again before the operator runs reload_doc.
		if (frm.page && typeof frm.page.remove_action_item === "function") {
			frm.page.remove_action_item(label);
		} else if (frm.page && frm.page.menu && frm.page.menu.find) {
			frm.page.menu.find("a").filter((_, el) => $(el).text().trim() === label).remove();
		}
	} catch (e) {
		/* menu shape differs between Frappe versions; the button below is the fix */
	}
	try {
		frm.remove_custom_button(label, group);
	} catch (e) {
		/* not present yet */
	}
	frm.add_custom_button(label, () => frm.events.decompose_full_name(frm), group);
}

frappe.ui.form.on("Person", {
	// The military section is shown by `depends_on` in metadata; this only keeps the
	// tab title honest, because a hidden section still leaves a tab behind.
	refresh(frm) {
		frm.toggle_display("sb_military", frm.doc.category === "Military");
		refresh_grandchild_options(frm);
		install_decompose_action(frm);
	},
	marital_status(frm) {
		if (frm.doc.marital_status === "Single") {
			// Hidden sections keep their data — say so out loud.
			frm.dashboard.add_comment(
				__("Family details are hidden while Single — they are kept; switch back to Married to review them."),
				null,
				true
			);
		}
		refresh_grandchild_options(frm);
	},
	children_add(frm) {
		refresh_grandchild_options(frm);
	},
	children_remove(frm) {
		refresh_grandchild_options(frm);
	},

	// Reverse of build_full_names: split a full name back across the four
	// name-component fields. Sources the text the user typed into
	// name_en / name_ar (full_name_* is read-only and derived from the
	// components, so it is empty until they exist). Offers a strategy and
	// overwrite choice so the user stays in control.
	decompose_full_name(frm) {
		const lang = "en";
		const source = (frm.doc.name_en || "").trim();
		if (!source) {
			frappe.msgprint(
				__("Enter a full name in the English name field first, then run this action."),
				__("No full name to decompose"),
				"info"
			);
			return;
		}

		frappe.prompt(
			{
				fieldtype: "Select",
				fieldname: "strategy",
				label: __("Distribution strategy"),
				options: [
					{ value: "edges", label: __("Edges — first & last tokens, middle fills the rest") },
					{ value: "sequential", label: __("Sequential — tokens fill first, second, third, last") },
				],
				default: "edges",
				reqd: 1,
			},
			(__value) => {
				const overwrite = confirm(
					__("Replace existing name-component fields? Choose No to keep current values and only fill blanks.")
				);
				frappe.call({
					method:
						"siraj_research.siraj_research.doctype.person.person.Person.decompose_name_components",
					args: {
						full_name: source,
						lang,
						strategy: __value.strategy,
						overwrite,
					},
					callback: (res) => {
						if (res && res.message) {
							const parts = res.message;
							frappe.msgprint(
								__(
									"Split into: first '{0}', second '{1}', third '{2}', last '{3}'."
								).format(
									parts.first_name || "—",
									parts.second_name || "—",
									parts.third_name || "—",
									parts.last_name || "—"
								)
							);
						}
						frm.reload_doc();
					},
				});
			},
			__("Decompose full name")
		);
	},
});

frappe.ui.form.on("Person Child", {
	child_name(frm) {
		refresh_grandchild_options(frm);
	},
});

// The grandchild "Through" column asks which of this person's children the
// grandchild descends from — options come straight from the Children table.
function refresh_grandchild_options(frm) {
	const df = frappe.meta.get_docfield("Person Grandchild", "through_child", frm.doc.name);
	if (!df) return;
	const names = (frm.doc.children || []).map((row) => row.child_name).filter(Boolean);
	df.options = [""].concat(names).join("\n");
}
