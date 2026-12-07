// Copyright (c) 2026, SIRAJ and contributors
// Navigate the hierarchy by document ID; create through the standard form.
//
// Create affordances come from siraj-tree-actions.js — one implementation for
// every SIRAJ tree DocType, so a new tree cannot ship with the button missing.
const siraj_tree_actions = (typeof siraj !== "undefined" && siraj.tree) || null;

frappe.provide("frappe.treeview_settings");
frappe.treeview_settings["Military Unit"] = {
	get_tree_root: false,
	get_tree_nodes: "siraj_research.treeview.get_children",
	// See place_tree.js: the framework add-node dialog writes a bare row and
	// skips this DocType's commander, holdings and ancestor rules.
	disable_add_node: Boolean(siraj_tree_actions),
	get_label(node) {
		const escape = (value) => frappe.utils.escape_html(String(value));
		if (node.is_root) return escape(node.label || __("Military Unit"));
		const data = node.data || {};
		const name = data.title || data.value || node.label || "";
		const details = [];
		const add = (label, value) => {
			if (value !== null && value !== undefined && value !== "") {
				details.push(`${escape(label)}: ${escape(value)}`);
			}
		};
		add(__("Echelon"), data.echelon ? __(data.echelon) : null);
		add(__("Status"), data.status ? __(data.status) : null);
		add(__("Business code"), data.unit_code);
		add(__("Direct personnel"), data.direct_personnel);
		if (data.value && data.value !== name) add(__("ID"), data.value);
		return `<strong dir="auto">${escape(name)}</strong>` +
			(details.length ? ` <span class="text-muted small" dir="auto"> · ${details.join(" · ")}</span>` : "");
	},
	onload(view) {
		view.root_label = __("Military Unit");
		view.root_value = "";
		if (siraj_tree_actions) {
			siraj_tree_actions.add_primary_action(view, "Military Unit", __("New Military Unit"));
		}
		view.make_tree();
	},
	toolbar: siraj_tree_actions
		? siraj_tree_actions.standard_toolbar("Military Unit", { parent_field: "parent_unit" })
		: [],
};
