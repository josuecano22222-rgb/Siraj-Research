// Copyright (c) 2026, SIRAJ and contributors
// Read-only hierarchy labels: keep the real document name separate from its title.
//
// The create affordances live in siraj-tree-actions.js. Loading that file is
// what supplies the "New Place" primary action, because the framework's own
// add-node dialog is disabled here (see the comment on `disable_add_node`).
const siraj_tree_actions = (typeof siraj !== "undefined" && siraj.tree) || null;

frappe.provide("frappe.treeview_settings");
frappe.treeview_settings["Place"] = {
	get_tree_root: false,
	get_tree_nodes: "siraj_research.treeview.get_children",
	// The framework's add-node dialog inserts a skeleton row through
	// frappe.desk.treeview.add_node and skips the naming series, the six-level
	// admin chain and the display-name rule. Routing to the real form is the
	// supported create path, so the framework action is disabled — but only
	// when the replacement helper is loaded. If the bundle is missing, this
	// falls back to the framework action rather than silently losing Add.
	disable_add_node: Boolean(siraj_tree_actions),
	onload(view) {
		view.root_label = __("Place");
		view.root_value = "";
		if (siraj_tree_actions) {
			siraj_tree_actions.add_primary_action(view, "Place", __("New Place"));
		}
		view.make_tree();
	},
	toolbar: siraj_tree_actions
		? siraj_tree_actions.standard_toolbar("Place", { parent_field: "parent_place" })
		: [],
};
