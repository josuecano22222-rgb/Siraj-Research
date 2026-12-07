// Copyright (c) 2026, SIRAJ and contributors
//
// One place that gives SIRAJ's `is_tree` DocTypes their create affordances.
//
// Why this file exists
// --------------------
// `frappe.views.TreeView` builds the page's primary action from `can_create`
// unless the DocType's tree settings set `disable_add_node`. That flag is the
// only way to stop the framework opening its own "add node" dialog, which calls
// `frappe.desk.treeview.add_node` — a name + parent dialog that inserts a bare
// row and skips every rule this app enforces (naming series, admin chain,
// display name, section stamp, commander rules).
//
// Setting the flag is therefore correct; setting it and providing nothing in
// its place is not. Place did exactly that, so its tree had no Add button at
// all, and Military Unit only had a hand-rolled replacement. Both trees now
// call the helpers below, and `tests/test_tree_navigation.js` refuses any tree
// settings that disable the framework action without supplying a replacement.
//
// Every create path here routes to the real form. Nothing inserts a document
// straight from the tree, so validation, permissions and mandatory fields run
// exactly as they do for a list-view "Add".

frappe.provide("siraj.tree");

/** Route segment Frappe's Form view reads as "create a new document".
 *
 * Mirrors `frappe.views.FormView.fetch_and_render` (`name.substr(0, 3) === "new"`)
 * and `frappe.model.get_doc_title`, which turns `new-person` into "New Person".
 */
siraj.tree.new_route = function (doctype) {
	return "new-" + String(doctype).toLowerCase().replace(/\s+/g, "-");
};

/** Open the new-document form, optionally pre-filling fields (parent, is_group). */
siraj.tree.open_new = function (doctype, route_options) {
	frappe.route_options = route_options || null;
	frappe.set_route("Form", doctype, siraj.tree.new_route(doctype));
};

/** The node the user last selected, or null before the tree is built. */
siraj.tree.selected_node = function (view) {
	if (!view || !view.tree || typeof view.tree.get_selected_node !== "function") {
		return null;
	}
	try {
		return view.tree.get_selected_node();
	} catch (error) {
		return null;
	}
};

/** Install the page primary action ("New Place", "New Military Unit").
 *
 * Returns false when the user may not create, so the caller can tell the
 * difference between "not permitted" and "installed".
 */
siraj.tree.add_primary_action = function (view, doctype, label) {
	if (!view || !view.can_create || !view.page) {
		return false;
	}
	view.page.set_primary_action(
		label || __("Add {0}", [__(doctype)]),
		() => siraj.tree.open_new(doctype),
		"add"
	);
	if (frappe.ui && frappe.ui.keys && frappe.ui.keys.add_shortcut) {
		frappe.ui.keys.add_shortcut({
			shortcut: "ctrl+b",
			action: () => {
				siraj.tree.open_new(doctype);
				return true;
			},
			description: __("Create a new document"),
			page: view.page,
		});
	}
	return true;
};

/** The row actions every SIRAJ tree offers: open the record, add a child under it.
 *
 * `opts.parent_field` is the tree's own parent field (`parent_place`,
 * `parent_unit`); passing it is what makes "Add child" pre-fill the parent
 * instead of creating another root. The server promotes the parent to
 * `is_group` on save (`siraj_research.utils.tree_group`), so the new child is
 * visible immediately.
 */
siraj.tree.standard_toolbar = function (doctype, opts) {
	opts = opts || {};
	const parent_field = opts.parent_field;
	const items = [
		{
			label: __("Open record"),
			icon: "external-link",
			condition: (node) => !node.is_root && frappe.model.can_read(doctype),
			click: (node) => frappe.set_route("Form", doctype, node.data.value),
		},
	];

	if (parent_field) {
		items.push({
			label: __("Add child"),
			icon: "plus",
			condition: (node) => !node.is_root && frappe.model.can_create(doctype),
			click: (node) => {
				const route_options = { is_group: 0 };
				route_options[parent_field] = node.data.value;
				siraj.tree.open_new(doctype, route_options);
			},
		});
	}

	return items;
};
