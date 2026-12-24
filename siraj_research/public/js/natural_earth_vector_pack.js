/* Natural Earth Vector Pack: fetch the detailed world map and follow the download.
 *
 * The job runs on the long queue. The form asks for its state while it runs, also
 * after it was closed and opened again, and notices a job whose worker was stopped.
 */
(() => {
	'use strict';
	const MODULE = 'siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack';
	const POLL_MS = 5000;
	const TITLE = __('Natural Earth Vector Pack');
	const escapeHTML = value => frappe.utils.escape_html(String(value ?? ''));

	async function follow(frm) {
		const { name } = frm.doc;
		clearTimeout(frm.siraj_poll);
		let state = { active: true };
		try {
			state = await window.SirajServer.ask(`${MODULE}.get_provision_status`, { docname: name });
		} catch (_) { /* the bench restarts or is out of reach: ask again */ }
		if (frm.doc.name !== name || frappe.get_route()[2] !== name) return;
		if (state.active) {
			if (state.message) frm.set_intro(escapeHTML(state.message), 'blue');
			frm.siraj_poll = setTimeout(() => follow(frm), POLL_MS);
			return;
		}
		// A worker that was stopped could not record the end of its job.
		if (state.status === 'Provisioning') state = await frappe.xcall(`${MODULE}.refresh_status`, { docname: name });
		await frm.reload_doc();
		frappe.show_alert(state.status === 'Ready'
			? { message: __('Provisioning complete.'), indicator: 'green' }
			: { message: __('Provisioning failed. See the Message field.'), indicator: 'red' }, 10);
	}

	async function showStatus(frm) {
		const state = await frappe.xcall(`${MODULE}.refresh_status`, { docname: frm.doc.name });
		await frm.reload_doc();
		const lines = [
			[__('Status'), __(state.status)],
			[__('Packed files'), state.file_count || 0],
			[__('Available scales'), (state.available_scales || []).join(', ') || '—'],
			[__('Offline ZIP'), state.zip_ready ? __('ready') : __('not built')],
		];
		frappe.msgprint(lines.map(([label, value]) => `<p>${label}: <b>${escapeHTML(value)}</b></p>`).join(''), TITLE);
	}

	function provision(frm) {
		const scales = ['110m', '50m', '10m'].filter(scale => frm.doc[`scale_${scale}`]);
		if (!scales.length) {
			frappe.msgprint(__('Select at least one scale tier.'), __('Nothing to provision'));
			return;
		}
		const question = [
			`${__('Provision the Natural Earth Vector pack')}?`,
			`${__('Source')}: ${escapeHTML(frm.doc.source)}`,
			`${__('Scales')}: ${scales.map(scale => `1:${scale}`).join(', ')}`,
			frm.doc.scale_10m ? __('The 1:10m tier is ~1.1 GB and will take several minutes.') : '',
		];
		frappe.confirm(question.filter(Boolean).join('<br>'), async () => {
			if (frm.is_dirty()) await frm.save();
			await frappe.xcall(`${MODULE}.run_provision`, { docname: frm.doc.name });
			await frm.reload_doc();
		});
	}

	frappe.ui.form.on('Natural Earth Vector Pack', {
		refresh(frm) {
			if (frm.is_new() || !frm.perm[0].write) return;
			if (frm.doc.status === 'Provisioning') follow(frm);
			frm.add_custom_button(__('Refresh status'), () => showStatus(frm));
			frm.add_custom_button(__('Provision pack'), () => provision(frm));
			frm.add_custom_button(__('Fill full layer list'), async () => {
				const layers = await frappe.xcall(`${MODULE}.get_catalog_layers`);
				frm.set_value('layers_json', JSON.stringify(layers.map(layer => layer.name), null, 2));
			});
		},
	});
})();
