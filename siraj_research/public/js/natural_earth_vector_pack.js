/* Natural Earth Vector Pack form controller — provisioning admin UI.
 *
 * Provisioning is queued on Frappe's long worker queue so large packs do not
 * occupy a web request. The form polls the persisted status after enqueue.
 */
const escapeHTML = value => frappe.utils.escape_html(String(value ?? ''));

const PACK_METHODS = {
	refresh: 'siraj_research.natural_earth_vector_pack.natural_earth_vector_pack.refresh_status',
	provision: 'siraj_research.natural_earth_vector_pack.natural_earth_vector_pack.run_provision',
	status: 'siraj_research.natural_earth_vector_pack.natural_earth_vector_pack.get_provision_status',
	catalog: 'siraj_research.natural_earth_vector_pack.natural_earth_vector_pack.get_catalog_layers',
};
const STATUS_POLL_MS = 60 * 1000;
// One check per minute, including a final check at the six-hour worker limit.
const MAX_STATUS_POLLS = 6 * 60 + 1;

function notifyProvisioningStillRunning() {
	frappe.msgprint(
		__('Provisioning is still running. Use Refresh status to check it later.'),
		__('Natural Earth Vector Pack'),
	);
}

function pollProvisionStatus(frm, docname, attempt = 0) {
	if (attempt >= MAX_STATUS_POLLS) {
		notifyProvisioningStillRunning();
		return;
	}
	frappe.call({
		method: PACK_METHODS.status,
		args: { docname },
		callback(r) {
			const status = (r.message || {}).status;
			if (status === 'Provisioning') {
				if (attempt + 1 >= MAX_STATUS_POLLS) {
					notifyProvisioningStillRunning();
					return;
				}
				window.setTimeout(() => pollProvisionStatus(frm, docname, attempt + 1), STATUS_POLL_MS);
				return;
			}
			frm.reload_doc();
			if (status === 'Ready') {
				frappe.msgprint(__('Provisioning complete.'), __('Natural Earth Vector Pack'));
			} else if (status === 'Failed') {
				frappe.msgprint(
					__('Provisioning failed. See the Message field.'),
					__('Natural Earth Vector Pack'),
					true,
				);
			}
		},
	});
}

frappe.ui.form.on('Natural Earth Vector Pack', {
	refresh(frm) {
		if (frm.is_new()) return;
		const is_admin = frappe.user_roles.includes('SIRAJ Administrator') ||
			frappe.user_roles.includes('System Manager');
		if (!is_admin) return;

		frm.add_custom_button(__('Refresh status'), () => {
			frappe.call({
				method: PACK_METHODS.refresh,
				args: { docname: frm.doc.name },
				callback(r) {
					const d = r.message || {};
					const scales = Array.isArray(d.available_scales)
						? d.available_scales.map(escapeHTML).join(', ')
						: '—';
					frm.reload_doc();
					frappe.msgprint(
						`<p>${__('Status')}: <b>${escapeHTML(d.status)}</b></p>` +
						`<p>${__('Packed files')}: <b>${escapeHTML(d.file_count ?? 0)}</b></p>` +
						`<p>${__('Available scales')}: <b>${scales || '—'}</b></p>` +
						`<p>${__('Offline ZIP')}: <b>${d.zip_ready ? __('ready') : __('not built')}</b></p>`,
						__('Natural Earth Vector Pack'),
					);
				},
			});
		});

		frm.add_custom_button(__('Provision pack'), () => {
			const scales = [];
			if (frm.doc.scale_110m) scales.push('1:110m');
			if (frm.doc.scale_50m) scales.push('1:50m');
			if (frm.doc.scale_10m) scales.push('1:10m (≈1.1 GB)');
			if (!scales.length) {
				frappe.msgprint(__('Select at least one scale tier.'), __('Nothing to provision'));
				return;
			}
			const big = frm.doc.scale_10m && !frm.doc.scale_110m && !frm.doc.scale_50m;
			const msg = `${__('Provision the Natural Earth Vector pack')}?\n` +
				`${__('Source')}: ${escapeHTML(frm.doc.source)}\n${__('Scales')}: ${scales.map(escapeHTML).join(', ')}` +
				(big ? `\n\n${__('The 1:10m tier is ~1.1 GB and will take several minutes.')}` : '');
			frappe.confirm(msg, () => {
				frappe.call({
					method: PACK_METHODS.provision,
					args: { docname: frm.doc.name },
					callback(r) {
						const d = r.message || {};
						if (!d.queued) {
							frappe.msgprint(
								__('Could not queue provisioning. See the Message field.'),
								__('Natural Earth Vector Pack'),
								true,
							);
							frm.reload_doc();
							return;
						}
						frappe.msgprint(
							__('Provisioning has been queued. This form will update when it completes.'),
							__('Natural Earth Vector Pack'),
						);
						frm.reload_doc();
						pollProvisionStatus(frm, frm.doc.name);
					},
				});
			}, __('Provision Natural Earth Vector pack'));
		});

		frm.add_custom_button(__('Fill full layer list'), () => {
			frappe.call({
				method: PACK_METHODS.catalog,
				callback(r) {
					const layers = (r.message || []).map(l => l.name);
					frm.set_value('layers_json', JSON.stringify(layers, null, 2));
					frm.reload_doc();
					frappe.msgprint(__('Full catalog layer list filled (optional — empty means full catalog).'));
				},
			});
		});
	},
});
