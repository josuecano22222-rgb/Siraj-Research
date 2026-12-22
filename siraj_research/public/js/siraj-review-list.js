// Copyright (c) 2026, SIRAJ and contributors
// Show the review state of a record as a coloured indicator in its list.
// hooks.py (doctype_list_js) loads this with each of the DocTypes below.
// Presentation only: permissions and workflow rules remain server-side.
(() => {
	const DOCTYPES = [
		'Armament', 'Command Appointment', 'Institution', 'Institution Event', 'Institution Location',
		'Institution Military Unit', 'Military Unit', 'Military Unit Event', 'Military Unit Institution',
		'Military Unit Location', 'Mission', 'Operational Deployment', 'Person', 'Person Event',
		'Person Institution', 'Person Location', 'Person Military Unit', 'Person Position', 'Place',
		'Relationship', 'Siraj Event', 'Siraj Event Institution', 'Siraj Event Location',
		'Siraj Event Military Unit', 'Siraj Event Person', 'Source', 'Training Exercise', 'Unit Classification',
	];
	const COLORS = {
		Draft: 'gray', 'In Review': 'orange', Verified: 'green', Published: 'blue',
		'Needs Update': 'orange', Disputed: 'red', Archived: 'gray', Rejected: 'red',
	};
	const settings = {
		add_fields: ['workflow_state'],
		get_indicator({ workflow_state: state }) {
			if (!Object.hasOwn(COLORS, state)) return undefined;
			return [__(state), COLORS[state], `workflow_state,=,${state}`];
		},
	};
	frappe.provide('frappe.listview_settings');
	for (const doctype of DOCTYPES) {
		frappe.listview_settings[doctype] = { ...settings, ...frappe.listview_settings[doctype] };
	}
})();
