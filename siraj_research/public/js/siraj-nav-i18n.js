// Copyright (c) 2026, SIRAJ and contributors
//
// Localise SIRAJ's sidebar labels through the desk's own translation catalogue.
//
// `Sidebar Item.label` is a plain `Data` column and `sidebar_item.html` prints it
// verbatim (`{{ item.label }}`), so the desk never runs it through `__()` the way
// it does for DocType names in lists, forms and reports. Writing both languages
// into the label ("Registry · السجل") would be the only way to show both — and it
// would show both, to every user, in every locale.
//
// So the shipped record stays English and the label is translated at render
// time, exactly as the rest of the desk translates: `__()` reads the active
// locale's catalogue, so `translations/ar.csv` remains the single place Arabic
// lives, next to the Arabic for every button, message and DocType name.
//
// Only the array the sidebar renders is replaced. `frappe.boot.module_sidebars`
// is left untouched on purpose: the sidebar editor derives an unlinked row's
// identity from its label (`SidebarManager.key_of` → `[type, label].join("|")`),
// so rewriting the payload would make an Arabic user's saved arrangement name
// rows the server has never heard of.

frappe.provide("siraj.nav_i18n");

/** The shell this app owns. Other apps' sidebars are none of our business. */
siraj.nav_i18n.SHELL = "Siraj Research";

/** Return a copy of one sidebar item with its label (and children) translated. */
siraj.nav_i18n.item = function (item) {
	if (!item) return item;

	const label = item.label ? __(item.label) : item.label;
	const children = item.nested_items;
	const nested_items = Array.isArray(children) ? children.map(siraj.nav_i18n.item) : children;

	if (label === item.label && nested_items === children) {
		return item;
	}

	const localised = Object.assign({}, item, { label });
	if (nested_items !== children) {
		localised.nested_items = nested_items;
	}
	return localised;
};

/** Replace a sidebar's rendered rows with translated copies. Idempotent. */
siraj.nav_i18n.localize = function (sidebar) {
	if (!sidebar || sidebar.current_module !== siraj.nav_i18n.SHELL) return sidebar;
	if (!Array.isArray(sidebar.sidebar_items)) return sidebar;
	sidebar.sidebar_items = sidebar.sidebar_items.map(siraj.nav_i18n.item);
	return sidebar;
};

// `load_sidebar_data()` is where every render path reads its rows from, so it is
// the one method worth wrapping: it runs on each module switch, after the rows
// have been nested, and before anything is drawn.
if (typeof frappe.ui !== "undefined" && frappe.ui.Sidebar?.prototype) {
	const proto = frappe.ui.Sidebar.prototype;
	const original = proto.load_sidebar_data;
	if (typeof original === "function") {
		proto.load_sidebar_data = function (...args) {
			const result = original.apply(this, args);
			siraj.nav_i18n.localize(this);
			return result;
		};
	}
}
