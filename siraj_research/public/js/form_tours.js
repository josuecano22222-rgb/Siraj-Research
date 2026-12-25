// A way back to the guided forms after the one-time onboarding step is done.
//
// Module Onboarding progress is site-wide in v16 (the first finisher hides the
// checklist for everyone), and form tours keep no completion state: only UI
// tours use User.onboarding_status. This menu item is the always-available
// surface after the checklist retires: it never starts a tour on load and
// writes no state.
(function () {
	if (typeof frappe === "undefined" || frappe._sirajFormToursBound) {
		return;
	}
	frappe._sirajFormToursBound = true;

	// Reference DocType -> shipped Form Tour name. The names are record IDs:
	// keep them in step with siraj_research/siraj_research/form_tour/.
	const FORM_TOURS = {
		Source: "Source essentials",
		Place: "Place essentials",
		Person: "Person essentials",
		Institution: "Institution essentials",
		"Siraj Event": "Event essentials",
	};

	function add_tour_menu_item(frm, tour_name) {
		if (!frm || !frm.page || typeof frm.page.add_menu_item !== "function") {
			return;
		}
		// refresh fires on every save; one item per form instance is enough.
		if (frm.__siraj_tour_menu_added) {
			return;
		}
		frm.__siraj_tour_menu_added = true;
		frm.page.add_menu_item(
			__("Take a guided tour"),
			() => {
				if (!frm.tour) {
					return;
				}
				frm.tour.init({ tour_name }).then(() => frm.tour.start());
			},
			true
		);
	}

	for (const [doctype, tour_name] of Object.entries(FORM_TOURS)) {
		frappe.ui.form.on(doctype, {
			refresh(frm) {
				add_tour_menu_item(frm, tour_name);
			},
		});
	}
})();
