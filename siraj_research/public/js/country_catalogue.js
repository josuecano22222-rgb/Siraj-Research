/* Country form: what the bundled civil catalogue publishes for this country,
 * what this site stores, and the one honest action left.
 *
 * The pack (openadmindata.org, CC BY 4.0) carries 421 822 municipal records over
 * 194 countries. Opening a Country shows the difference between "published" and
 * "stored" per level, so nobody has to guess whether Tokyo's 1 597 municipalities
 * are in the database — and the button that stores them is only offered where a
 * web request can honestly finish (see MAX_INLINE_ROWS on the server).
 */
(() => {
	'use strict';

	const t = (s, args) => (typeof __ === 'function' ? __(s, args) : s);
	const API = 'siraj_research.api.civil_catalogue';
	const INLINE_LIMIT = 5000;

	const fmt = (value) => (typeof value === 'number' ? value.toLocaleString() : '–');

	function node(tag, className, text) {
		const element = document.createElement(tag);
		if (className) element.className = className;
		if (text !== undefined && text !== null) element.textContent = String(text);
		return element;
	}

	function hasRole(role) {
		try {
			return typeof frappe !== 'undefined' && typeof frappe.user !== 'undefined'
				&& typeof frappe.user.has_role === 'function' && frappe.user.has_role(role);
		} catch (err) {
			return false;
		}
	}

	/** "Published 16 · Stored 16 · Missing 0" — the only three numbers that matter.
	 *
	 * "Published" counts what SIRAJ can store: a source level with no home (a
	 * Region, a Shiyakha) is listed grey in the table, not counted as missing.
	 */
	function summaryLine(row) {
		const placeable = typeof row.placeable === 'number' ? row.placeable : row.published;
		const parts = [
			`${t('Published')} ${fmt(placeable)}`,
			`${t('Stored')} ${fmt(row.stored)}`,
			`${t('Missing')} ${fmt(row.missing)}`,
		];
		return parts.join(' · ');
	}

	/** One line per SIRAJ level, plus a line for every source level we cannot place. */
	function levelRows(payload, row) {
		const rows = [];
		for (const level of payload.levels || []) {
			const sourceLevel = Object.keys(row.mapping || {}).find(
				(key) => Number(row.mapping[key]) === level.level,
			);
			const sourceName = sourceLevel ? (row.levels || {})[sourceLevel] : null;
			rows.push({
				doctype: level.doctype,
				source: sourceName || t('not published'),
				published: sourceLevel ? Number((row.counts || {})[sourceLevel] || 0) : 0,
				stored: Number((row.stored_by_level || {})[String(level.level)] || 0),
				placeable: Boolean(sourceLevel),
			});
		}
		for (const sourceLevel of row.unmapped || []) {
			rows.push({
				doctype: t('No SIRAJ level'),
				source: (row.levels || {})[String(sourceLevel)] || `Level ${sourceLevel}`,
				published: Number((row.counts || {})[String(sourceLevel)] || 0),
				stored: 0,
				placeable: false,
			});
		}
		return rows;
	}

	function commandFor(code) {
		const site = (typeof frappe !== 'undefined' && frappe.boot && frappe.boot.site_name) || '<site>';
		return `bench --site ${site} siraj-research civil-catalogue-import --country ${code}`;
	}

	function render(container, payload, frm) {
		container.textContent = '';
		const rows = payload.countries || [];
		if (!rows.length) return container;
		const row = rows[0];

		const head = node('div', 'siraj-catalogue-head', summaryLine(row));
		head.setAttribute('data-complete', row.complete ? '1' : '0');
		container.appendChild(head);

		const table = node('table', 'siraj-catalogue-levels');
		const thead = node('thead');
		const headRow = node('tr');
		for (const label of [t('Level'), t('Source name'), t('Published'), t('Stored')]) {
			headRow.appendChild(node('th', null, label));
		}
		thead.appendChild(headRow);
		table.appendChild(thead);
		const body = node('tbody');
		for (const level of levelRows(payload, row)) {
			const tr = node('tr');
			tr.setAttribute('data-placeable', level.placeable ? '1' : '0');
			tr.appendChild(node('td', null, level.doctype));
			tr.appendChild(node('td', null, level.source));
			tr.appendChild(node('td', 'siraj-catalogue-number', fmt(level.published)));
			tr.appendChild(node('td', 'siraj-catalogue-number', fmt(level.stored)));
			body.appendChild(tr);
		}
		table.appendChild(body);
		container.appendChild(table);

		const actions = node('div', 'siraj-catalogue-actions');
		const preview = node('button', 'btn btn-xs btn-default', t('Preview what would be stored'));
		preview.type = 'button';
		preview.addEventListener('click', () => previewCountry(frm, row.country));
		actions.appendChild(preview);

		if (row.missing > 0 && row.published <= INLINE_LIMIT && hasRole('System Manager')) {
			const store = node('button', 'btn btn-xs btn-primary', t('Store this country'));
			store.type = 'button';
			store.addEventListener('click', () => storeCountry(frm, row.country, row.missing));
			actions.appendChild(store);
		} else if (row.missing > 0) {
			const hint = node('code', 'siraj-catalogue-command', commandFor(row.country));
			hint.title = t('Run this on the bench to store every level');
			actions.appendChild(hint);
		}
		container.appendChild(actions);

		const attribution = payload.attribution || 'openadmindata.org';
		container.appendChild(node('div', 'siraj-catalogue-attribution',
			`${attribution} · ${payload.licence || ''}`.trim()));
		return container;
	}

	function payloadFor(response) {
		return (response && (response.message || response)) || null;
	}

	function previewCountry(frm, code) {
		if (!code) return;
		frappe.call({
			method: `${API}.preview`,
			type: 'POST',
			args: { country: code },
			freeze: true,
			freeze_message: t('Computing without writing…'),
			callback: (response) => {
				const report = payloadFor(response);
				if (!report) return;
				const lines = [
					`${t('Would store')} ${fmt(report.created)}`,
					`${t('Would match existing')} ${fmt(report.matched)}`,
					`${t('Skipped (no parent published)')} ${fmt(report.skipped)}`,
				];
				frappe.msgprint({ title: t('Preview'), indicator: 'blue', message: lines.join('<br>') });
			},
		});
	}

	function storeCountry(frm, code, missing) {
		frappe.confirm(
			t('Store {0} catalogue records for {1}? Re-running is safe: existing rows are matched, not duplicated.', [fmt(missing), code]),
			() => {
				frappe.call({
					method: `${API}.run`,
					type: 'POST',
					args: { country: code },
					freeze: true,
					freeze_message: t('Storing…'),
					callback: (response) => {
						const report = payloadFor(response);
						if (!report) return;
						frappe.show_alert({
							message: t('Stored {0}, matched {1}', [fmt(report.created), fmt(report.matched)]),
							indicator: 'green',
						});
						if (frm && typeof frm.reload_doc === 'function') frm.reload_doc();
					},
				});
			},
		);
	}

	function mount(frm) {
		if (!frm || !frm.doc || !frm.doc.code || frm.is_new && frm.is_new()) return;
		if (!frm.dashboard || typeof frm.dashboard.add_section !== 'function') return;
		const container = node('div', 'siraj-catalogue');
		frm.dashboard.add_section(container, t('Civil catalogue'));
		frappe.call({
			method: `${API}.coverage`,
			type: 'GET',
			args: { country: frm.doc.code },
			callback: (response) => {
				const payload = payloadFor(response);
				if (payload) render(container, payload, frm);
			},
		});
	}

	window.SirajCataloguePanel = { render, levelRows, summaryLine, commandFor, mount };

	if (typeof frappe !== 'undefined' && frappe.ui && frappe.ui.form) {
		frappe.ui.form.on('Country', {
			refresh(frm) {
				mount(frm);
			},
		});
	}
})();
