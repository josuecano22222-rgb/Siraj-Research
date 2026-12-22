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

	function render(frm, data) {
		const wrapper = frm.dashboard.wrapper;
		wrapper.find("." + PANEL_CLASS).remove();

		let body;
		if (!data.relationships.length) {
			body = '<p class="text-muted">' + escape(__("No relationships are recorded for this record.")) + "</p>";
		} else {
			body = "<ul>" + renderRows(data.relationships) + "</ul>";
			if (data.truncated) {
				body += '<p class="text-muted">' + escape(__("Only the first {0} relationships are shown.", [data.relationships.length])) + "</p>";
			}
		}
		const html = '<div class="' + PANEL_CLASS + '">' + body + "</div>";
		frm.dashboard.add_section(html, __("Relationships"));

		wrapper.find("." + PANEL_CLASS + " .siraj-rel-link").on("click", function (event) {
			event.preventDefault();
			frappe.set_route("Form", $(this).data("doctype"), $(this).data("name"));
		});
	}

	function load(frm) {
		if (frm.is_new() || !frm.doc.name) return;
		const name = frm.doc.name;
		frappe.call({
			method: "siraj_research.api.entity_relationships.get_entity_relationships",
			args: { doctype: frm.doctype, name: name },
			callback: function (response) {
				// Drop a response for a record the user has already navigated away from.
				if (!response || !response.message || frm.doc.name !== name) return;
				render(frm, response.message);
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
