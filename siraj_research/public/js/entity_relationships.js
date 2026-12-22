// Relationships panel on entity forms. Replaces the Connections links that the
// legacy pair DocTypes provided. The server decides what is visible
// (siraj_research.api.entity_relationships); this file only renders it.
(function () {
	const ENTITY_DOCTYPES = ["Person", "Institution", "Place", "Military Unit", "Siraj Event"];
	const PANEL_CLASS = "siraj-relationships";
	const ARROWS = { outgoing: "→", incoming: "←", symmetric: "↔" };

	function directionLabel(direction) {
		return {
			outgoing: __("Outgoing"),
			incoming: __("Incoming"),
			symmetric: __("Mutual"),
		}[direction] || direction;
	}

	function escape(value) {
		return frappe.utils.escape_html(String(value == null ? "" : value));
	}

	function renderRows(rows) {
		return rows
			.map(function (row) {
				const link =
					'<a href="#" class="siraj-rel-link" data-doctype="' + escape(row.other_doctype) +
					'" data-name="' + escape(row.other_name) + '">' + escape(row.other_title) + "</a>";
				const period = [row.start_date_as_stated, row.end_date_as_stated].filter(Boolean).join(" – ");
				const current = row.is_current ? "" : ' <span class="text-muted">(' + escape(__("not current")) + ")</span>";
				return (
					"<li>" +
					'<span class="text-muted">' + escape(row.relationship_type_label) + " " +
					escape(ARROWS[row.direction] || "") + " " + escape(directionLabel(row.direction)) + "</span>: " +
					link + (period ? ' <span class="text-muted">' + escape(period) + "</span>" : "") + current +
					"</li>"
				);
			})
			.join("");
	}

	// Frappe's Dashboard keeps its container in `parent` (there is no `wrapper`).
	// Each refresh of the form resets the dashboard, which removes the `.custom`
	// sections; removing ours again here keeps a second render from stacking.
	function clearPanel(frm) {
		frm.dashboard.parent.find("." + PANEL_CLASS).closest(".custom").remove();
	}

	function show(frm, body) {
		clearPanel(frm);
		frm.dashboard.add_section('<div class="' + PANEL_CLASS + '">' + body + "</div>", __("Relationships"));
		frm.dashboard.parent.find("." + PANEL_CLASS + " .siraj-rel-link").on("click", function (event) {
			event.preventDefault();
			frappe.set_route("Form", $(this).data("doctype"), $(this).data("name"));
		});
	}

	function render(frm, data) {
		let body;
		if (!data.relationships.length) {
			body = '<p class="text-muted">' + escape(__("No relationships are recorded for this record.")) + "</p>";
		} else {
			body = "<ul>" + renderRows(data.relationships) + "</ul>";
			if (data.truncated) {
				body += '<p class="text-muted">' + escape(__("Only the first {0} relationships are shown.", [data.relationships.length])) + "</p>";
			}
		}
		show(frm, body);
	}

	function renderError(frm) {
		show(frm, '<p class="text-muted">' + escape(__("Relationships could not be loaded. Refresh the page to try again.")) + "</p>");
	}

	function load(frm) {
		if (frm.is_new() || !frm.doc.name) return;
		const name = frm.doc.name;
		// Only the newest request for this form may render; an older response is dropped.
		const token = (frm._sirajRelationshipsToken = (frm._sirajRelationshipsToken || 0) + 1);
		frappe.call({
			method: "siraj_research.api.entity_relationships.get_entity_relationships",
			args: { doctype: frm.doctype, name: name },
			callback: function (response) {
				if (token !== frm._sirajRelationshipsToken || frm.doc.name !== name) return;
				if (!response || !response.message) return renderError(frm);
				render(frm, response.message);
			},
			error: function () {
				if (token === frm._sirajRelationshipsToken && frm.doc.name === name) renderError(frm);
			},
		});
	}

	ENTITY_DOCTYPES.forEach(function (doctype) {
		frappe.ui.form.on(doctype, {
			refresh: function (frm) {
				load(frm);
			},
		});
	});
})();
