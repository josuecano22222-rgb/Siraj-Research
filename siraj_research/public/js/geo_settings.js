/* Geo Settings → Offline use: what this server holds, and the preparation of offline use.
 *
 * Everything comes from offline_resources.overview, which reads the state of the
 * background job itself. A job whose worker died is therefore not shown as running.
 */
(() => {
	'use strict';
	const POLL_MS = 3000;
	const STATES = {
		local: ['green', __('On this server')],
		import: ['blue', __('Here, not in use yet')],
		download: ['orange', __('To be downloaded')],
		remote: ['yellow', __('Other server')],
		off: ['gray', __('Off')],
	};
	const SERVERS = {
		ready: ['green', __('Answers')],
		unknown: ['gray', __('Not asked yet')],
		paused: ['red', __('Does not answer')],
		disabled: ['gray', __('Not contacted')],
	};
	const RESULTS = {
		complete: ['green', __('The preparation is complete.')],
		complete_with_failures: ['orange', __('The preparation ended, but some steps failed.')],
		'stopped by user': ['orange', __('The preparation was stopped. Run it again to continue.')],
		interrupted: ['orange', __('The preparation was interrupted. Run it again to continue.')],
		failed: ['red', __('The preparation failed. See the Error Log.')],
		'enqueue failed': ['red', __('The preparation could not be started. See the Error Log.')],
	};

	const text = (value, tag = 'div') => $(`<${tag}>`).text(value);
	const badge = ([colour, label]) => $('<span class="indicator-pill whitespace-nowrap">').addClass(colour).text(label);
	const megabytes = size => (!size ? '' : size < 1048576 ? __('{0} KB', [Math.ceil(size / 1024)])
		: __('{0} MB', [Math.round(size / 1048576)]));

	function table(heads, rows) {
		const $table = $('<table class="table table-condensed small">');
		$('<tr>').append(heads.map(head => text(head, 'th'))).appendTo($('<thead>').appendTo($table));
		$('<tbody>').append(rows).appendTo($table);
		return $table;
	}

	function resourceTable(resources) {
		let group = null;
		const rows = [];
		for (const row of resources) {
			if (row.group !== group) {
				group = row.group;
				rows.push($('<tr>').append(text(group, 'th').attr('colspan', 4)));
			}
			rows.push($('<tr>').append(
				text(row.name, 'td'), $('<td>').append(badge(STATES[row.state])),
				text(megabytes(row.size), 'td').addClass('whitespace-nowrap'), text(row.text, 'td').addClass('text-muted')));
		}
		return table([__('Resource'), __('State'), __('Size'), ''], rows);
	}

	function serverTable(servers) {
		return table([__('Server'), __('State'), __('Last answer'), ''], servers.map(server => $('<tr>').append(
			text(server.host, 'td'), $('<td>').append(badge(SERVERS[server.state])),
			text(server.answered_at ? frappe.datetime.prettyDate(server.answered_at) : '', 'td'),
			text(server.text, 'td').addClass('text-muted'))));
	}

	function render(frm, data) {
		const { preparation, servers, resources } = data;
		const $box = $(frm.fields_dict.offline_resources.wrapper).empty();
		if (preparation.active) {
			$('<div class="alert alert-info">').append(
				text(preparation.stopping ? __('The preparation stops at the next safe point.') : __('The preparation is running.')),
				text(preparation.step).addClass('small')).appendTo($box);
		} else if (preparation.problems.length) {
			$('<div class="alert alert-warning">').append(text(__('Messages of the last preparation')),
				preparation.problems.map(line => text(line).addClass('small'))).appendTo($box);
		}
		if (servers.length) {
			serverTable(servers).appendTo($box);
			$('<button type="button" class="btn btn-default btn-xs mb-4">').text(__('Check the connection now'))
				.prop('disabled', data.works_offline)
				.on('click', event => {
					$(event.currentTarget).prop('disabled', true).text(__('Checking…'));
					load(frm, frappe.xcall('siraj_research.offline_resources.check_connection'));
				}).appendTo($box);
		}
		resourceTable(resources).appendTo($box);
		frm.toggle_display('run_online_setup', !preparation.active);
		frm.toggle_display('stop_bootstrap', preparation.active && !preparation.stopping);
		frm.doc.bootstrap_last_status = preparation.status;
		frm.refresh_field('bootstrap_last_status');
	}

	/** Show ``request`` or the current state, and follow a running job until it ends. */
	async function load(frm, request) {
		clearTimeout(frm.siraj_poll);
		if (!frm.perm[0].write) return;
		const wasActive = frm.siraj_overview && frm.siraj_overview.preparation.active;
		try {
			frm.siraj_overview = await (request || window.SirajServer.ask('siraj_research.offline_resources.overview', {}, { seconds: 30 }));
			render(frm, frm.siraj_overview);
		} catch (_) {
			// The bench restarts or is out of reach: the next round tries again.
			if (!frm.siraj_overview) return;
		}
		const { active, status } = frm.siraj_overview.preparation;
		if (active) {
			frm.siraj_poll = setTimeout(() => { if (frappe.get_route()[1] === frm.doctype) load(frm); }, POLL_MS);
		} else if (wasActive && RESULTS[status]) {
			frappe.show_alert({ message: RESULTS[status][1], indicator: RESULTS[status][0] }, 10);
		}
	}

	async function start(frm, maxZoom) {
		if (frm.is_dirty()) await frm.save();
		await frappe.xcall('siraj_research.offline_bootstrap.run_online_setup', { max_zoom: maxZoom });
		load(frm);
	}

	function prepare(frm) {
		const { downloads } = frm.siraj_overview;
		const local = __('The boundaries of the app are imported, the hierarchy is completed and the package for the browsers is built.');
		if (!downloads.allowed) {
			frappe.confirm(`${local} ${__('Nothing is downloaded.')}`, () => start(frm));
			return;
		}
		const zoom = Math.min(downloads.largest_zoom || 0, 9);
		frappe.prompt([
			{ fieldtype: 'HTML', options: `<p>${local} ${__('The program libraries are downloaded.')}</p>` },
			downloads.layers.length
				? { fieldname: 'max_zoom', fieldtype: 'Int', label: __('Download map tiles up to zoom'), default: zoom, reqd: 1,
					description: __('For {0}, in the area of the active boundaries. At most zoom {1}.',
						[downloads.layers.join(', '), downloads.largest_zoom]) }
				: { fieldtype: 'HTML', options: `<p class="text-muted small">${__('No enabled map layer permits to download an area in advance.')}</p>` },
		], values => start(frm, values.max_zoom), __('Prepare offline use'), __('Start'));
	}

	frappe.ui.form.on('Geo Settings', {
		refresh: frm => load(frm),
		run_online_setup: frm => frm.siraj_overview && prepare(frm),
		async stop_bootstrap(frm) {
			await frappe.xcall('siraj_research.offline_bootstrap.request_stop');
			load(frm);
		},
	});
})();
