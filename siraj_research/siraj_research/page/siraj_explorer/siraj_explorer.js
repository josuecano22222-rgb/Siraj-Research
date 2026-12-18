// Keep aligned with record_icons.py SIRAJ_BUILD; appended to ?v= on CSS so
// new CSS ships without requiring a hard refresh.
const SIRAJ_EXPLORER_BUILD = '2026-12-18.v2.12.7.phase4.graph';

/** Error text that never stringifies raw objects ([object Object]). */
function sirajErrText(e) {
	if (e && typeof e.message === 'string' && e.message) return e.message;
	if (typeof e === 'string' && e) return e;
	if (e && e.status) return 'HTTP ' + e.status;
	return '';
}

function formatNetworkTotal(ns) {
	const relCount = Number((ns && ns.relationship_count) || 0);
	const outCount = Number((ns && ns.outbound_count) || 0);
	const rawIn = ns && ns.inbound_count;
	const capped = typeof rawIn === 'string' && /^\d+\+$/.test(rawIn);
	const inCount = capped ? parseInt(rawIn.slice(0, -1), 10) : (Number(rawIn) || 0);
	const total = relCount + outCount + inCount;
	return capped ? (total + '+') : String(total);
}

frappe.pages['siraj-explorer'].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __('SIRAJ Explorer'), single_column: true });
	new SirajExplorer(page);
};

class SirajExplorer {
	constructor(page) {
		this.page = page;
		this.root = $('<div class="siraj-explorer"></div>').appendTo(page.main);
		this.kind = 'geography';
		this.map = null;
		this.network = null;
		// All type colours/glyphs come from the global registry so every
		// surface (map, graph, deck, lists) stays consistent.
		this.colors = window.sirajColours || {};
		this.render();
	}

	escape(value) { return $('<div>').text(value == null ? '' : String(value)).html(); }
	id(node) { return JSON.stringify([node.doctype, node.name]); }
	t(label) { return this.escape(__(label)); }
	button(text, handler, primary = false) {
		const b = $('<button type="button" class="btn btn-sm"></button>').addClass(primary ? 'btn-primary' : 'btn-default').text(text);
		b.on('click', handler);
		return b;
	}
	async render() {
		if (this.downloadController) { this.downloadController.abort(); this.downloadController = null; }
		// Tear down prior observers/advanced overlays before removing the map
		// so refresh() does not fire against a removed Leaflet instance
		// (avoids "Map container is being reused by another instance" and
		// NaN LatLng cascades during tab switches).
		if (this._geoResizeObs) { this._geoResizeObs.disconnect(); this._geoResizeObs = null; }
		if (this.map && this.map._sirajAdvanced) { delete this.map._sirajAdvanced; }
		this._adv = null;
		if (this.map) {
			try { this.map.off(); this.map.remove(); } catch(_) {}
			this.map = null;
		}
		if (this.network) { this.network.destroy(); this.network = null; }
		const renderId = this.renderId = (this.renderId || 0) + 1;
		this.root.empty();
		const tabs = $('<div class="sx-tabs"></div>').appendTo(this.root);
		[['geography', __('Geographic map')], ['relationships', __('Relationship map')], ['structures', __('Structures')]].forEach(([key, title]) => {
			this.button(title, () => { this.kind = key; this.render(); }).toggleClass('active', this.kind === key).appendTo(tabs);
		});
		this.tools = $('<div class="sx-tools"></div>').appendTo(this.root);
		this.note = $('<div class="sx-note" role="status"></div>').text(__('Loading…')).appendTo(this.root);
		this.legend = $('<div class="sx-legend"></div>').appendTo(this.root);
		const layout = $('<div class="sx-layout"></div>').toggleClass('sx-layout-geo', this.kind === 'geography').toggleClass('sx-layout-relationships', this.kind === 'relationships').appendTo(this.root);
		this.rail = this.kind === 'relationships' ? $('<aside class="sx-atlas-rail"></aside>').appendTo(layout) : null;
		this.records = this.kind === 'geography' ? $('<aside class="sx-records"></aside>').appendTo(layout) : null;
		this.canvas = $('<div class="sx-canvas"></div>').appendTo(layout);
		this.aside = $('<aside class="sx-aside"></aside>').appendTo(layout);
		try {
			if (this.kind === 'structures') {
				await this.structures(renderId);
			} else if (this.kind === 'geography') {
				// A failing data endpoint must not prevent the local base map loading.
				let data = { points: [], edges: [], truncated: [], unavailable: false };
				try {
					const res = await frappe.call({ method: 'siraj_research.visualization.geographic_data' });
					if (res && res.message && typeof res.message === 'object') {
						data = Object.assign(data, res.message);
					}
					if (!Array.isArray(data.points)) data.points = [];
					if (!Array.isArray(data.edges))  data.edges  = [];
				} catch (error) {
					console.error('[SIRAJ Explorer] geographic_data failed:', error);
					data = { points: [], edges: [], truncated: [], unavailable: true, error: (error && error.exception) || (error && error.message) || String(error) };
				}
				if (renderId === this.renderId) await this.geography(data, renderId);
			} else {
				const res = await frappe.call({ method: 'siraj_research.visualization.relationship_data' });
				if (renderId === this.renderId) await this.relationships(res.message, renderId);
			}
		} catch (error) {
			if (renderId !== this.renderId) return;
			console.error('[SIRAJ Explorer] render failed:', error);
			this.note.addClass('sx-warning')
				.html(
					$('<div></div>').text(__('Unable to load the explorer.')).append(' ')
						.append($('<code style="font-size:11px;opacity:0.8"></code>').text(String((error && error.exception) || (error && error.message) || error)))
				);
			// Keep the layout skeleton intact so the user can retry rather than
			// seeing a crushed column.
			if (this.canvas && !this.canvas.children().length) {
				$('<div class="sx-empty-state"></div>')
					.css({padding:'48px', textAlign:'center', color:'var(--text-muted)'})
					.text(__('Map shell is ready but data failed to load.'))
					.appendTo(this.canvas);
			}
		}
	}
	warning(data) {
		if (data.truncated && (Array.isArray(data.truncated) ? data.truncated.length : data.truncated)) {
			return __('Results are limited to {0} visible records per type; the view is incomplete.', [data.limit]);
		}
		return '';
	}
	showDetails(title, rows, target) {
		this.aside.removeClass('sx-panel-hidden').empty();
		const head = $('<div class="sx-panel-head"></div>').appendTo(this.aside);
		$('<h4 style="margin:0"></h4>').text(title).appendTo(head);
		const actions = $('<div class="sx-panel-actions"></div>').appendTo(head);
		$('<button type="button" class="sx-panel-close"></button>').attr('aria-label', __('Close panel')).html('&times;')
			.on('click', () => { this.aside.addClass('sx-panel-hidden'); })
			.appendTo(actions);
		const body = $('<div class="sx-panel-body"></div>').appendTo(this.aside);
		const sec = $('<details class="sx-section" open="open"></details>').appendTo(body);
		const sum = $('<summary></summary>').appendTo(sec);
		sum.append('<span class="sx-section-caret"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg></span>');
		sum.append($('<span class="sx-section-label"></span>').text(title));
		const sbody = $('<div class="sx-section-body"></div>').appendTo(sec);
		const dl = $('<dl></dl>').appendTo(sbody);
		rows.forEach(([label, value]) => {
			if (value === null || value === undefined || value === '') return;
			$('<dt></dt>').text(label).appendTo(dl);
			$('<dd></dd>').attr('dir', 'auto').text(value).appendTo(dl);
		});
		if (target) $('<div style="margin-top:10px"></div>')
			.append(this.button(__('Open record'), () => frappe.set_route('Form', target.doctype, target.name), true).addClass('btn-primary btn-sm'))
			.append((window.sirajAudit ? this.button(__('History'), () => window.sirajAudit.open(target.doctype, target.name)) : $('<span></span>')).addClass('btn-sm').css('margin-left', '6px'))
			.appendTo(sbody);
		// Collapsible toggle
		sum.on('click', (ev) => { ev.preventDefault(); sec.attr('open') ? sec.removeAttr('open') : sec.attr('open','open'); });
	}
	showLegend(types, icons = null) {
		types.forEach(type => {
			const item = $('<span class="sx-legend-item"></span>').appendTo(this.legend);
			if (window.sirajIcons && window.sirajIcons.pin) {
				// Legend swatches are rendered as body-only circles (CSS hides the point).
				$(window.sirajIcons.pin(type, this.colors[type], 22)).addClass('sx-legend-pin').appendTo(item);
			} else if (window.sirajIcons && window.sirajIcons.svg) {
				const pin = $('<span class="sx-map-pin sx-legend-pin"></span>').css('background', this.colors[type]).appendTo(item);
				pin.html(window.sirajIcons.svg(type, {size:14}));
			} else if (icons && icons[type]) {
				$('<span class="sx-map-pin sx-legend-pin"></span>').css('background', this.colors[type]).html(icons[type]).appendTo(item);
			} else $('<i class="sx-pin-key"></i>').css('background', this.colors[type]).appendTo(item);
			item.append(document.createTextNode(__(type)));
		});
	}
	filterControls(types, onChange, host = this.tools) {
		const search = $('<input class="form-control input-sm" type="search">').attr('placeholder', __('Search records')).appendTo(host);
		const select = $('<select class="form-control input-sm"></select>').appendTo(host);
		$('<option value=""></option>').text(__('All types')).appendTo(select);
		types.forEach(type => $('<option></option>').val(type).text(__(type)).appendTo(select));
		search.on('input', () => onChange(search.val(), select.val()));
		select.on('change', () => onChange(search.val(), select.val()));
		return {search, select};
	}

	/**
	 * Open a polished "Add relationship" dialog that works from ANY surface
	 * (map, network graph, record panel). Pre-fills subject/object when
	 * supplied so drag-link and right-click flows can jump straight to the
	 * type + direction step. Supports all relatable DocTypes (not just the
	 * original Person/Institution/Place/Event/Source pentad).
	 */
	openAddRelationshipDialog(subject, object, opts = {}) {
		const ENDPOINT_TYPES = ['Person','Institution','Place','Siraj Event','Source','Military Unit','Operational Deployment'];
		const makeNode = (ref) => ref && ref.doctype && ref.name ? ref : null;
		const subj = makeNode(subject);
		const obj  = makeNode(object);
		const prefType = opts.prefillType || '';

		const fields = [
			{ fieldname:'subject_type', label:__('From type'), fieldtype:'Select',
				options: ENDPOINT_TYPES.join('\n'), reqd:1, default: subj && subj.doctype, read_only: !!subj },
			{ fieldname:'subject', label:__('From'), fieldtype:'Link',
				options: (subj && subj.doctype) || 'Person', reqd:1, default: subj && subj.name, read_only: !!subj },
			{ fieldname:'relationship_type', label:__('Relationship type'), fieldtype:'Link', options:'Relationship Type', reqd:1, default: prefType },
			{ fieldname:'direction', label:__('Direction'), fieldtype:'Select',
				options:'Directed\nSymmetric', default:'Directed' },
			{ fieldname:'object_type', label:__('To type'), fieldtype:'Select',
				options: ENDPOINT_TYPES.join('\n'), reqd:1, default: obj && obj.doctype, read_only: !!obj },
			{ fieldname:'object', label:__('To'), fieldtype:'Link',
				options: (obj && obj.doctype) || 'Person', reqd:1, default: obj && obj.name, read_only: !!obj },
			{ fieldname:'is_current', label:__('Ongoing'), fieldtype:'Check', default:1 },
			{ fieldname:'start_date', label:__('Start date'), fieldtype:'Date' },
			{ fieldname:'end_date', label:__('End date'), fieldtype:'Date' },
			{ fieldname:'description', label:__('Note'), fieldtype:'Small Text' },
			// Derived from the From record: relationships may never cross
			// Data Groups (HD-4), so this is read-only, not a free choice.
			// A-33: FieldGroup applies df.default asynchronously after the
			// constructor returns, and the prefilled subject is read-only so
			// its 'change' event never fires — without a df default the dialog
			// opened with a blank required Data Group (live report). Boot
			// always carries the fixed default (A-30/A-32); seed it through
			// the same path as the other field defaults.
			{ fieldname:'data_group', label:__('Data Group'), fieldtype:'Link', options:'Data Group', reqd:1, read_only:1,
				default: (frappe.boot && frappe.boot.siraj_default_data_group) || '' },
		];
		const dlg = new frappe.ui.Dialog({
			title: subj && obj
				? __('Add relationship: {0} → {1}', [subj.label || subj.name, obj.label || obj.name])
				: (subj ? __('Add relationship from {0}', [subj.label || subj.name]) : __('Add relationship')),
			fields,
			primary_action_label: __('Save relationship'),
			primary_action: async vals => {
				try {
					if (!ENDPOINT_TYPES.includes(vals.subject_type) || !ENDPOINT_TYPES.includes(vals.object_type)) {
						frappe.msgprint(__('Invalid endpoint type')); return;
					}
					if (vals.subject === vals.object && vals.subject_type === vals.object_type) {
						frappe.msgprint(__('A record cannot relate to itself.')); return;
					}
					const doc = frappe.model.get_new_doc('Relationship');
					doc.subject_type = vals.subject_type; doc.subject = vals.subject;
					doc.object_type  = vals.object_type;  doc.object  = vals.object;
					doc.relationship_type = vals.relationship_type;
					doc.direction = vals.direction;
					doc.is_current = vals.is_current ? 1 : 0;
					doc.start_date = vals.start_date; doc.end_date = vals.end_date;
					doc.description = vals.description;
			// HD-4: the Relationship must carry its Data Group — the
			// Explorer dialog used to omit it, so the server (correctly)
			// rejected every insert with a blank-source validation error.
			doc.data_group = vals.data_group || '';
					await frappe.call({ method:'frappe.client.insert', args:{doc} });
					frappe.show_alert({ message:__('Relationship created'), indicator:'green' });
					dlg.hide();
					if (typeof opts.onSaved === 'function') opts.onSaved(doc);
				} catch(e) {
					const em = sirajErrText(e);
					if (em) frappe.msgprint(__('Could not save: {0}', [em]));
				}
			}
		});
		// Wire Link→Options refresh when the type Select changes.
		const wireType = (typeField, linkField) => {
			const tf = dlg.get_field(typeField);
			if (tf && tf.$input) tf.$input.on('change', () => {
				const dt = dlg.get_value(typeField);
				if (dt && dlg.fields_dict[linkField]) {
					dlg.fields_dict[linkField].df.options = dt;
					dlg.fields_dict[linkField].refresh();
				}
			});
		};
		wireType('subject_type','subject');
		wireType('object_type','object');
		// The relationship joins the From record's group, so derive it
		// from the subject (the server rejects any other value anyway).
		// HD-4: the relationship must sit in the From record's group. When
		// the subject has no group yet, fall back to the single fixed
		// default (A-30) so the required read-only field is never blank.
		const syncDataGroup = async () => {
			let g = '';
			const dt = dlg.get_value('subject_type');
			const nm = dlg.get_value('subject');
			if (dt && nm) {
				try {
					const r = await frappe.db.get_value(dt, nm, 'data_group');
					g = (r && r.message && r.message.data_group) || '';
				} catch (err) { /* unreadable subject — fall through to the default */ }
			}
			if (!g) g = (frappe.boot && frappe.boot.siraj_default_data_group) || '';
			if (g) dlg.set_value('data_group', g);
		};
		// A-33: the old synchronous subject check always saw '' (df.default
		// lands in a microtask after construction) and the read-only subject
		// never fires 'change', so this routine never ran at all. Run it
		// unconditionally — the boot fallback fills the field immediately —
		// and re-run after the async defaults settle so the subject's own
		// group wins over the boot default (HD-4).
		syncDataGroup();
		setTimeout(syncDataGroup, 0);
		if (dlg.fields_dict.subject && dlg.fields_dict.subject.$input) {
			dlg.fields_dict.subject.$input.on('change', syncDataGroup);
		}
		dlg.show();
		return dlg;
	}

	/**
	 * Build a searchable multi-select "center on records" combobox.
	 *
	 * Drop-in replacement for the plain <select> that used to list only
	 * Person/Institution. Supports:
	 *   - type-ahead search across label, name, and doctype
	 *   - grouped rendering by DocType with coloured glyphs per item
	 *   - multi-selection (multiple centers = BFS from the union)
	 *   - keyboard nav (arrows / Enter to select / Backspace to remove / Esc)
	 *   - accessible: proper role=combobox/listbox/option, aria-activedescendant,
	 *     translated placeholder/labels, focus management
	 *
	 * items: [{ id, label, sub, doctype }] where id is the stable string id used
	 * in the graph (JSON.stringify([doctype,name])).
	 *
	 * onChange(ids: string[]) called whenever the selection changes.
	 */
	centerPicker(items, onChange, host = this.tools) {
		const PLACEHOLDER = __('Center on a person, place or unit…');
		const I18N = {
			clear: __('Clear centers'),
			count: n => __('{0} selected', [n]),
			noMatches: __('No matches'),
			nMore: n => __('+{0} more', [n]),
		};
		const groupOrder = ['Person', 'Institution', 'Place', 'Military Unit', 'Operational Deployment', 'Siraj Event', 'Source'];
		const glyph = (doctype, size) => {
			const c = this.colors && this.colors[doctype] ? this.colors[doctype] : '#6a7a7e';
			const s = size || 14;
			const g = (window.sirajIcons && window.sirajIcons.svg)
				? window.sirajIcons.svg(doctype, {size: Math.round(s * 0.7)})
				: '';
			return `<span class="sx-pick-glyph" style="background:${c}">${g}</span>`;
		};

		const wrap = $('<div class="sx-center-picker" role="group" aria-label="' + __('Center on records') + '"></div>').appendTo(host);
		const control = $('<div class="sx-pick-control" tabindex="0"></div>').attr({'aria-haspopup':'listbox','aria-expanded':'false','aria-label': PLACEHOLDER}).appendTo(wrap);
		const tags = $('<span class="sx-pick-tags"></span>').appendTo(control);
		const input = $('<input type="text" class="sx-pick-input" autocomplete="off">').attr('placeholder', PLACEHOLDER).appendTo(control);
		const clearBtn = $('<button type="button" class="sx-pick-clear" aria-label="' + __('Clear centers') + '">&times;</button>').hide().appendTo(control);
		const menu = $('<div class="sx-pick-menu" role="listbox" aria-multiselectable="true" hidden></div>').appendTo(wrap);
		const status = $('<span class="sx-pick-status" aria-live="polite"></span>').appendTo(wrap);

		const selected = new Set();
		let term = '', activeIndex = -1, visibleItems = [];

		const itemById = new Map(items.map(it => [it.id, it]));

		const close = () => {
			menu.attr('hidden', 'hidden');
			control.attr('aria-expanded', 'false');
			activeIndex = -1;
		};
		const open = () => {
			menu.removeAttr('hidden');
			control.attr('aria-expanded', 'true');
			renderMenu();
		};
		const renderTags = () => {
			tags.empty();
			[...selected].slice(0, 4).forEach(id => {
				const it = itemById.get(id);
				if (!it) return;
				const tag = $('<span class="sx-pick-tag"></span>')
					.attr('data-id', id)
					.append(glyph(it.doctype, 12))
					.append($('<span class="sx-pick-tag-label"></span>').text(it.label))
					.appendTo(tags);
				$('<button type="button" class="sx-pick-tag-x" aria-label="' + __('Remove {0}', [it.label]) + '">&times;</button>')
					.on('click', e => { e.stopPropagation(); selected.delete(id); renderTags(); fire(); input.focus(); })
					.appendTo(tag);
			});
			if (selected.size > 4) {
				$('<span class="sx-pick-more"></span>').text(I18N.nMore(selected.size - 4)).appendTo(tags);
			}
			clearBtn.toggle(selected.size > 0);
			input.attr('placeholder', selected.size ? '' : PLACEHOLDER);
			status.text(selected.size ? I18N.count(selected.size) : '');
		};
		const fire = () => {
			renderTags();
			onChange([...selected]);
		};

		const renderMenu = () => {
			const q = term.trim().toLocaleLowerCase();
			const filtered = q
				? items.filter(it => (it.label + ' ' + (it.sub || '') + ' ' + it.doctype).toLocaleLowerCase().includes(q))
				: items;
			// Group filtered items by doctype, stable order.
			const groups = new Map();
			filtered.forEach(it => {
				if (!groups.has(it.doctype)) groups.set(it.doctype, []);
				groups.get(it.doctype).push(it);
			});
			menu.empty();
			visibleItems = [];
			const order = [...groupOrder.filter(t => groups.has(t)), ...[...groups.keys()].filter(t => !groupOrder.includes(t))];
			order.forEach(dt => {
				const grp = $('<div class="sx-pick-group" role="group"></div>').attr('aria-label', __(dt)).appendTo(menu);
				$('<div class="sx-pick-group-label"></div>').html(glyph(dt, 12) + '<span>' + __(dt) + '</span>').appendTo(grp);
				const list = $('<div class="sx-pick-list"></div>').appendTo(grp);
				groups.get(dt).slice(0, 50).forEach(it => {
					visibleItems.push(it.id);
					const opt = $('<div class="sx-pick-option" role="option"></div>')
						.attr({
							'data-id': it.id,
							'aria-selected': selected.has(it.id) ? 'true' : 'false',
							'id': 'sx-pick-opt-' + visibleItems.length,
							tabindex: '-1',
						})
						.append(glyph(it.doctype, 16))
						.append($('<span class="sx-pick-opt-main"></span>')
							.append($('<span class="sx-pick-opt-label"></span>').text(it.label))
							.append(it.sub ? $('<span class="sx-pick-opt-sub"></span>').text(it.sub) : [])
						)
						.append($('<span class="sx-pick-opt-check" aria-hidden="true"></span>').html(selected.has(it.id) ? '&#10003;' : ''))
						.on('click', e => {
							e.stopPropagation();
							toggle(it.id);
							input.focus();
						})
						.on('mouseenter', () => setActive(visibleItems.indexOf(it.id)))
						.appendTo(list);
				});
			});
			if (!visibleItems.length) {
				$('<div class="sx-pick-empty"></div>').text(I18N.noMatches).appendTo(menu);
			}
			if (activeIndex < 0 || activeIndex >= visibleItems.length) activeIndex = visibleItems.length ? 0 : -1;
			highlight();
		};
		const highlight = () => {
			menu.find('.sx-pick-option').removeClass('is-active').removeAttr('aria-selected');
			menu.find('.sx-pick-option').each(function () {
				const id = $(this).attr('data-id');
				$(this).attr('aria-selected', selected.has(id) ? 'true' : 'false');
			});
			if (activeIndex >= 0 && visibleItems[activeIndex]) {
				const el = menu.find('.sx-pick-option[data-id="' + cssEscape(visibleItems[activeIndex]) + '"]');
				el.addClass('is-active');
				control.attr('aria-activedescendant', el.attr('id'));
				// scroll into view if needed
				const top = el.position().top - menu.position().top;
				if (top < 0 || top + el.outerHeight() > menu.innerHeight()) {
					menu.scrollTop(menu.scrollTop() + top - (menu.innerHeight() - el.outerHeight()) / 2);
				}
			} else {
				control.removeAttr('aria-activedescendant');
			}
		};
		const cssEscape = s => String(s).replace(/([ #;?&,.+*~':"!^$[\]()=>|/@])/g, '\\$1');
		const setActive = idx => { activeIndex = idx; highlight(); };
		const toggle = id => {
			if (selected.has(id)) selected.delete(id); else selected.add(id);
			fire();
			renderMenu();
		};

		input.on('input', () => { term = input.val(); open(); activeIndex = 0; });
		input.on('focus', () => { if (menu.attr('hidden')) open(); });
		input.on('keydown', e => {
			if (e.key === 'ArrowDown') { e.preventDefault(); open(); if (activeIndex < visibleItems.length - 1) setActive(activeIndex + 1); }
			else if (e.key === 'ArrowUp') { e.preventDefault(); if (activeIndex > 0) setActive(activeIndex - 1); }
			else if (e.key === 'Enter') {
				e.preventDefault();
				if (activeIndex >= 0 && visibleItems[activeIndex]) toggle(visibleItems[activeIndex]);
			} else if (e.key === 'Backspace' && term === '' && selected.size) {
				const last = [...selected].pop();
				selected.delete(last); fire(); renderMenu();
			} else if (e.key === 'Escape') { e.preventDefault(); close(); }
		});
		control.on('click', () => input.focus());
		clearBtn.on('click', e => { e.stopPropagation(); selected.clear(); fire(); renderMenu(); input.focus(); });
		$(document).on('mousedown.sxPick' + (window.__sxPickSeq = (window.__sxPickSeq||0)+1), e => {
			if (!wrap[0].contains(e.target)) close();
		});

		// Public API
		return {
			wrap,
			get: () => [...selected],
			set: ids => {
				selected.clear();
				(ids || []).filter(id => itemById.has(id)).forEach(id => selected.add(id));
				fire();
				if (menu.is(':visible')) renderMenu();
			},
			addItem: it => { if (!itemById.has(it.id)) { items.push(it); itemById.set(it.id, it); if (menu.is(':visible')) renderMenu(); } },
		};
	}
	async geography(data, renderId) {
		try {
		// Require the shared map assets this page needs. In page contexts (like
		// /app/siraj-explorer) app_include_js load order is not guaranteed to
		// have completed by the time page JS runs, so we list them explicitly.
		//
		// Leaflet and its cluster plugin are NOT in this list: frappe.require
		// runs the list through Promise.all, so it never guaranteed that
		// leaflet.js executed before leaflet.markercluster.js. They are leased
		// below instead (see siraj-map/siraj-leaflet-loader.js).
		//
		// NOTE: siraj-map-advanced.js is loaded in the bundle (app_include_js)
		// — we don't require it again here; its CSS is listed because it's
		// only in app_include_css and page-level loads can race that list.
		await frappe.require([
			'/assets/siraj_research/vendor/leaflet/leaflet.css',
			'/assets/siraj_research/vendor/topojson/topojson-client.min.js',
			'/assets/siraj_research/js/siraj-map-kit.js',
			'/assets/siraj_research/js/siraj-map-toolbar.js',
			'/assets/siraj_research/js/siraj-basemap.js',
			'/assets/siraj_research/js/siraj-map-search.js',
			'/assets/siraj_research/js/siraj-panel-collapse.js',
			'/assets/siraj_research/js/siraj-records-view.js',
			'/assets/siraj_research/css/siraj-map-search.css',
			'/assets/siraj_research/css/siraj-map-toolbar.css',
			'/assets/siraj_research/css/siraj-map-advanced.css',
			'/assets/siraj_research/css/siraj-icons.css',
			'/assets/siraj_research/css/siraj_explorer.css',
		]);
		// Leaflet + marker cluster: strictly ordered, and never fatal. `L`
		// below shadows the global so every helper in this method uses the
		// build the plugin actually attached to.
		const lease = await (window.SirajLeaflet && window.SirajLeaflet.ensure
			? window.SirajLeaflet.ensure()
			: (async () => {
				// Older app bundle without the lease: keep the order explicit.
				await frappe.require(['/assets/siraj_research/vendor/leaflet/leaflet.js']);
				await frappe.require(['/assets/siraj_research/vendor/leaflet-markercluster/leaflet.markercluster.js']);
				return { leaflet: window.L, cluster: !!(window.L && window.L.markerClusterGroup) };
			})());
		const L = lease.leaflet;
		// The app bundle may have evaluated the toolbar while Frappe's own
		// Leaflet (or another page's build) owned window.L. SirajLeaflet.ensure()
		// leases our vendored Leaflet 1.9.4 and can replace that global, which
		// also replaces its L.control registry. Bind the toolbar to this exact
		// leased instance before constructing the map or any toolbar consumers.
		if (window.SirajMapToolbar && typeof window.SirajMapToolbar.install === 'function') {
			window.SirajMapToolbar.install(L);
		}
		if (!L.control || typeof L.control.sirajToolbar !== 'function') {
			throw new Error('SIRAJ map toolbar did not install on leased Leaflet ' + (L.version || '(unknown version)'));
		}
		// MarkerCluster CSS files are not shipped in vendor/; inject minimal
		// rules so cluster icons size correctly (without the official CSS the
		// cluster divs collapse to 0x0 and pins never appear).
		if (!document.getElementById('sx-mc-style')) {
			const st = document.createElement('style');
			st.id = 'sx-mc-style';
			st.textContent = [
				'.leaflet-cluster-anim .leaflet-marker-icon,.leaflet-cluster-anim .leaflet-marker-shadow{-webkit-transition:-webkit-transform 0.3s ease-out;-moz-transition:-moz-transform 0.3s ease-out;-o-transition:-o-transform 0.3s ease-out;transition:transform 0.3s ease-out;}',
				'.marker-cluster{background-clip:padding-box;border-radius:20px;background:rgba(18,106,104,0.32)!important;}',
				'.marker-cluster div{width:30px;height:30px;margin-left:5px;margin-top:5px;text-align:center;border-radius:15px;font:12px "Helvetica Neue",Arial,Helvetica,sans-serif;font-weight:bold;color:#fff;line-height:30px;background:#126a68!important;}',
				'.marker-cluster span{line-height:30px;}',
			].join('\n');
			document.head.appendChild(st);
		}
		if (renderId !== this.renderId) return;
		const Kit = window.SirajMapKit;

		// Defer L.map creation until the canvas has a non-zero size. Leaflet
		// records container.offsetWidth/Height in _initContainer and uses
		// those cached values to project LatLng to pixels and to size every
		// pane; if we call L.map() while the canvas is 0x0 (e.g. before the
		// CSS grid column has laid out, or while the section is collapsed),
		// all tiles and markers are projected to pixel (0,0) and never paint
		// even after later invalidateSize calls. Waiting for size >= 20x20
		// before constructing the map avoids the problem entirely.
		await new Promise(resolve => {
			const tryInit = delay => {
				if (renderId !== this.renderId) return resolve();
				const el = this.canvas[0];
				if (el && el.clientWidth > 20 && el.clientHeight > 20) return resolve();
				if (delay > 1500) return resolve(); // give up after 1.5s; Leaflet will init at whatever size it has
				setTimeout(() => tryInit(delay * 2), delay);
			};
			tryInit(10);
			// Also listen for resize so we wake up as soon as layout settles
			requestAnimationFrame(() => tryInit(20));
		});
		if (renderId !== this.renderId) return;

		const map = this.map = L.map(this.canvas[0], {
			worldCopyJump: true, preferCanvas: true,
			minZoom: 0, maxZoom: 22, zoomAnimation: false, zoomControl: false,
			zoomSnap: 0.25,
			autoPanPadding: [60, 60],  // keep pins inside canvas (containers are overflow:hidden)
		});
		const initCenter = [33.3152, 44.3661], initZoom = 4;
		map.setView(initCenter, initZoom);
		console.info('[SIRAJ] geography map init size:', map.getSize(), 'canvas:', this.canvas[0].clientWidth+'x'+this.canvas[0].clientHeight);
		L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map);
		const dms = (value, latitude) => {
			const n = Number(value), tenths = Math.round(Math.abs(n) * 36000);
			const d = Math.floor(tenths/36000), m = Math.floor((tenths%36000)/600), s = ((tenths%600)/10).toFixed(1);
			return d + '° ' + m + '′ ' + s + '″ ' + (latitude ? (n<0?'S':'N') : (n<0?'W':'E'));
		};
		const mapStatus = (text, warn) => {
			if (this.toolbar) this.toolbar.status(text, warn ? 'warning' : null);
			if (this.note) this.note.text(text).toggleClass('sx-warning', !!warn);
		};
		let offlineLayer = null, onlineLayer = null, overlayLayer = null, selectedCircle = null;
		// Natural Earth low-detail polygons (offline) — shown underneath
		// the server-cached tile layer as a permanent land/ocean reference.
		try {
			const response = await fetch('/assets/siraj_research/vendor/world-atlas/countries-110m.json');
			if (response.ok) {
				const world = await response.json();
				if (renderId === this.renderId) {
					offlineLayer = L.geoJSON(topojson.feature(world, world.objects.countries), {
						interactive: false, style: { color:'#a4b4a8', weight:0.7, fillColor:'#e8e4cf', fillOpacity:1 }
					});
					map.attributionControl.addAttribution('Natural Earth / world-atlas');
				}
			}
		} catch (err) { console.warn('[SIRAJ] Natural Earth polygons unavailable:', err); }
		// Server-managed tile layer. Choice is configured in Geo Settings;
		// all tile traffic is proxied + cached on the server so maps keep
		// working when the server itself is offline from the internet.
		let layerCfg = { layer: null };
		let standardLayer = null, standardOverlay = null;
		try {
			const res = await frappe.call({ method: 'siraj_research.tile_cache.active_layer', type: 'GET' });
			if (res && res.message) layerCfg = res.message;
		} catch (err) { console.warn('[SIRAJ] active_layer call failed:', err); }
		if (renderId !== this.renderId) return;
		if (layerCfg && layerCfg.layer && layerCfg.url) {
			try {
				const minZ = (layerCfg.minZoom != null) ? layerCfg.minZoom : 0;
				const maxZ = layerCfg.maxZoom || 19;
				// The offline pack stops at the depth that was actually
				// downloaded. Overzoom from there instead of requesting tiles
				// that will 404 and leave blank squares.
				const nativeZ = Math.min(maxZ, layerCfg.maxNativeZoom || maxZ);
				const overlayNativeZ = Math.min(maxZ, layerCfg.overlayMaxNativeZoom || nativeZ);
				map.options.minZoom = minZ;
				map.options.maxZoom = 22;
				standardLayer = onlineLayer = L.tileLayer(layerCfg.url, {
					minZoom: minZ, maxZoom: maxZ, maxNativeZoom: nativeZ,
					attribution: layerCfg.attribution || '',
				});
				if (layerCfg.overlayUrl) {
					standardOverlay = overlayLayer = L.tileLayer(layerCfg.overlayUrl, {
						minZoom: minZ, maxZoom: maxZ, maxNativeZoom: overlayNativeZ,
						pane: 'overlayPane',
					});
				}
				if (layerCfg.caps) window.sirajTileCaps = layerCfg.caps;
				if (layerCfg.attribution) map.attributionControl.addAttribution(layerCfg.attribution);
			} catch (e) {
				console.error('[SIRAJ] cached tile layer failed:', e);
			}
		}
		// Stash references so the basemap controller (built after toolbar
		// init) can pick up the standard + offline layers.
		this._basemapInit = { offlineLayer, standardLayer: standardLayer || null, standardOverlay: standardOverlay || null, statusFn: mapStatus };
		// Icons — teardrop pin anchored at the tip (bottom center).
		const pinH = s => Math.round(s * 1.15);
		const pointIcon = (p, opts) => {
			const s = 36;
			return L.divIcon({
				className: 'sx-pin-wrapper',
				iconSize: [s, pinH(s)],
				iconAnchor: [s/2, pinH(s)],  // tip sits exactly on coordinate
				popupAnchor: [0, -Math.round(s*0.8)],
				tooltipAnchor: [0, -Math.round(s*0.5)],
				html: window.sirajIcons.pin(p.doctype, this.colors[p.doctype], s, opts || {}),
			});
		};
		const itemGlyph = (doctype, size) => {
			const c = this.colors[doctype] || '#6a7a7e';
			const s = size || 12;
			const pad = Math.ceil(s/3);
			const g = (window.sirajIcons && window.sirajIcons.svg) ? window.sirajIcons.svg(doctype, {size: Math.round(s*0.7)}) : '';
			return `<span class="sx-item-glyph" style="background:${c};width:${s+pad}px;height:${s+pad}px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;color:#fff">${g}</span>`;
		};
		const types = [...new Set(data.points.map(p => p.doctype))];
		this.showLegend(types, window.sirajIcons ? window.sirajIcons.types : null);
		let clustered = true, overlayEnabled = false, currentPoints = [], listLimit = 100;
		// Set by the records section once it exists; called by selection so the
		// list can mark and reveal the row that was just picked on the map.
		// Declared here so `typeof` never meets a binding in its temporal dead zone.
		let syncRecordSelection = () => {};
		const pointsById = new Map();
		data.points.forEach(p => pointsById.set(this.id(p), p));

		// Geography uses a two-column grid (full-width canvas + details aside),
		// hiding the legacy sx-records left column since records now live in the
		// in-map app panel. The previous 3-column grid with a hidden column was
		// leaving a 220px crushed gap (S4).
		this.root.find('.sx-layout').addClass('sx-no-records').removeClass('sx-no-details');
		if (this.records) this.records.hide();
		// ------ App panel (records + filters + export) — overlay over the map canvas ------
		const appPanel = $('<div class="sx-app-panel"></div>');
		// One scroll region inside the shell. Tools sit above it, so nothing
		// can slide over a section header, and the sections stack inside a box
		// with a definite height instead of spilling out of a shrinking one.
		const panelScroll = $('<div class="sx-panel-scroll"></div>').appendTo(appPanel);
		// Filled in once the panel is in the DOM; renderFilters() reports the
		// record count into the section header through it.
		let collapseApi = null;

		// --- Shared filter state (SirajFilters) ---
		const Filters = window.SirajFilters;
		// One-time migration: strip any stale "#sf=..." hash left by the earlier
		// buggy build so the page loads instead of "Page not found".
		if (Filters.migrateLegacyHash) Filters.migrateLegacyHash();
		const FILTER_PAGE = 'siraj-explorer.geography';
		// Sort choice is a view preference, like the filter state: local only.
		const RECORD_SORT_KEY = FILTER_PAGE + '.record-sort';
		let filterState = Filters.initialState(types, FILTER_PAGE);
		const filterStore = Filters.createStore(filterState);
		// ------ Advanced search (coordinates · regions · places · records) ------
		const searchSection = $('<div class="sx-app-section" data-sx-collapse-id="search"></div>').appendTo(panelScroll);
		$('<h5></h5>').text(__('Advanced search')).appendTo(searchSection);
		const searchHost = $('<div></div>').appendTo(searchSection);
		const searchLayer = L.layerGroup().addTo(map);
		const searchStatus = (text, warn) => mapStatus(text, warn);
		const searchPopup = (titleText) => {
			const box = $('<div class="siraj-search-popup"></div>');
			if (titleText) $('<b></b>').text(titleText).appendTo(box);
			return box;
		};
		const searchCoordsLine = (latStr, lonStr) =>
			$('<div class="sms-pop-coords"></div>').text(latStr + ', ' + lonStr);
		const jumpToSearchResult = (group, item) => {
			searchLayer.clearLayers();
			const Search = window.SirajMapSearch;
			if (group === 'coordinate') {
				const disp = Search.coordinateDisplay(item);
				if (disp.error) {
					searchStatus(Search.coordinateErrorText(disp.error, (s) => __(s)), true);
					return;
				}
				// Leaflet needs floats to move the viewport; the popup shows
				// the exact strings. Rendering only — never stored.
				const la = Number(item.lat), lo = Number(item.lon);
				map.flyTo([la, lo], 16);
				const dot = L.circleMarker([la, lo], {
					radius: 7, color: '#126a68', weight: 2, fillColor: '#1b7f88', fillOpacity: 0.9,
				}).addTo(searchLayer);
				const box = searchPopup(__('Coordinates'));
				searchCoordsLine(item.lat, item.lon).appendTo(box);
				$('<div class="sms-pop-coords"></div>')
					.text(dms(item.lat, true) + '  ·  ' + dms(item.lon, false)).appendTo(box);
				if (item.input && item.input !== (item.lat + ', ' + item.lon)) {
					$('<div class="sms-pop-chain"></div>').text(__('Input: {0}', [item.input])).appendTo(box);
				}
				if (item.lat_fraction) {
					$('<div class="sms-pop-chain"></div>')
						.text(__('Exact fractions: {0} · {1}', [item.lat_fraction, item.lon_fraction]))
						.appendTo(box);
				}
				const resolveBtn = $('<button type="button" class="btn btn-xs btn-default" style="margin-top:6px"></button>')
					.text(__('Resolve hierarchy'))
					.appendTo(box)
					.on('click', async () => {
						resolveBtn.prop('disabled', true).text(__('Resolving…'));
						try {
							const r = await frappe.call({
								method: 'siraj_research.api.geo_resolve.resolve_point',
								args: { latitude: item.lat, longitude: item.lon },
							});
							const res = (r && r.message) || {};
							const chain = res.admin_chain || {};
							const order = ['country', 'governorate', 'district', 'municipality', 'village', 'community'];
							const names = order.map((k) => chain[k]).filter(Boolean)
								.map((e) => e.name_en || e.name_ar || e.pcode || '');
							const line = names.length ? names.join(' → ') : __('No hierarchy for this point');
							$('<div class="sms-pop-chain"></div>').text(line).appendTo(box);
							resolveBtn.remove();
							dot.setPopupContent(box[0]);
						} catch (e) {
							resolveBtn.prop('disabled', false).text(__('Resolve hierarchy'));
							searchStatus(__('Could not resolve this point'), true);
						}
					});
				dot.bindPopup(box[0]).openPopup();
				searchStatus(__('Coordinates: {0}', [item.lat + ', ' + item.lon]));
				return;
			}
			if (group === 'regions') {
				const title = Search.regionTitle(item);
				const hasBbox = Array.isArray(item.bbox) && item.bbox.every((v) => v != null);
				const hasCentroid = Array.isArray(item.centroid) && item.centroid[0] != null && item.centroid[1] != null;
				if (!hasBbox && !hasCentroid) {
					searchStatus(__('No coordinates recorded for {0}', [title]), true);
					return;
				}
				let anchor;
				if (hasBbox) {
					const bounds = L.latLngBounds(
						[Number(item.bbox[0]), Number(item.bbox[1])],
						[Number(item.bbox[2]), Number(item.bbox[3])],
					);
					L.rectangle(bounds, { color: '#126a68', weight: 1.5, dashArray: '5 4', fill: false })
						.addTo(searchLayer);
					map.fitBounds(bounds, { padding: [60, 60], maxZoom: 14 });
					anchor = bounds.getCenter();
				} else {
					anchor = [Number(item.centroid[0]), Number(item.centroid[1])];
					map.flyTo(anchor, 12);
				}
				const dot = L.circleMarker(anchor, {
					radius: 6, color: '#126a68', weight: 2, fillColor: '#1b7f88', fillOpacity: 0.9,
				}).addTo(searchLayer);
				const box = searchPopup((item.name_en || item.name_ar || ''));
				if (item.name_en && item.name_ar) {
					$('<div></div>').text(item.name_ar).appendTo(box);
				}
				const bits = [];
				if (item.level_name) bits.push(__(item.level_name));
				if (item.pcode) bits.push(item.pcode);
				if (item.source) bits.push(item.source === 'boundary' ? __('Boundary dataset') : __('Hierarchy registry'));
				$('<div class="sms-pop-chain"></div>').text(bits.join(' · ')).appendTo(box);
				if (Array.isArray(item.chain) && item.chain.length > 1) {
					const parents = item.chain.slice(1).reverse()
						.map((c) => c.name_en || c.name_ar || c.pcode || '');
					if (parents.length) {
						$('<div class="sms-pop-chain"></div>').text(parents.join(' → ')).appendTo(box);
					}
				}
				if (hasCentroid) searchCoordsLine(item.centroid[0], item.centroid[1]).appendTo(box);
				dot.bindPopup(box[0]).openPopup();
				searchStatus(__('Jumped to {0}', [title]));
				return;
			}
			if (group === 'places') {
				const title = Search.placeTitle(item);
				const latStr = item.point && item.point[0], lonStr = item.point && item.point[1];
				if (!latStr || !lonStr) {
					searchStatus(__('No coordinates recorded for {0}', [title]), true);
					return;
				}
				const la = Number(latStr), lo = Number(lonStr);
				map.flyTo([la, lo], 14);
				const dot = L.circleMarker([la, lo], {
					radius: 6, color: '#8a6d3b', weight: 2, fillColor: '#b8952f', fillOpacity: 0.9,
				}).addTo(searchLayer);
				const box = searchPopup(title);
				if (item.name_en && item.name_ar) $('<div></div>').text(item.name_ar).appendTo(box);
				const bits = [];
				if (item.feature_code) bits.push(item.feature_code);
				if (item.pcode) bits.push(item.pcode);
				if (bits.length) $('<div class="sms-pop-chain"></div>').text(bits.join(' · ')).appendTo(box);
				searchCoordsLine(latStr, lonStr).appendTo(box);
				dot.bindPopup(box[0]).openPopup();
				searchStatus(__('Jumped to {0}', [title]));
				return;
			}
			if (group === 'records') {
				const title = Search.recordTitle(item);
				const latStr = item.point && item.point[0], lonStr = item.point && item.point[1];
				if (!latStr || !lonStr) {
					searchStatus(__('No coordinates recorded for {0}', [title]), true);
					return;
				}
				const la = Number(latStr), lo = Number(lonStr);
				map.flyTo([la, lo], 14);
				const dot = L.circleMarker([la, lo], {
					radius: 7, color: '#7a4fa3', weight: 2, fillColor: '#9468c4', fillOpacity: 0.9,
				}).addTo(searchLayer);
				const box = searchPopup(title);
				$('<div class="sms-pop-chain"></div>').text(__(item.doctype)).appendTo(box);
				searchCoordsLine(latStr, lonStr).appendTo(box);
				$('<button type="button" class="btn btn-xs btn-default" style="margin-top:6px"></button>')
					.text(__('Open record'))
					.appendTo(box)
					.on('click', () => frappe.set_route('Form', item.doctype, item.name));
				dot.bindPopup(box[0]).openPopup();
				searchStatus(__('Jumped to {0}', [title]));
				return;
			}
		};
		if (window.SirajMapSearch) {
			try {
				window.SirajMapSearch.mount(searchHost[0], {
				onJump: jumpToSearchResult,
				// Viewport for "search this area": bounds are query params,
				// not stored data — passed through verbatim, never rounded.
				getBounds: () => {
					const b = map.getBounds();
					return {
						min_lat: b.getSouth(), min_lon: b.getWest(),
						max_lat: b.getNorth(), max_lon: b.getEast(),
					};
				},
				});
			} catch (searchErr) {
				// The map and panels must survive a search-widget failure.
				console.error('[SIRAJ] map search mount failed:', searchErr);
				searchSection.hide();
			}
		} else {
			searchSection.hide();
		}

		const recSection = $('<div class="sx-app-section" data-sx-collapse-id="records"></div>').appendTo(panelScroll);
		const recordHeading = $('<h5></h5>').text(__('Mapped records')).appendTo(recSection);
		// Kept out of the body on purpose: the same sentence is the section
		// header's summary now, and repeating it costs a line of a panel that
		// has none to spare. Still updated by renderFilters() below.
		const activeFilterBar = $('<div class="siraj-filter-bar"></div>');
		const searchBox = $('<input type="search" class="form-control input-sm" style="width:100%;box-sizing:border-box;margin-bottom:6px" placeholder="' + __('Search records') + '" aria-label="' + __('Search records') + '">').appendTo(recSection);
		const presetRow = $('<div class="siraj-preset-row" style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px"></div>').appendTo(recSection);
		const chipRow = $('<div class="siraj-chip-row" style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px"></div>').appendTo(recSection);
		const chipActions = $('<div style="display:flex;gap:4px;margin-bottom:6px;font-size:11px"></div>').appendTo(recSection);
		// --- Record list chrome: count + sort on top, load-more underneath ---
		// The list itself is the scroll region; its height is bounded so a
		// thousand rows cannot push the panel sections off screen, and the
		// painted bar (.sx-scroll) says so.
		const recToolbar = $('<div class="sx-rec-toolbar"></div>').appendTo(recSection);
		const recCount = $('<span class="sx-rec-count" role="status" aria-live="polite"></span>').appendTo(recToolbar);
		const savedSort = (() => {
			try { return localStorage.getItem(RECORD_SORT_KEY) || 'type'; } catch (_) { return 'type'; }
		})();
		let recordSort = ['type', 'name', 'distance'].includes(savedSort) ? savedSort : 'type';
		const sortSelect = $('<select class="form-control input-xs sx-rec-sort"></select>')
			.attr('aria-label', __('Sort records')).appendTo(recToolbar);
		[['type', __('Grouped by type')], ['name', __('Name, A–Z')], ['distance', __('Nearest to map centre')]]
			.forEach(([value, label]) => $('<option></option>').val(value).text(label).appendTo(sortSelect));
		sortSelect.val(recordSort);
		sortSelect.on('change', () => {
			recordSort = String(sortSelect.val() || 'type');
			try { localStorage.setItem(RECORD_SORT_KEY, recordSort); } catch (_) {}
			listLimit = 100;
			renderList();
		});
		// A class, not inline styles: the inline version scrolled with an
		// invisible overlay bar, so the list looked truncated. .sx-scroll paints
		// the bar and keeps a stable gutter.
		const recordList = $('<div class="sx-scroll sx-record-list-scroll"></div>')
			.attr('aria-label', __('Mapped records')).appendTo(recSection);
		const recFooter = $('<div class="sx-rec-footer"></div>').appendTo(recSection);
		const listMore = this.button(__('Show more'), () => { listLimit += 100; renderList({keepScroll: true}); }).appendTo(recFooter);

		const renderFilters = () => {
			const st = filterStore.get();
			presetRow.empty();
			Filters.BUILTIN_PRESETS.forEach(p => {
				const btn = $('<button type="button" class="btn btn-xs"></button>')
					.addClass(st.activePreset === p.id ? 'btn-primary' : 'btn-default')
					.text(__(p.label)).on('click', () => filterStore.dispatch({type:'APPLY_PRESET', id:p.id}));
				presetRow.append(btn);
			});
			chipRow.empty();
			const counts = Filters.countByType(data.points);
			types.forEach(t => {
				const on = Filters.isTypeVisible(st, t);
				const color = this.colors[t] || '#6a7a7e';
				const chip = $('<button type="button" class="siraj-chip"></button>')
					.toggleClass('is-on', on).attr('aria-pressed', on?'true':'false')
					.css({'--chip-color': color}).attr('title', __(t) + ' · ' + (counts[t]||0))
					.html('<span class="siraj-chip-swatch" style="background:'+color+'"></span>'
						+ '<span class="siraj-chip-glyph">'+(window.sirajIcons?window.sirajIcons.svg(t,{size:12}):'')+'</span>'
						+ '<span class="siraj-chip-label">'+__(t)+'</span>'
						+ '<span class="siraj-chip-count">'+(counts[t]||0)+'</span>')
					.on('click', () => filterStore.dispatch({type:'TOGGLE_TYPE', doctype:t}));
				chipRow.append(chip);
			});
			chipActions.empty();
			$('<button type="button" class="btn btn-link btn-xs"></button>').text(__('All')).on('click',()=>filterStore.dispatch({type:'SELECT_ALL_TYPES'})).appendTo(chipActions);
			$('<button type="button" class="btn btn-link btn-xs"></button>').text(__('None')).on('click',()=>filterStore.dispatch({type:'SELECT_NONE_TYPES'})).appendTo(chipActions);
			$('<button type="button" class="btn btn-link btn-xs"></button>').text(__('Invert')).on('click',()=>filterStore.dispatch({type:'INVERT_TYPES'})).appendTo(chipActions);
			const connectors = $('<label style="margin-inline-start:auto;display:flex;align-items:center;gap:4px"><input type="checkbox">' + __('Keep connectors') + '</label>').appendTo(chipActions);
			connectors.find('input').prop('checked', !!st.includeHiddenConnectors).on('change', e => filterStore.dispatch({type:'TOGGLE_HIDDEN_CONNECTORS'}));
			const vt = Filters.visibleTypeCount(st);
			const tot = Filters.typeCount(st);
			const visibleCount = currentPoints.length;
			activeFilterBar.text(
				vt === tot
					? __('Showing all {0} types · {1} records', [tot, visibleCount])
					: __('Showing {0} of {1} types · {2} records', [vt, tot, visibleCount])
			);
			// Persist to localStorage only (never to location.hash — Frappe router owns it).
			try { Filters.saveState(st, FILTER_PAGE); } catch(_) {}
			if (collapseApi && collapseApi.byId.records) {
				collapseApi.byId.records.setSummary(activeFilterBar.text());
			}
		};
		searchBox.on('input', () => { filterStore.dispatch({type:'SET_SEARCH', value: searchBox.val()}); });

		const dataSection = $('<div class="sx-app-section" data-sx-collapse-id="data"></div>').appendTo(panelScroll);
		$('<h5></h5>').text(__('Data')).appendTo(dataSection);
		const exportBtn = this.button(__('Export GeoJSON'), () => {
			const visible = currentPoints;
			const geojson = { type:'FeatureCollection', features: visible.map(p => ({
				type:'Feature', geometry:{ type:'Point', coordinates:[Number(p.longitude),Number(p.latitude)] },
				properties:{ doctype:p.doctype, name:p.name, label:p.label, precision:p.geo_precision, method:p.geocoding_method, uncertainty_m:p.geo_uncertainty_m, source:p.geometry_source }
			})) };
			const url = URL.createObjectURL(new Blob([JSON.stringify(geojson)],{type:'application/geo+json'}));
			const a = document.createElement('a'); a.href=url; a.download='siraj-visible-points.geojson'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
		}).appendTo(dataSection);
		appPanel.appendTo(this.canvas);
		// Foldable panel: three sections, and inside them the blocks that eat
		// the vertical space (search rows, presets, chips, record list).
		if (window.SirajPanelCollapse) {
			const Collapse = window.SirajPanelCollapse;
			const scope = 'siraj-explorer.geography';
			collapseApi = Collapse.install(panelScroll[0], { scope: scope });
			const group = (host, opts) => Collapse.group(host, Object.assign({ scope: scope }, opts));
			// --- Advanced search sub-blocks ---
			group(searchHost[0], {
				id: 'search.query', label: __('Query & scope'), open: true,
				selector: '.sms-row:not(.sms-preset-row):not(.sms-filter-row)',
			});
			group(searchHost[0], {
				id: 'search.presets', label: __('Quick filters'), open: false,
				selector: '.sms-preset-row',
			});
			group(searchHost[0], {
				id: 'search.levels', label: __('Region levels & record types'), open: false,
				selector: '.sms-filter-row',
			});
			// These two appear only when they have something to say, so the
			// block hides itself while empty instead of showing an empty fold.
			group(searchHost[0], {
				id: 'search.cascade', label: __('Country / region'), open: true,
				selector: '.sms-cascade', autoHideEmpty: true,
			});
			group(searchHost[0], {
				id: 'search.active', label: __('Active filters'), open: true,
				selector: '.sms-filter-bar', autoHideEmpty: true,
			});
			// --- Mapped records sub-blocks ---
			group(recSection[0], {
				id: 'records.presets', label: __('Type presets'), open: false,
				elements: [presetRow[0]],
			});
			group(recSection[0], {
				id: 'records.types', label: __('Visible types'), open: true,
				elements: [chipRow[0], chipActions[0]],
			});
			group(recSection[0], {
				id: 'records.list', label: __('Records'), open: true,
				elements: [recordList[0], listMore[0]],
			});
			// --- Panel tools: fold or unfold everything in one click ---
			// In the shell, above the scroll region (never sticky inside it).
			const tools = $('<div class="sx-panel-tools"></div>').prependTo(appPanel);
			$('<button type="button" class="btn btn-xs btn-default"></button>')
				.text(__('Collapse all'))
				.on('click', () => { Collapse.collapseAll(appPanel[0]); })
				.appendTo(tools);
			$('<button type="button" class="btn btn-xs btn-default"></button>')
				.text(__('Expand all'))
				.on('click', () => { Collapse.expandAll(appPanel[0]); })
				.appendTo(tools);
		}
		// Close button so the panel can be dismissed.
		$('<button type="button" class="close" style="position:absolute;top:6px;right:8px" aria-label="' + __('Close panel') + '">×</button>').prependTo(appPanel).on('click', () => appPanel.hide());

		// --- Selection + ego network state ---
		let selectedNode = null;        // currently selected record {doctype,name,label,...}
		const selectionTrail = [];      // back-breadcrumb trail
		let egoDepth = 1;
		let egoData = null;             // last network response
		let egoEdgesLayer = L.featureGroup().addTo(map);
		let egoNodesLayer = L.featureGroup().addTo(map);
		let egoLoading = false, egoRequestSeq = 0;
		let isolateSelected = false;
		const clearSelectionVisuals = () => {
			egoEdgesLayer.clearLayers(); egoNodesLayer.clearLayers();
			if (selectedCircle) { map.removeLayer(selectedCircle); selectedCircle=null; }
		};
		const egoMarker = (node, extra) => {
			const dt = node.doctype, color = this.colors[dt] || '#6a7a7e';
			const inferred = node.location_source && String(node.location_source).startsWith('inferred');
			const size = node.hops === 0 ? 40 : (node.hops === 1 ? 34 : 28);
			const h = pinH(size);
			const opts = {
				state: node.hops === 0 ? 'selected' : (extra && extra.restricted ? 'inactive' : 'active'),
				halo: node.hops === 0 ? color : false,
				ring: inferred ? { color: color, style: 'dashed' } : (node.hops === 0 ? color : false),
			};
			const icon = L.divIcon({
				className: 'sx-pin-wrapper',
				iconSize: [size, h],
				iconAnchor: [size/2, h],
				popupAnchor: [0, -Math.round(size*0.8)],
				tooltipAnchor: [0, -Math.round(size*0.5)],
				html: window.sirajIcons.pin(dt, color, size, opts),
			});
			const m = L.marker([Number(node.latitude),Number(node.longitude)],{icon,interactive:true});
			if (extra && extra.restricted) m.setOpacity(0.5);
			return m;
		};
		const styleDim = on => { markers.eachLayer(l => { const el = l.getElement && l.getElement(); if (el) el.style.opacity = (on && selectedNode && isolateSelected) ? '0.25' : ''; }); };
		const renderEgo = () => {
			egoEdgesLayer.clearLayers(); egoNodesLayer.clearLayers();
			if (!selectedNode || !egoData) return;
			const nodeMap = new Map(egoData.nodes.map(n => [this.id(n), n]));
			egoData.edges.forEach(e => {
				const a = nodeMap.get(this.id({doctype:e.source[0],name:e.source[1]})),
					  b = nodeMap.get(this.id({doctype:e.target[0],name:e.target[1]}));
				if (!a || !b || a.latitude == null || b.latitude == null) return;
				const meta = (egoData.types && egoData.types[e.type]) || {};
				const isDirected = meta.is_symmetric === false;
				const A = [Number(a.latitude),Number(a.longitude)], B = [Number(b.latitude),Number(b.longitude)];
				const pairKey = [this.id(a),this.id(b)].sort().join('|');
				// Parallel edge offset — count duplicates of this pair
				const parallels = egoData.edges.filter(x => [this.id({doctype:x.source[0],name:x.source[1]}),this.id({doctype:x.target[0],name:x.target[1]})].sort().join('|') === pairKey);
				const idx = parallels.indexOf(e);
				const ctrl = parallels.length > 1 ? (window.SirajGraph ? window.SirajGraph.offsetEdge({lat:A[0],lng:A[1]},{lat:B[0],lng:B[1]},idx,parallels.length) : null) : null;
				const latlngs = ctrl ? [A, [ctrl.lat, ctrl.lng], B] : [A,B];
				const line = L.polyline(latlngs,{
					color: meta.color || '#536b78',
					weight: e.type ? 2.5 : 1.8,
					opacity: a.restricted || b.restricted ? 0.4 : 0.8,
					dashArray: isDirected ? null : '6 5',
					interactive:true,
				});
				line.bindTooltip(
					(e.type || __('Relationship')) + (meta.is_symmetric===false ? ' ' + __('(directed)') : '') + (a.label?' · '+a.label+' → '+b.label:''),
					{sticky:true,direction:'top',className:'siraj-edge-tooltip'});
				line.on('click', () => {
					this.showDetails(e.type || __('Relationship'),[
						[__('Subject'), a.restricted ? __('Restricted') : (a.label||'')],
						[__('Object'),  b.restricted ? __('Restricted') : (b.label||'')],
						[__('Direction'), e.direction],[__('Start'),e.start_date],[__('End'),e.end_date],[__('Description'),e.description],
					], {doctype:'Relationship', name:e.name});
				});
				egoEdgesLayer.addLayer(line);
				// Arrowhead for directed edges.
				if (isDirected) {
					const tip = B, tail = ctrl ? [ctrl.lat,ctrl.lng] : A;
					const arrow = L.polygon([tip,
						window.SirajMapKit.Geodesic.destination({lat:tip[0],lng:tip[1]}, window.SirajMapKit.Geodesic.bearing({lat:tail[0],lng:tail[1]},{lat:tip[0],lng:tip[1]})+150, Math.max(8, 40)),
						window.SirajMapKit.Geodesic.destination({lat:tip[0],lng:tip[1]}, window.SirajMapKit.Geodesic.bearing({lat:tail[0],lng:tail[1]},{lat:tip[0],lng:tip[1]})-150, Math.max(8, 40)),
					],{color:meta.color||'#536b78',fillColor:meta.color||'#536b78',fillOpacity:0.9,weight:0,interactive:false});
					egoEdgesLayer.addLayer(arrow);
				}
			});
			// Add inferred/unmapped node markers (distinct from the main cluster markers).
			egoData.nodes.forEach(n => {
				if (n.restricted) return;
				if (n.latitude == null || n.longitude == null) return;
				// Skip the selected node itself (already has a marker in the cluster layer).
				if (selectedNode && n.doctype === selectedNode.doctype && n.name === selectedNode.name) return;
				const m = egoMarker(n).addTo(egoNodesLayer);
				m.on('click', () => selectNode(n));
			});
			// Uncertainty circle on center.
			if (selectedNode) {
				const r = Number(selectedNode.geo_uncertainty_m);
				if (Number.isFinite(r) && r>0 && r<=1000000) {
					selectedCircle = L.circle([Number(selectedNode.latitude),Number(selectedNode.longitude)],{radius:r,color:this.colors[selectedNode.doctype],fillOpacity:0.1,interactive:false}).addTo(map);
				}
				styleDim(true);
			}
		};
		// Thin wrapper around the Explorer-level dialog; busts the local map caches
		// after a successful save so the new edge appears on the map.
		const addRelationship = (counterpart) => {
			this.openAddRelationshipDialog(selectedNode, counterpart, {
				onSaved: () => { relData = null; egoData = null; loadEgo(egoDepth); }
			});
		};
		const loadEgo = async (depth) => {
			if (!selectedNode) return;
			egoDepth = depth;
			egoLoading = true;
			const seq = ++egoRequestSeq;
			const statusText = {1:__('Direct connections'),2:__('Two hops'),3:__('Three hops')}[depth] || '';
			mapStatus(__('Loading {0}…',[statusText]));
			try {
				const res = await frappe.call({ method:'siraj_research.api.map_relations.get_entity_network',
					args:{ doctype:selectedNode.doctype, name:selectedNode.name, depth, limit_nodes:400, limit_edges:600 } });
				if (seq !== egoRequestSeq) return;
				egoData = res.message || {nodes:[],edges:[],unmapped:[],truncated:false,types:{}};
				// Register type colours with RelLayer.
				Object.entries(egoData.types || {}).forEach(([t,meta]) => this.relLayer.registerType(t, meta.color || '#53706b', meta.is_symmetric ? null : '6 4'));
				// Also merge any unmapped nodes into the details panel listing.
				renderEgo();
				renderDetails();
				// Fit bounds to union of selected + visible ego nodes. Guard
				// against NaN coordinates and missing map size (fitBounds calls
				// setView which projects every LatLng; if any point has bad
				// coords or the canvas is 0x0 Leaflet throws
				// "Cannot set property '_leaflet_pos'" inside setView).
				const valid = ll => Array.isArray(ll) && ll.length === 2 && isFinite(ll[0]) && isFinite(ll[1])
					&& Math.abs(ll[0]) <= 90 && Math.abs(ll[1]) <= 180;
				const selPt = [Number(selectedNode.latitude),Number(selectedNode.longitude)];
				const pts = valid(selPt) ? [selPt] : [];
				egoData.nodes.forEach(n => {
					const ll = [Number(n.latitude),Number(n.longitude)];
					if (n.latitude!=null && !n.restricted && valid(ll)) pts.push(ll);
				});
				const size = map.getSize();
				if (pts.length > 1 && size && size.x > 20 && size.y > 20) {
					try { map.fitBounds(L.latLngBounds(pts).pad(0.2),{maxZoom:13, padding:[60,60]}); }
					catch(_) { /* ignore projection errors; map stays at current view */ }
				}
				mapStatus(egoData.truncated ? __('Showing {0} connections (capped). Refine with type filters.', [egoData.edges.length]) : __('Showing {0} connections.', [egoData.edges.length]));
			} catch(e) {
				if (seq !== egoRequestSeq) return;
				console.error('[SIRAJ] ego network failed:', e);
				mapStatus(__('Could not load connections: {0}',[sirajErrText(e)]), true);
				frappe.log_error && frappe.log_error({message: e && e.stack});
			} finally {
				if (seq === egoRequestSeq) egoLoading = false;
			}
		};
		const idOf = m => m && m.options && m.options._sxId;
		const applyPinSelection = (selectedId) => {
			markers.eachLayer(m => {
				const el = m.getElement && m.getElement();
				const pin = el && el.querySelector('.siraj-pin.sx-map-pin');
				if (!pin) return;
				if (idOf(m) === selectedId) {
					pin.classList.add('is-selected');
					pin.style.setProperty('--pin-color', m.options._sxColor || pin.style.getPropertyValue('--pin-color'));
					if (m.bringToFront) m.bringToFront();
				} else {
					pin.classList.remove('is-selected');
				}
			});
		};
		const selectNode = p => {
			if (!p) { clearSelection(); return; }
			clearSelectionVisuals();
			if (selectedNode) selectionTrail.push({doctype:selectedNode.doctype, name:selectedNode.name, label:selectedNode.label});
			selectedNode = p;
			pointsById.set(this.id(p), p);
			applyPinSelection(this.id(p));
			// panInside only moves the map if the point is outside the visible
			// viewport (plus a 60px gutter), so clicking already-visible pins
			// does not jerk the map. This replaces container overflow:visible
			// which was previously letting edge pins bleed outside the canvas.
			map.panInside([Number(p.latitude),Number(p.longitude)], { padding: [60, 60] });
			loadEgo(egoDepth);
			if (typeof syncRecordSelection === 'function') syncRecordSelection(p);
		};
		const clearSelection = () => {
			selectedNode = null;
			egoData = null;
			clearSelectionVisuals();
			applyPinSelection(null);
			if (typeof syncRecordSelection === 'function') syncRecordSelection(null);
			styleDim(false);
			$(document).off('keydown.sxPanel');
			this.showDetails(__('Geographic map'),[[__('About this view'),__('Map tools are docked on the right edge. Click a pin to see its connections.')]]);
			mapStatus('');
			// Deactivate toggle buttons.
			isolateSelected = false;
			this.toolbar.find('button[data-siraj-key=sel_isolate]').removeClass('is-active btn-primary').addClass('btn-default');
		};
		// Format a single field value returned by get_entity_profile.
		const fmtProfileValue = v => {
			if (v == null) return '';
			if (typeof v === 'object' && v.type === 'link') return v.title + ' (' + __(v.doctype) + ')';
			if (typeof v === 'object' && v.type === 'attach') return v.url;
			if (typeof v === 'boolean') return __(v ? 'Yes' : 'No');
			if (typeof v === 'object') { try { return JSON.stringify(v); } catch(_) { return String(v); } }
			return String(v);
		};
		const renderValueCell = (v, dt, name) => {
			if (v == null) return '';
			if (typeof v === 'object' && v.type === 'link' && !v.restricted) {
				const b = $('<button type="button" class="btn btn-link btn-xs" style="padding:0"></button>').text(v.title);
				b.on('click', () => {
					// Fly to counterpart if mapped; otherwise open form.
					const key = this.id({doctype:v.doctype, name:v.name});
					const n = pointsById.get(key);
					if (n && n.latitude != null) selectNode(n);
					else frappe.set_route('Form', v.doctype, v.name);
				});
				return b;
			}
			return document.createTextNode(fmtProfileValue(v));
		};
		let profileReqSeq = 0;
		/* ---------- Persistent panel state (per record, per user) ---------- */
		const PANEL_STATE_KEY = (dt, nm) => 'siraj.panel.v1.' + dt + '.' + encodeURIComponent(nm);
		const loadPanelState = (dt, nm) => {
			try { return JSON.parse(localStorage.getItem(PANEL_STATE_KEY(dt, nm)) || '{}'); } catch(_) { return {}; }
		};
		const savePanelState = (dt, nm, st) => {
			try { localStorage.setItem(PANEL_STATE_KEY(dt, nm), JSON.stringify(st)); } catch(_) {}
		};
		const CARET_SVG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>';

		const renderDetails = async () => {
			if (!selectedNode) return;
			const p = selectedNode;
			const pState = Object.assign({ tab: 'overview', sections: {} }, loadPanelState(p.doctype, p.name));

			this.aside.removeClass('sx-panel-hidden').empty();

			/* ---------- Record identity card (Overview tab only) ----------
			 * The identity block used to sit above the tab strip as a banner, so
			 * the glyph, title, type chip and actions repeated on every tab. It
			 * now belongs to the Overview tab - the place that answers "what is
			 * this record?" - and reads as a proper header card instead of a
			 * row of chips. The tab strip keeps only the close affordance, so the
			 * panel can still be dismissed from Fields/Connections/Location and
			 * Escape keeps working.
			 */
			const recordHead = (prof) => {
				const status = prof && prof.header && prof.header.status;
				const head = $('<header class="sx-record-head"></header>').attr('data-sx-record-head', '1');
				$('<div class="sx-record-glyph"></div>').html(itemGlyph(p.doctype, 34)).appendTo(head);
				const identity = $('<div class="sx-record-identity"></div>').appendTo(head);
				const kicker = $('<div class="sx-record-kicker"></div>').appendTo(identity);
				$('<span class="sx-record-type"></span>').text(__(p.doctype)).appendTo(kicker);
				if (status) {
					// One state chip in the card; the Record details table below no
					// longer repeats it.
					$('<span class="sx-status-chip"></span>')
						.addClass(/^(active|open|verified|current|approved)$/i.test(String(status)) ? 'sx-status-active' : 'sx-status-ended')
						.text(__(status)).appendTo(kicker);
				}
				$('<h4 class="sx-record-title"></h4>')
					.attr({ title: String(p.label || p.name), dir: 'auto' })
					.text(p.label || p.name).appendTo(identity);
				const sub = $('<div class="sx-record-sub"></div>').appendTo(identity);
				$('<code class="sx-record-id"></code>').attr({ dir: 'ltr', title: p.name }).text(p.name).appendTo(sub);
				$('<button type="button" class="sx-record-copy"></button>')
					.attr({ 'aria-label': __('Copy ID'), title: __('Copy ID') }).text('⧉')
					.on('click', (event) => {
						event.preventDefault();
						try {
							if (window.navigator && navigator.clipboard && navigator.clipboard.writeText) {
								const done = navigator.clipboard.writeText(String(p.name));
								if (done && typeof done.catch === 'function') done.catch(() => {});
							}
						} catch (_) { /* clipboard blocked - the ID stays selectable */ }
						const btn = $(event.currentTarget);
						btn.addClass('is-copied').attr('title', __('Copied'));
						setTimeout(() => btn.removeClass('is-copied').attr('title', __('Copy ID')), 1200);
					}).appendTo(sub);
				const actions = $('<div class="sx-record-actions"></div>').appendTo(head);
				$('<button type="button" class="btn btn-primary btn-xs"></button>')
					.text(__('Open record'))
					.on('click', () => frappe.set_route('Form', p.doctype, p.name))
					.appendTo(actions);
				if (window.sirajAudit) {
					$('<button type="button" class="btn btn-default btn-xs"></button>')
						.text(__('History'))
						.on('click', () => window.sirajAudit.open(p.doctype, p.name))
						.appendTo(actions);
				}
				return head;
			};

			/* ---------- Toolbar row: back button ---------- */
			if (selectionTrail.length) {
				const tb = $('<div class="sx-panel-toolbar"></div>').appendTo(this.aside);
				$('<button type="button" class="btn btn-xs btn-default sx-back-btn"></button>')
					.html('&larr; ' + __('Back'))
					.on('click', () => {
						const prev = selectionTrail.pop();
						const n = pointsById.get(this.id(prev));
						if (n) selectNode(n); else { selectionTrail.length = 0; clearSelection(); }
					}).appendTo(tb);
			}

			/* ---------- Tab bar ---------- */
			const TABS = [
				{ id:'overview',    label: __('Overview')    },
				{ id:'fields',      label: __('Fields')      },
				{ id:'connections', label: __('Connections') },
				{ id:'location',    label: __('Location')    },
				{ id:'activity',    label: __('Activity')    },
			];
			// Tab strip and its dismiss control share one sticky row; the strip
			// itself scrolls horizontally on narrow screens.
			const tabStrip = $('<div class="sx-panel-tabbar"></div>').appendTo(this.aside);
			const tabBar = $('<div class="sx-panel-tabs" role="tablist"></div>').appendTo(tabStrip);
			$('<button type="button" class="sx-panel-close sx-panel-close-tab"></button>')
				.attr({ 'aria-label': __('Close details'), title: __('Close details') }).html('&times;')
				.on('click', () => clearSelection())
				.appendTo(tabStrip);
			// The identity card is only present on Overview, so name the panel for
			// assistive technology on every tab.
			const tabBody = $('<div class="sx-panel-body" role="tabpanel"></div>')
				.attr('aria-label', (p.label || p.name) + ' · ' + __(p.doctype))
				.appendTo(this.aside);

			const switchTab = (id) => {
				pState.tab = id; savePanelState(p.doctype, p.name, pState);
				tabBar.find('button').removeClass('btn-primary').addClass('btn-default').attr('aria-selected','false');
				tabBar.find('button[data-tab="'+id+'"]').removeClass('btn-default').addClass('btn-primary').attr('aria-selected','true');
				renderTab(id);
			};
			TABS.forEach(t => $('<button type="button" class="btn btn-xs" role="tab"></button>')
				.addClass(pState.tab===t.id?'btn-primary':'btn-default')
				.attr({'data-tab':t.id, 'aria-selected': pState.tab===t.id ? 'true':'false'})
				.html(t.label + '<span class="sx-tab-badge" data-tab-badge="'+t.id+'"></span>')
				.on('click', () => switchTab(t.id))
				.appendTo(tabBar));

			/* ---------- Ego depth row (always visible below tabs) ---------- */
			const egoRow = $('<div class="sx-ego-row"></div>').appendTo(this.aside);
			$('<small></small>').text(__('Network depth')).appendTo(egoRow);
			[1,2,3].forEach(d => $('<button type="button" class="btn btn-xs"></button>')
				.addClass(d===egoDepth?'btn-primary':'btn-default').text(String(d))
				.on('click', (e) => {
					egoRow.find('button.depth').removeClass('btn-primary').addClass('btn-default');
					$(e.currentTarget).removeClass('btn-default').addClass('btn-primary');
					loadEgo(d);
				}).addClass('depth').appendTo(egoRow));
			$('<span class="sx-spacer"></span>').appendTo(egoRow);
			const isoBtn = $('<button type="button" class="btn btn-xs"></button>')
				.addClass(isolateSelected?'btn-primary':'btn-default')
				.text(__('Isolate'))
				.on('click', (e) => {
					isolateSelected = !isolateSelected;
					$(e.currentTarget).toggleClass('btn-primary', isolateSelected).toggleClass('btn-default', !isolateSelected);
					if (selectedNode) renderEgo();
				}).appendTo(egoRow);

			/* ---------- Collapsible section builder ---------- */
			// key identifies the section inside a tab; sections that don't have a
			// stored open/closed state default to open.
			const section = (tabId, key, titleHTML, countNode) => {
				const secKey = tabId + ':' + key;
				const stored = pState.sections[secKey];
				const isOpen = stored == null ? true : !!stored;
				const sec = $('<details class="sx-section"></details>').attr('data-sx-section', secKey);
				if (isOpen) sec.attr('open','open');
				const sum = $('<summary></summary>').appendTo(sec);
				sum.append($('<span class="sx-section-caret">' + CARET_SVG + '</span>'));
				const lbl = $('<span class="sx-section-label"></span>');
				if (typeof titleHTML === 'string') lbl.html(titleHTML); else lbl.append(titleHTML);
				sum.append(lbl);
				if (countNode != null) {
					const resolved = typeof countNode === 'function' ? countNode() : countNode;
					if (resolved != null && resolved !== '') {
						const c = $('<span class="sx-section-count"></span>').text(String(resolved));
						sum.append(c);
					}
				}
				const body = $('<div class="sx-section-body"></div>').appendTo(sec);
				sum.on('click', (ev) => {
					ev.preventDefault();
					const opening = !sec.attr('open');
					if (opening) sec.attr('open','open'); else sec.removeAttr('open');
					pState.sections[secKey] = opening;
					savePanelState(p.doctype, p.name, pState);
				});
				return sec;
			};
			const setBadge = (tabId, text) => {
				const b = tabBar.find('.sx-tab-badge[data-tab-badge="'+tabId+'"]');
				if (text == null || text === '' || text === 0) { b.text('').hide(); }
				else b.text(String(text)).show();
			};

			/* ---------- Tab loader (lazy, cached for the session) ---------- */
			const tabCache = {};
			const setTabCount = (id, n) => setBadge(id, n);
			const renderTab = (id) => {
				tabBody.empty();
				if (tabCache[id]) { mountTab(id, tabCache[id]); return; }
				// Paint the identity card immediately; the payload only adds the
				// state chip.
				if (id === 'overview') tabBody.append(recordHead(null));
				const loading = $('<div class="sx-panel-loading"></div>')
					.html('<span>⏳</span> ' + __('Loading…'))
					.appendTo(tabBody);
				const seq = ++profileReqSeq;
				frappe.call({ method:'siraj_research.api.entity_profile.get_entity_profile',
					args:{ doctype:p.doctype, name:p.name } })
					.then(r => {
						if (seq !== profileReqSeq || !selectedNode || selectedNode.name !== p.name) return;
						tabCache[id] = r.message || {};
						mountTab(id, tabCache[id]);
					})
					.catch(e => {
						if (seq !== profileReqSeq) return;
						tabBody.empty();
						const err = $('<div class="sx-panel-error"></div>').appendTo(tabBody);
						$('<div></div>').text(__('Could not load details: {0}', [sirajErrText(e)])).appendTo(err);
						$('<button type="button" class="btn btn-xs btn-default"></button>')
							.text(__('Retry'))
							.on('click', () => { delete tabCache[id]; renderTab(id); })
							.appendTo(err);
					});
			};

			/* When one tab finishes loading we cache the payload but also prime
			 * the other tabs' caches (the endpoint returns everything at once). */
			const primeCache = (prof) => {
				TABS.forEach(t => { if (!tabCache[t.id]) tabCache[t.id] = prof; });
			};

			const mountTab = (id, prof) => {
				tabBody.empty();
				if (!prof) return;
				primeCache(prof);
				const pane = $('<div class="sx-tab-pane" data-tab-pane="'+id+'"></div>').appendTo(tabBody);
				if (id === 'overview') pane.append(recordHead(prof));

				if (id === 'overview') {
					// Core metadata section (modified/owner/permissions; the state
					// itself is shown once, in the identity card above).
					const metaRows = [];
					metaRows.push([__('Modified'), prof.header && prof.header.modified]);
					metaRows.push([__('Owner'), prof.header && prof.header.owner]);
					if (prof.permissions) {
						const perms = [];
						if (prof.permissions.can_write)  perms.push(__('can edit'));
						if (prof.permissions.can_create) perms.push(__('can link'));
						if (perms.length) metaRows.push([__('Permissions'), perms.join(', ')]);
					}
					const sec = section('overview', 'meta', __('Record details'), null).appendTo(pane);
					const dl = $('<dl></dl>').appendTo(sec.find('.sx-section-body'));
					metaRows.forEach(([k,v]) => {
						if (v == null || v === '') return;
						$('<dt></dt>').text(k).appendTo(dl);
						$('<dd></dd>').attr('dir', 'auto').text(String(v)).appendTo(dl);
					});

					// Network summary
					const ns = prof.network_summary || {};
					const sumChips = [
						{ label: __('Relationships'), n: ns.relationship_count || 0, color:'#53706b' },
						{ label: __('Outbound'),      n: ns.outbound_count     || 0, color:'#6a7a7e' },
					{ label: __('Inbound'),       n: ns.inbound_count      || 0, color:'#6a7a7e' },
				];
				const nsSec = section('overview','network',__('Network summary'), ()=>formatNetworkTotal(ns)).appendTo(pane);
					const chipRow = $('<div class="sx-chip-row"></div>').appendTo(nsSec.find('.sx-section-body'));
					sumChips.forEach(c => $('<span class="siraj-chip is-on" style="--chip-color:'+c.color+'"></span>')
						.html('<span class="siraj-chip-label">'+c.label+'</span><span class="siraj-chip-count">'+c.n+'</span>')
						.appendTo(chipRow));

					// Quick actions
					if (prof.permissions && prof.permissions.can_create) {
						const act = section('overview', 'actions', __('Quick actions'), null).appendTo(pane);
						$('<div style="display:flex;gap:6px;flex-wrap:wrap"></div>')
							.append(this.button(__('Add relationship…'), () => addRelationship(null)).addClass('btn-primary btn-sm'))
							.appendTo(act.find('.sx-section-body'));
					}

				} else if (id === 'fields') {
					// The presentation engine owns this tab: semantic grouping,
					// typed values, bilingual labels and sortable child tables.
					if (window.SirajProfileFields) {
						window.SirajProfileFields.mountFields({
							container: pane,
							profile: prof,
							sectionFactory: section,
							onOpenLink: link => {
								const key = this.id({doctype:link.doctype, name:link.name});
								const n = pointsById.get(key);
								if (n && n.latitude != null) selectNode(n);
								else frappe.set_route('Form', link.doctype, link.name);
							},
							onCount: n => setTabCount('fields', n || null),
						});
					} else {
						// Defensive fallback: still never render a Table field as
						// a value and still translate labels client-side.
						let fieldCount = 0;
						(prof.sections||[]).forEach(secDef => {
							const fields = (secDef.fields || []).filter(f => !['Table','Table MultiSelect'].includes(f.fieldtype));
							if (!fields.length) return;
							fieldCount += fields.length;
							const sec = section('fields', 'fld_'+(secDef.id || secDef.heading), __(secDef.heading || 'Fields'), String(fields.length)).appendTo(pane);
							const dl = $('<dl></dl>').appendTo(sec.find('.sx-section-body'));
							fields.forEach(f => {
								$('<dt></dt>').text(__(f.label)).appendTo(dl);
								$('<dd></dd>').append(renderValueCell(f.value)).appendTo(dl);
							});
						});
						Object.entries(prof.children||{}).forEach(([fn, tbl]) => {
							if (!tbl.rows || !tbl.rows.length) return;
							const body = section('fields', 'ctbl_'+fn, __(tbl.label), String(tbl.total || tbl.rows.length)).appendTo(pane).find('.sx-section-body');
							const wrap = $('<div class="sx-table-wrap"></div>').appendTo(body);
							const t = $('<table class="table table-condensed"></table>').appendTo(wrap);
							const trh = $('<tr></tr>').appendTo($('<thead></thead>').appendTo(t));
							const keys = tbl.rows.reduce((acc,row) => Object.keys(row).filter(k => !acc.includes(k)).concat(acc), []);
							keys.forEach(k => $('<th></th>').text(__(tbl.rows[0][k] ? tbl.rows[0][k].label : k)).appendTo(trh));
							const tbody = $('<tbody></tbody>').appendTo(t);
							tbl.rows.forEach(row => {
								const tr = $('<tr></tr>').appendTo(tbody);
								keys.forEach(k => $('<td></td>').text(fmtProfileValue(row[k] && row[k].value)).appendTo(tr));
							});
						});
						if (!fieldCount && !(prof.children && Object.keys(prof.children).length)) {
							$('<div class="sx-empty"></div>').text(__('No field data available.')).appendTo(pane);
						}
						setTabCount('fields', fieldCount || null);
					}

				} else if (id === 'connections') {
					const rels = (prof.connections && prof.connections.relationships) || [];
					const ob   = (prof.connections && prof.connections.outbound_links)  || [];
					const ib   = (prof.connections && prof.connections.inbound_links)   || [];
					const unm  = (egoData && egoData.unmapped) || [];

					// Authored relationships — always show an inline "+" in the section header
					// so the add button appears IN CONTEXT of the selected entity rather
					// than floating at the top of the panel.
					const relSec = section('connections','rels',__('Relationships'), String(rels.length)).appendTo(pane);
					// "+ Add" lives inside the <summary> so it sits alongside the
					// section title (context of the clicked record, not the panel top).
					const relHeader = relSec.find('summary');
					if (prof.permissions && prof.permissions.can_create) {
						$('<button type="button" class="btn btn-primary btn-xs sx-rel-add" aria-label="' + __('Add relationship from this record') + '" onclick="event.preventDefault();event.stopPropagation();">+ ' + __('Add') + '</button>')
							.on('click', ev => { ev.preventDefault(); ev.stopPropagation(); addRelationship(null); })
							.appendTo(relHeader);
					}
					if (!rels.length) {
						$('<div class="sx-empty"></div>').text(__('No authored relationships. Use + Add to create one from this record.')).appendTo(relSec.find('.sx-section-body'));
					} else {
						const list = $('<ul class="sx-conn-list"></ul>').appendTo(relSec.find('.sx-section-body'));
						const showAll = $('<button type="button" class="btn btn-link btn-xs sx-show-all" style="display:none"></button>')
							.text(__('Show all'))
							.on('click', () => { list.removeClass('sx-collapsed'); showAll.hide(); })
							.appendTo(relSec.find('.sx-section-body'));
						rels.slice(0,50).forEach((r, i) => {
							if (i === 8 && rels.length > 8) { list.addClass('sx-collapsed'); showAll.show(); }
							const row = $('<li class="sx-conn"></li>').appendTo(list);
							const dirGlyph = r.direction_relative === 'outbound' ? '→' : (r.direction_relative === 'inbound' ? '←' : '↔');
							$('<span class="sx-conn-dir"></span>').text(dirGlyph).appendTo(row);
							row.append(itemGlyph(r.counterpart_doctype, 16));
							const relType = r.relationship_type ? __(r.relationship_type) : '';
							const connLabel = r.counterpart_title + (relType ? ' · ' + relType : '');
							const lbl = $('<button type="button" class="sx-conn-name"></button>')
								.text(connLabel)
								.attr('title', connLabel).attr('dir', 'auto')
								.on('click', () => {
									if (r.counterpart_restricted) return;
									const key = this.id({doctype:r.counterpart_doctype, name:r.counterpart_name});
									const n = pointsById.get(key);
									if (n && n.latitude != null) selectNode(n);
									else frappe.set_route('Form', r.counterpart_doctype, r.counterpart_name);
								}).appendTo(row);
							$('<span class="sx-conn-meta"></span>').text(r.start_date || '').appendTo(row);
						});
						if (prof.permissions && prof.permissions.can_create) {
							$('<button type="button" class="btn btn-primary btn-xs" style="margin-top:6px"></button>')
								.text(__('Add relationship…'))
								.on('click', () => addRelationship(null))
								.appendTo(relSec.find('.sx-section-body'));
						}
					}

					// Outbound links
					if (ob.length) {
						const obSec = section('connections','out',__('Outbound links'), String(ob.length)).appendTo(pane);
						const list = $('<ul class="sx-conn-list"></ul>').appendTo(obSec.find('.sx-section-body'));
						ob.forEach(l => {
							const row = $('<li class="sx-conn"></li>').appendTo(list);
							row.append(itemGlyph(l.doctype, 14));
							$('<span class="sx-conn-meta" style="margin-inline-start:0"></span>').text(__(l.label)).appendTo(row);
							const b = $('<button type="button" class="sx-conn-name"></button>').text(l.title).attr('dir', 'auto').appendTo(row);
							b.on('click', () => { if (l.restricted) return; frappe.set_route('Form', l.doctype, l.name); });
						});
					}

					// Inbound links
					if (ib.length) {
						const ibSec = section('connections','in',__('Inbound links'), String(ib.length)).appendTo(pane);
						const body = ibSec.find('.sx-section-body');
						ib.forEach(l => {
							const row = $('<div style="display:flex;align-items:center;gap:6px;padding:4px 0;font-size:12px"></div>').appendTo(body);
							if (l.restricted) { $('<span class="sx-empty"></span>').text(__('{0}: restricted', [__(l.doctype)])).appendTo(row); return; }
							$('<span class="siraj-chip is-on" style="--chip-color:#6a7a7e"></span>')
								.html('<span class="siraj-chip-label">'+__(l.doctype)+'</span><span class="siraj-chip-count">'+(l.count||0)+'</span>')
								.appendTo(row);
							if (l.sample && l.sample.length) {
								$('<span style="color:var(--text-muted);font-size:11px;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>')
									.text(l.sample.map(s=>s.title).join(', '))
									.appendTo(row);
							}
							$('<button type="button" class="btn btn-link btn-xs"></button>')
								.text(__('View all'))
								.on('click', ()=>frappe.set_route('List', l.doctype))
								.appendTo(row);
						});
					}

					// Unmapped connections
					if (unm.length) {
						const umSec = section('connections','unmapped',__('Unmapped connections'), String(unm.length)).appendTo(pane);
						const body = umSec.find('.sx-section-body');
						unm.slice(0,20).forEach(u => {
							const r = $('<div style="display:flex;align-items:center;gap:6px;padding:3px 0;font-size:12px"></div>').appendTo(body);
							r.append(itemGlyph(u.doctype,16));
							$('<span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>')
								.text(u.label + ' (' + __(u.doctype) + ')').appendTo(r);
							this.button(__('Place'), () => {
								const meas = measure; if (!meas || !meas.activate) return; meas.activate('pick');
								meas.onPick = latlng => {
									frappe.new_doc(u.doctype, {latitude:Number(latlng.lat).toFixed(6), longitude:Number(latlng.lng).toFixed(6), geocoding_method:'map_pick'});
									meas.onPick = null;
								};
								frappe.show_alert({message:__('Click the map to place {0}', [u.label]), indicator:'blue'});
							}).addClass('btn-xs btn-default').appendTo(r);
						});
					}
					setTabCount('connections', rels.length + ob.length + ib.length + unm.length || null);

				} else if (id === 'location') {
					const loc = prof.location || {};
					const rows = [];
					// Precision and method are controlled vocabulary, not archive
					// data: show the translation with the recorded option beneath.
					const controlled = { precision:1, method:1 };
					[['latitude',__('Latitude')],['longitude',__('Longitude')],['precision',__('Precision')],['method',__('Method')],['uncertainty_m',__('Uncertainty (m)')],['source',__('Source')],['location_source',__('Provenance')]].forEach(([k,label]) => {
						if (loc[k] == null || loc[k] === '') return;
						const raw = String(loc[k]);
						rows.push([label, controlled[k] ? __(raw) : raw, controlled[k] ? raw : '']);
					});
					const hasCoords = loc.latitude != null && loc.longitude != null;
					const lSec = section('location', 'coords', __('Coordinates'), hasCoords ? '✓' : null).appendTo(pane);
					if (!rows.length) {
						$('<div class="sx-empty"></div>').text(__('No coordinates on this record.')).appendTo(lSec.find('.sx-section-body'));
					} else {
						const dl = $('<dl></dl>').appendTo(lSec.find('.sx-section-body'));
						rows.forEach(([k,v,source]) => {
							$('<dt></dt>').text(k).appendTo(dl);
							const dd = $('<dd></dd>').attr('dir','auto').text(v).appendTo(dl);
							if (source && source !== v) dd.append($('<small class="sx-i18n-source"></small>').text(source));
						});
					}
					if (hasCoords) {
						$('<div style="margin-top:8px"></div>').append(
							this.button(__('Fly to'), () => map.flyTo([Number(loc.latitude), Number(loc.longitude)], 14)).addClass('btn-xs btn-default')
						).appendTo(lSec.find('.sx-section-body'));
					} else {
						$('<div style="margin-top:8px"></div>').append(
							this.button(__('Place on map'), () => {
								const meas = measure; if (!meas || !meas.activate) return; meas.activate('pick');
								meas.onPick = latlng => {
									frappe.call({ method:'frappe.client.set_value', args: {
										doctype:p.doctype, name:p.name, fieldname:{latitude:Number(latlng.lat).toFixed(6), longitude:Number(latlng.lng).toFixed(6), geocoding_method:'map_pick'}
									} }).then(() => { delete tabCache.location; renderTab('location'); meas.onPick=null; meas.deactivate && meas.deactivate(); });
								};
								frappe.show_alert({message:__('Click the map to place {0}', [p.label || p.name]), indicator:'blue'});
							}).addClass('btn-xs btn-default')
						).appendTo(lSec.find('.sx-section-body'));
					}

				} else if (id === 'activity') {
					const a = prof.activity || {};
					const atts = a.attachments || [];
					const comments = a.comments || [];
					const versions = a.versions || [];
					if (atts.length) {
						const s = section('activity','atts',__('Attachments'), String(atts.length)).appendTo(pane);
						const list = $('<ul class="sx-conn-list"></ul>').appendTo(s.find('.sx-section-body'));
						const safeAttachmentUrl = url => {
						if (window.SirajProfileFields) return window.SirajProfileFields.safeUrl(url || '');
						return /^(https?:|mailto:|tel:)/i.test(url || '') ? url : null;
					};
					atts.forEach(f => {
						const link = safeAttachmentUrl(f.file_url);
						const node = link
							? $('<a target="_blank" rel="noopener noreferrer" class="sx-conn-name" style="padding:0"></a>').attr('href', link)
							: $('<span class="sx-conn-name" style="padding:0"></span>');
						$('<li class="sx-conn"></li>').append(node.attr('dir','auto').text(f.file_name || f.name)).appendTo(list);
					});
					}
					if (comments.length) {
						const s = section('activity','cmt',__('Comments'), String(comments.length)).appendTo(pane);
						const body = s.find('.sx-section-body');
						comments.forEach(c => $('<div style="font-size:12px;padding:4px 0;border-bottom:1px dashed var(--sx-line,#d4dfe0)"></div>')
							.attr('dir','auto').text((c.comment_by || c.comment_email || '') + ' · ' + String(c.content||'').replace(/<[^>]+>/g,''))
							.appendTo(body));
					}
					if (versions.length) {
						const s = section('activity','ver',__('Recent changes'), String(versions.length)).appendTo(pane);
						const body = s.find('.sx-section-body');
						versions.slice(0,30).forEach(v => {
							const line = $('<div style="font-size:12px;padding:3px 0;border-bottom:1px dashed var(--sx-line,#d4dfe0)"></div>')
								.attr('dir','auto')
								.text((v.by || v.owner || '') + ' · ' + (v.when || v.creation || '') + ' · ' + (v.action === 'created' ? __('Created') : __('Updated')))
								.appendTo(body);
							const changes = v.changes || [];
							if (changes.length) {
								$('<div style="font-size:11px;color:var(--text-muted);padding-left:8px"></div>')
									.attr('dir','auto')
									.text(changes.slice(0, 4).map(c => c.label || c.field).join(', ') + (changes.length > 4 ? ' …' : ''))
									.appendTo(body);
							}
							line.attr('title', (v.by || '') + ' · ' + (v.when || ''));
						});
					}
					if (!atts.length && !comments.length && !versions.length) {
						$('<div class="sx-empty"></div>').text(__('No activity recorded.')).appendTo(pane);
					}
					setTabCount('activity', atts.length + comments.length + versions.length || null);
				}

				// Add relationship button at the bottom of every tab
				if (prof.permissions && prof.permissions.can_create && id !== 'connections') {
					$('<div style="margin-top:10px"></div>')
						.append(this.button(__('Add relationship…'), () => addRelationship(null)).addClass('btn-primary btn-sm btn-block'))
						.appendTo(pane);
				}
			};

			switchTab(pState.tab);

			// Keyboard: Esc closes the panel (same as the × button)
			const onKey = (e) => {
				if (e.key === 'Escape' && selectedNode && selectedNode.name === p.name) {
					// Only close if focus isn't inside an input/textarea.
					const tag = (document.activeElement && document.activeElement.tagName) || '';
					if (!/INPUT|TEXTAREA|SELECT/.test(tag)) clearSelection();
				}
			};
			$(document).off('keydown.sxPanel').on('keydown.sxPanel', onKey);
		};
		const selectPoint = selectNode; // backward alias used by markers/renderList
		// --- Mapped records: the list is an index, not a data dump -----------
		// Ordering, grouping and row markup live in siraj-records-view.js so
		// they can be tested without a map; this method only feeds it and wires
		// selection, the scroll position and the load-more footer.
		const RecordList = window.SirajRecordsView;
		const rowGlyph = doctype => {
			const holder = document.createElement('span');
			holder.innerHTML = itemGlyph(doctype);
			return holder.firstChild;
		};
		let listRendering = false;
		const selectedByName = () => selectedNode;
		const markSelectedRow = p => {
			recordList.find('.sx-record-item').removeClass('is-selected').removeAttr('aria-current');
			if (!p) return;
			const row = recordList.find('.sx-record-item').filter((_, node) =>
				node.getAttribute('data-sx-name') === String(p.name));
			if (!row.length) return;
			row.addClass('is-selected').attr('aria-current', 'true');
			// Bring it into view only when it is actually out of view: a click on
			// a visible row must not shift the list under the user.
			const el = row[0], box = recordList[0];
			if (!box) return;
			const top = el.offsetTop - box.offsetTop;
			if (top < box.scrollTop || top + el.offsetHeight > box.scrollTop + box.clientHeight) {
				box.scrollTop = Math.max(0, top - ((box.clientHeight - el.offsetHeight) / 2));
			}
		};
		syncRecordSelection = p => { markSelectedRow(p); };
		const renderList = (opts) => {
			opts = opts || {};
			const box = recordList[0];
			const prevScroll = opts.keepScroll && box ? box.scrollTop : 0;
			const total = currentPoints.length;
			listRendering = true;
			recordHeading.text(__('Mapped records ({0})', [total]));
			const res = RecordList ? RecordList.render(recordList[0], {
				points: currentPoints,
				total: total,
				limit: listLimit,
				mode: recordSort,
				types: types,
				center: map.getCenter ? { lat: map.getCenter().lat, lng: map.getCenter().lng } : null,
				colors: this.colors,
				translate: __,
				glyph: rowGlyph,
				selected: selectedByName(),
				hasUnfilteredData: !!(data.points && data.points.length),
				onSelect: p => {
					selectPoint(p);
					map.panTo([Number(p.latitude), Number(p.longitude)]);
				},
				onClearFilters: () => {
					filterStore.dispatch({ type: 'SELECT_ALL_TYPES' });
					filterStore.dispatch({ type: 'SET_SEARCH', value: '' });
					searchBox.val('');
				},
			}) : { shown: 0, total, hasMore: total > listLimit };
			recCount.text(__('Showing {0} of {1}', [res.shown, total]));
			recFooter.find('.sx-rec-hint').remove();
			if (res.hasMore) {
				$('<span class="sx-rec-hint"></span>')
					.text(__('Scroll the list to load more'))
					.prependTo(recFooter);
			}
			listMore.toggle(!!res.hasMore);
			if (box) box.scrollTop = prevScroll;
			listRendering = false;
		};
		// Infinite scroll: reaching the end loads the next page, so a large
		// dataset never needs a click per hundred rows. The button stays as the
		// keyboard-accessible path, and both go through the same limit.
		recordList.on('scroll', () => {
			if (listRendering) return;
			const el = recordList[0];
			if (!el || currentPoints.length <= listLimit) return;
			if (el.scrollTop + el.clientHeight >= el.scrollHeight - 48) {
				listLimit += 100;
				renderList({ keepScroll: true });
			}
		});

		// Relationship overlay (shared RelLayer).
		let relData = null;
		this.relLayer = new Kit.RelLayer(map, { pointsById });
		this.relLayer.onEdgeClick = edge => {
			const a = pointsById.get(JSON.stringify(edge.source)), b = pointsById.get(JSON.stringify(edge.target));
			this.showDetails(edge.type || __('Relationship'), [
				[__('Subject'), a ? a.label : JSON.stringify(edge.source)],
				[__('Object'),  b ? b.label : JSON.stringify(edge.target)],
				[__('Direction'), edge.direction],[__('Description'), edge.description],[__('Status'), edge.state],
			], {doctype:'Relationship', name:edge.name});
		};
		const ensureRelData = async () => {
			if (relData) return relData;
			relData = (await frappe.call({method:'siraj_research.visualization.relationship_data'})).message;
			this.relLayer.setEdges(relData.edges || []);
			relData.edges.forEach(e => { if (e.type) this.relLayer.registerType(e.type, this.colors.Relationship || '#53706b', null); });
			return relData;
		};

		// Marker cluster layer — aggregate badge sized by child count.
		// Inline styles are applied as a belt-and-suspenders so clusters render
		// correctly even if CSS hasn't loaded (Leaflet's own leaflet-marker-icon
		// rules can otherwise zero out flex layout in some load orders). Size
		// tiers shift colour so dense areas (100+ pins) visually pop.
		const clusterTier = count => {
			if (count < 10)   return { bg: 'linear-gradient(135deg,#1f9d8e,#188c7e)', ring: 'rgba(255,255,255,.9)',  shadow: '0 2px 8px rgba(24,140,126,.45)' };
			if (count < 100)  return { bg: 'linear-gradient(135deg,#4f7cc5,#3577c0)', ring: 'rgba(255,255,255,.9)',  shadow: '0 2px 9px rgba(53,119,192,.45)' };
			if (count < 1000) return { bg: 'linear-gradient(135deg,#e09a3b,#d08733)', ring: 'rgba(255,255,255,.92)', shadow: '0 3px 11px rgba(208,135,51,.5)' };
			return              { bg: 'linear-gradient(135deg,#d66157,#c3564b)', ring: 'rgba(255,255,255,.95)', shadow: '0 3px 12px rgba(195,86,75,.55)' };
		};
		const clusterIcon = c => {
			const count = c.getChildCount();
			const size = count < 10 ? 36 : count < 100 ? 42 : count < 1000 ? 48 : 56;
			const fontSize = count < 100 ? 13 : count < 1000 ? 14 : 15;
			const tier = clusterTier(count);
			const pulse = count >= 100
				? `<span class="sx-cluster-pulse" style="position:absolute;inset:-6px;border-radius:50%;border:2px solid ${tier.bg.includes('c3564b')?'rgba(195,86,75,.35)':tier.bg.includes('d08733')?'rgba(208,135,51,.3)':'rgba(53,119,192,.3)'};animation:sx-cluster-pulse 1.8s ease-out infinite"></span>`
				: '';
			const label = count >= 1000 ? (count/1000).toFixed(1)+'k' : count;
			return L.divIcon({
				className: 'sx-cluster-wrap',
				html: `<div class="sx-cluster" style="position:relative;width:${size}px;height:${size}px;border-radius:50%;background:${tier.bg};border:4px solid ${tier.ring};box-shadow:${tier.shadow};color:#fff;font-weight:700;font-size:${fontSize}px;display:flex;align-items:center;justify-content:center;box-sizing:border-box;cursor:pointer;transition:transform .15s ease"><span style="line-height:1;text-shadow:0 1px 2px rgba(0,0,0,.25);pointer-events:none">${label}</span>${pulse}</div>`,
				iconSize: [size, size],
				iconAnchor: [size/2, size/2],
			});
		};
		// Clustering is an enhancement: if the plugin could not attach we still
		// draw the pins rather than losing the whole geography view.
		let markers;
		if (lease.cluster) {
			markers = L.markerClusterGroup({
				maxClusterRadius:45, showCoverageOnHover:false, spiderfyOnMaxZoom:true,
				iconCreateFunction: clusterIcon,
			}).addTo(map);
		} else {
			markers = L.layerGroup().addTo(map);
			this.note.addClass('sx-warning').text(__('Pin clustering is unavailable; showing individual pins.'));
		}
		const draw = () => {
			if (selectedCircle && !selectedNode) { map.removeLayer(selectedCircle); selectedCircle=null; }
			markers.clearLayers();
			const st = filterStore.get();
			// Provenance filter: only hide records whose location_source is explicitly 'unmapped' when includeUnlocated is off.
			currentPoints = data.points.filter(p => {
				if (!Filters.isTypeVisible(st, p.doctype)) return false;
				if (!Filters.matchesSearch(st, (p.label||'')+' '+(p.name||''))) return false;
				if (!st.includeUnlocated && p.location_source === 'unmapped') return false;
				const prov = p.location_source || 'direct';
				if (!st.provenance.direct && prov === 'direct') return false;
				if (!st.provenance.inferred && String(prov).startsWith('inferred')) return false;
				return true;
			});
			currentPoints.forEach(p => {
				const m = L.marker([Number(p.latitude),Number(p.longitude)],{icon:pointIcon(p),title:p.label,keyboard:true});
				m.options._sxId = this.id(p);
				m.options._sxColor = this.colors[p.doctype] || '#6a7a7e';
				m.bindTooltip(this.escape(p.label), {direction:'top', offset:[0,-18]});
				m.on('click', () => selectPoint(p));
				markers.addLayer(m);
			});
			pointsById.clear();
			currentPoints.forEach(p => pointsById.set(this.id(p), p));
			// Also include ego nodes in pointsById if loaded (so clicks on ego-only nodes resolve).
			if (egoData) egoData.nodes.forEach(n => { if (n.latitude != null) pointsById.set(this.id(n), n); });
			const text = data.unavailable ? __('Record data could not be loaded.') : __('Showing {0} record points.',[currentPoints.length]) + ' ' + this.warning(data);
			this.note.toggleClass('sx-warning',!!data.unavailable).text(text);
			renderList();
			renderFilters();
			if (this.relLayer && this.relLayer.redraw) this.relLayer.redraw();
		};
		filterStore.subscribe(() => { listLimit = 100; draw(); });

		// ------ Measurement tool (shared state machine, single-click model) ------
		const measure = new Kit.MeasureTool(map, { onStatus: mapStatus });

		// ------ Pick-to-link flow ------
		const startPick = () => {
			mapStatus(__('Click a point to link it to an existing or new record.'));
			measure.onPick = async latlng => {
				measure.onPick = null;
				const dlg = new frappe.ui.Dialog({
					title: __('Link a record to this point'),
					fields: [
						{ fieldname:'doctype', label:__('Record type'), fieldtype:'Select', options:types.join('\n'), reqd:1 },
						{ fieldname:'target',  label:__('Record'),      fieldtype:'Link',   options:'Person', depends_on:'eval:doc.doctype', reqd:1,
						  description: __('Leave blank to create a new record after saving.') },
						{ fieldname:'note',    label:__('Note'),        fieldtype:'Small Text' },
					],
					primary_action_label: __('Set coordinates'),
					primary_action: async vals => {
						if (!vals.doctype) return;
						if (vals.target) {
							try {
								await frappe.call({ method:'frappe.client.set_value', args: {
									doctype: vals.doctype, name: vals.target,
									fieldname: { latitude: Number(latlng.lat).toFixed(6), longitude: Number(latlng.lng).toFixed(6), geocoding_method:'map_pick' }
								}});
								frappe.show_alert({message:__('Coordinates updated for {0}',[vals.target]), indicator:'green'});
								dlg.hide();
								draw();
							} catch (e) { frappe.msgprint(__('Could not update: ') + (e.message||e)); }
						} else {
							frappe.new_doc(vals.doctype, { latitude: Number(latlng.lat).toFixed(6), longitude: Number(latlng.lng).toFixed(6), geocoding_method:'map_pick' });
							dlg.hide();
						}
					}
				});
				// Update the Link field's options when doctype changes.
				dlg.fields_dict.doctype.$input.on('change', () => {
					const dt = dlg.get_value('doctype');
					if (dt && dlg.fields_dict.target) {
						dlg.fields_dict.target.df.options = dt;
						dlg.fields_dict.target.refresh();
					}
				});
				dlg.show();
				// Display the clicked point temporarily so the user sees what they picked.
				L.circleMarker(latlng,{radius:6,color:'#1a6670',weight:2,fillColor:'#1a6670',fillOpacity:0.4}).addTo(map).bindTooltip(dms(latlng.lat,true)+' · '+dms(latlng.lng,false)).openTooltip();
			};
			measure.activate('pick');
		};

		// ------ Full hierarchy picker (map click / manual coordinates) ------
		const startResolvePick = () => {
			mapStatus(__('Click a point to resolve its full administrative hierarchy.'));
			measure.onPick = latlng => {
				measure.onPick = null;
				L.circleMarker(latlng, { radius: 6, color: '#1a6670', weight: 2, fillOpacity: 0.35 })
					.addTo(map).bindTooltip(dms(latlng.lat, true) + ' · ' + dms(latlng.lng, false)).openTooltip();
				if (window.SirajHierarchy && window.SirajHierarchy.showPoint) {
					window.SirajHierarchy.showPoint(latlng);
				}
			};
			measure.activate('pick');
		};

		// ------ In-map toolbar (MAP TOOLS ONLY) ------
		this.toolbar = L.control.sirajToolbar({ position:'topright' }).addTo(map);
		const localPacks = new Map();
		const toggleBtn = (key, on) => { const b=this.toolbar._buttons && this.toolbar._buttons.get(key); if (b) b.classList.toggle('is-active',!!on); };
		const getBtn = (key) => this.toolbar._buttons && this.toolbar._buttons.get(key);

		// Navigate
		this.toolbar.group(__('Navigate'))
			.add({ icon:'zoom_in',   label:__('Zoom in'),    key:'nav_in',    tooltip:__('Zoom in'),    hotkey:'+', action: () => map.zoomIn() })
			.add({ icon:'zoom_out',  label:__('Zoom out'),   key:'nav_out',   tooltip:__('Zoom out'),   hotkey:'-', action: () => map.zoomOut() })
			.add({ icon:'home',      label:__('Reset view'), key:'nav_home',  tooltip:__('Home view'),  hotkey:'H', action: () => map.setView([33.3152,44.3661],4) })
			.add({ icon:'fit',       label:__('Fit to data'),key:'nav_fit',   tooltip:__('Fit data to view'), hotkey:'F', action: () => {
				if (currentPoints.length) map.fitBounds(L.latLngBounds(currentPoints.map(p=>[Number(p.latitude),Number(p.longitude)])).pad(0.15),{maxZoom:12, padding:[60,60]});
			}})
			.add({ icon:'locate_me', label:__('My location'),key:'nav_me',    tooltip:__('My location'),hotkey:'M', action: () => map.locate({setView:true,maxZoom:12,enableHighAccuracy:true}) })
			.add({ icon:'locate',    label:__('Go to coordinates'),key:'nav_goto',tooltip:__('Go to coordinates'),hotkey:'G', mode:'popover', menuTitle:__('Go to coordinates'), menu: pop => {
				const w=$('<div></div>').appendTo(pop);
				const row=$('<div style="display:flex;gap:4px"></div>').appendTo(w);
				const lat=$('<input type="number" step="any" min="-90" max="90" class="form-control input-sm" placeholder="'+__('Lat')+'">').appendTo(row);
				const lon=$('<input type="number" step="any" min="-180" max="180" class="form-control input-sm" placeholder="'+__('Lon')+'">').appendTo(row);
				$('<button type="button" class="btn btn-sm btn-primary" style="margin-top:4px">'+__('Go')+'</button>').appendTo(w).on('click',()=>{
					const la=Number(lat.val()),lo=Number(lon.val());
					if (![la,lo].every(Number.isFinite)||Math.abs(la)>90||Math.abs(lo)>180) return;
					map.setView([la,lo],Math.max(8,map.getZoom()));
				});
			}});

		// Basemap switcher (Standard / Satellite / Hybrid / Offline)
		const basemap = window.SirajBasemap.attach(map);
		if (this._basemapInit) {
			if (this._basemapInit.offlineLayer) basemap.setOfflineLayer(this._basemapInit.offlineLayer);
			basemap.setStandardLayer(this._basemapInit.standardLayer, this._basemapInit.standardOverlay);
		}
		basemap.toolbarGroup(this.toolbar);
		this.toolbar.separator();

		// Measure group
		this.toolbar.group(__('Measure'))
			.add({ icon:'ruler',   label:__('Measure distance'), key:'measure_dist', tooltip:__('Distance'), hotkey:'D', action: () => measure.activate('distance') })
			.add({ icon:'area',    label:__('Measure area'),     key:'measure_area', tooltip:__('Area'),     hotkey:'A', action: () => measure.activate('area') })
			.add({ icon:'radius',  label:__('Measure radius'),   key:'measure_rad',  tooltip:__('Radius'),   hotkey:'R', action: () => measure.activate('radius') })
			.add({ icon:'bearing', label:__('Measure bearing'),  key:'measure_brg',  tooltip:__('Bearing'),  hotkey:'Y', action: () => measure.activate('bearing') })
			.add({ icon:'clear',   label:__('Clear measurements'),key:'measure_clear',tooltip:__('Clear measurement'), hotkey:'C', action: () => measure.clear() });
		this.toolbar.separator();

		// Pick
		this.toolbar.group(__('Pick'))
			.add({ icon:'pick', label:__('Pick point to link'), key:'pick', tooltip:__('Pick a point to link a record'), hotkey:'P', action: startPick })
			.add({ icon:'link_chain', label:__('Resolve hierarchy'), key:'hierarchy_pick', tooltip:__('Resolve country to community at a map point'), hotkey:'V', action: startResolvePick })
			.add({ icon:'coordinates', label:__('Resolve coordinates'), key:'hierarchy_coords', tooltip:__('Type latitude and longitude to resolve the hierarchy'), action: () => { if (window.SirajHierarchy) window.SirajHierarchy.showCoordinateDialog(); } });
		this.toolbar.separator();

		// Overlays (toggles)
		this.toolbar.group(__('Overlays'))
			.add({ icon:'cluster', label:__('Marker clusters'), key:'clusters', tooltip:__('Cluster markers'), hotkey:'K', mode:'toggle', active:true, action: function() {
				clustered=!clustered; this.toolbar.setActive('clusters',clustered);
				map.removeLayer(markers);
				// lease.cluster is false when the plugin could not attach to the
				// leased build: toggling must not call a missing constructor.
				markers = (clustered && lease.cluster)
					? L.markerClusterGroup({maxClusterRadius:45,showCoverageOnHover:false,spiderfyOnMaxZoom:true,iconCreateFunction:clusterIcon})
					: L.featureGroup();
				markers.addTo(map); draw();
			}.bind(this)})
			.add({ icon:'lines', label:__('Relationship lines'), key:'rel_lines', tooltip:__('Relationship lines'), hotkey:'L', mode:'toggle', action: async function() {
				const btn=$(this);
				if (overlayEnabled) { overlayEnabled=false; map.removeLayer(this.relLayer.layer); this.toolbar.setActive('rel_lines',false); return; }
				btn.prop('disabled',true);
				try { await ensureRelData(); overlayEnabled=true; this.relLayer.layer.addTo(map); this.toolbar.setActive('rel_lines',true); draw(); }
				catch { mapStatus(__('Unable to load relationship lines.'),true); }
				finally { btn.prop('disabled',false); }
			}.bind(this)});

		// Selection group (shown in dock; actions act on the selected entity).
		const selGroup = this.toolbar.group(__('Selection'));
		selGroup.add({ icon:'ego',      label:__('Show connections'),  key:'sel_ego',     tooltip:__('Show connections of selected'), hotkey:'S', action: () => { if (!selectedNode) { mapStatus(__('Select a record first.'),true); return; } loadEgo(egoDepth); }});
		selGroup.add({ icon:'isolate',  label:__('Isolate selection'), key:'sel_isolate', tooltip:__('Isolate selection'), hotkey:'I', mode:'toggle', active:false, action: function() { isolateSelected=!isolateSelected; this.toolbar.setActive('sel_isolate',isolateSelected); if(selectedNode) renderEgo(); }.bind(this) });
		selGroup.add({ icon:'link_add', label:__('Add relationship'),  key:'link_add',    tooltip:__('Add relationship to selected'), hotkey:'N', action: () => { if(!selectedNode){mapStatus(__('Select a record first.'),true);return;} addRelationship(null); }});
		selGroup.add({ icon:'link_chain', label:__('Hierarchy of selected'), key:'hierarchy_selected', tooltip:__('Resolve the full hierarchy of the selected record'), action: () => {
			if (!selectedNode || selectedNode.latitude == null || selectedNode.longitude == null) { mapStatus(__('Select a mapped record first.'), true); return; }
			if (window.SirajHierarchy) window.SirajHierarchy.showPoint({ lat: selectedNode.latitude, lng: selectedNode.longitude });
		}});
		selGroup.add({ icon:'back',     label:__('Back'),              key:'sel_back',    tooltip:__('Back to previous selection'), hotkey:'Backspace', action: function() { if (selectionTrail.length) { const prev = selectionTrail.pop(); const n = pointsById.get(this.id(prev)); if(n) selectNode(n); else { selectionTrail.length=0; clearSelection(); } } else clearSelection(); }.bind(this) });
		selGroup.add({ icon:'eraser',   label:__('Clear selection'),   key:'sel_clear',   tooltip:__('Clear selection'), hotkey:'Esc', action: clearSelection });

		// Toolbar visibility toggle + help.
		const tbarGroup = this.toolbar.group(__('Toolbar'));
		tbarGroup.add({ icon:'panel_left', label:__('Hide toolbar'), key:'toolbar_toggle', tooltip:__('Show/hide toolbar'), hotkey:'\\', action: function() {
			const visible = this.toolbar.toggle();
			$(this).toggleClass('is-active', !visible);
			mapStatus(visible ? '' : __('Toolbar hidden — press \\ to show.'));
		}.bind(this)});

		// Helper for svg icons inside popover markup (declared before use so
		// the Charts/Share buttons below can reference it at init time).
		function svgText(name) { return (window.SirajMapAdvanced && window.SirajMapAdvanced.svg) ? window.SirajMapAdvanced.svg(name) : ''; }

		// Charts / share / palette / help — advanced overlays group.
		const advGroup = this.toolbar.group(__('Insights'));
		if (window.SirajMapAdvanced && window.SirajMapAdvanced.charts) {
			advGroup.add({ icon:'area', label:__('Charts'), key:'charts', tooltip:__('Quick charts for current view'), hotkey:'Q', mode:'popover', menuTitle:__('Quick charts'), menu: pop => {
				const wrap = $('<div class="sx-chart-card"></div>').appendTo(pop);
				const st = filterStore.get();
				const visible = currentPoints.filter(p => !(st.search && !(p.label||'').toLowerCase().includes(String(st.search).toLowerCase()))
					&& !(st.types && st.types.length && !st.types.includes(p.doctype)));
				const byType = {}; visible.forEach(p => byType[p.doctype] = (byType[p.doctype]||0)+1);
				const palette = ['#126a68','#c69a21','#6a4fa0','#b04b5a','#2d8659','#4a7fb8'];
				const donutParts = Object.keys(byType).map((k,i)=>({label: __(k), v:byType[k], color: palette[i%palette.length]}));
				$('<h6></h6>').text(__('Records by type')).appendTo(wrap);
				$(window.SirajMapAdvanced.charts.donutChart(donutParts)).appendTo(wrap);
				$('<h6 style="margin-top:10px"></h6>').text(__('Top 8 record types')).appendTo(wrap);
				const barVals = Object.keys(byType).sort((a,b)=>byType[b]-byType[a]).slice(0,8).map(k=>({label: __(k).split(' ')[0], v:byType[k]}));
				$(window.SirajMapAdvanced.charts.barChart(barVals)).appendTo(wrap);
			}});
		}
		advGroup.add({ icon:'share', label:__('Share / print'), key:'share', tooltip:__('Share link, copy GeoJSON, print'), mode:'popover', menuTitle:__('Share'), menu: pop => {
			const wrap = $('<div></div>').appendTo(pop);
			$('<div class="sx-share-grid"></div>').appendTo(wrap)
				.append($('<button type="button"></button>').html(svgText('share')+ ' ' +__('Copy link')).on('click', () => {
					const c = map.getCenter(); const z = map.getZoom();
					const url = location.origin + location.pathname + '#map=' + z + '/' + c.lat.toFixed(5) + '/' + c.lng.toFixed(5);
					navigator.clipboard && navigator.clipboard.writeText(url).then(()=>mapStatus(__('Map link copied to clipboard.')));
				}))
				.append($('<button type="button"></button>').html(svgText('geojson')+ ' ' +__('GeoJSON visible')).on('click', () => {
					const st = filterStore.get();
					const visible = currentPoints.filter(p => !(st.search && !(p.label||'').toLowerCase().includes(String(st.search).toLowerCase()))
						&& !(st.types && st.types.length && !st.types.includes(p.doctype)));
					const fc = { type:'FeatureCollection', features: visible.map(p => ({
						type:'Feature', properties:{name:p.label, doctype:p.doctype}, geometry:{type:'Point', coordinates:[Number(p.longitude||p.lng||0), Number(p.latitude||p.lat||0)]},
					}))};
					const blob = new Blob([JSON.stringify(fc,null,2)], {type:'application/geo+json'});
					const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'siraj-selection.geojson'; a.click();
					URL.revokeObjectURL(a.href);
				}))
				.append($('<button type="button"></button>').html(svgText('print')+ ' ' +__('Print map')).on('click', () => window.print()))
				.append($('<button type="button"></button>').html(svgText('cmd')+ ' ' +__('Commands (Ctrl-K)')).on('click', () => {
					this.toolbar._closeAll && this.toolbar._closeAll();
					openExplorerPalette(this);
				}));
		}});

		// Help / hotkeys button (generated from TOOL_SPEC — single source of truth).
		const helpGroup = this.toolbar.group(__('Help'));
		helpGroup.add({ icon:'cmd', label:__('Command palette'), key:'palette', tooltip:__('Command palette'), hotkey:'Ctrl+K', mode:'momentary', action: () => openExplorerPalette(this) });
		helpGroup.add({ icon:'help', label:__('Help & hotkeys'), key:'help', tooltip:__('Help & hotkeys'), mode:'popover', action: function() {
			if (!Kit.helpOverlay) return;
			const node = Kit.helpOverlay();
			const dlg = new frappe.ui.Dialog({ title: __('Map tools & hotkeys'), primary_action_label: __('Close'), primary_action: () => dlg.hide() });
			$(dlg.body).append(node);
			dlg.show();
		}});

		function openExplorerPalette(selfRef) {
			if (!window.SirajMapAdvanced) return;
			const cmds = [
				{ label:__('Zoom in'), icon:'zoom_in', hotkey:'+', action:() => map.zoomIn() },
				{ label:__('Zoom out'), icon:'zoom_out', hotkey:'-', action:() => map.zoomOut() },
				{ label:__('Reset view'), icon:'home', hotkey:'H', action:() => map.setView([33.3152,44.3661],4) },
				{ label:__('Fit data'), icon:'fit', hotkey:'F', action:() => { if(currentPoints.length) map.fitBounds(L.latLngBounds(currentPoints.map(p=>[Number(p.latitude),Number(p.longitude)])).pad(0.15),{maxZoom:12,padding:[60,60]}); } },
			{ label:__('Toggle clusters'), icon:'cluster', hotkey:'K', action:() => { const b = getBtn('clusters'); b && b.click(); } },
			{ label:__('Relationship lines'), icon:'lines', hotkey:'L', action:() => { const b = getBtn('rel_lines'); b && b.click(); } },
				{ label:__('Measure distance'), icon:'ruler', hotkey:'D', action:() => measure.activate('distance') },
				{ label:__('Print map'), icon:'print', hotkey:'Ctrl+P', action:() => window.print() },
				{ label:__('Open records panel'), icon:'panel_left', action:() => { if(selfRef.records) selfRef.records.toggle(); } },
				{ label:__('Clear selection'), icon:'eraser', hotkey:'Esc', action:clearSelection },
			];
			window.SirajMapAdvanced.openCommandPalette(map, cmds);
		}

		// Hotkey handler (driven by TOOL_SPEC hotkey field).
		const HOTKEY_MAP = {};
		(Kit.TOOL_SPEC||[]).forEach(spec => { if (spec.hotkey && spec.key) HOTKEY_MAP[String(spec.hotkey).toLowerCase()] = spec.key; });
		const self = this;
		L.DomEvent.on(document, 'keydown', function(e) {
			if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
			const k = e.key;
			const code = k === 'Escape' ? 'esc' : k === 'Enter' ? 'enter' : k === 'Backspace' ? 'backspace' : k.toLowerCase();
			const target = HOTKEY_MAP[code];
			if (!target) return;
			e.preventDefault();
			switch (target) {
				case 'sel_clear': clearSelection(); break;
				case 'sel_back': if (selectionTrail.length) { const prev = selectionTrail.pop(); const n = pointsById.get(self.id(prev)); if(n) selectNode(n); else clearSelection(); } break;
				case 'sel_isolate': isolateSelected=!isolateSelected; if(selectedNode) renderEgo(); break;
				case 'sel_ego': if(selectedNode) loadEgo(egoDepth); break;
				case 'sel_depth1': if(selectedNode) loadEgo(1); break;
				case 'sel_depth2': if(selectedNode) loadEgo(2); break;
				case 'sel_depth3': if(selectedNode) loadEgo(3); break;
				case 'link_add': if(selectedNode) addRelationship(null); else mapStatus(__('Select a record first.'),true); break;
				case 'sel_open': if(selectedNode) frappe.set_route('Form', selectedNode.doctype, selectedNode.name); break;
			}
		});

		// Empty the legacy top strip (we now use appPanel + in-canvas dock).
		this.tools.empty();

		draw();
		this.showDetails(__('Geographic map'), [[__('About this view'),__('Map tools (navigate, basemap, measure, pick, overlays, selection) live in the dock on the right edge of the map. Records, filters, and export live in the panel at the upper left. Press ? or the Help button for the full hotkey list.')]]);
		if (currentPoints.length) {
			try {
				map.fitBounds(L.latLngBounds(currentPoints.map(p=>[Number(p.latitude),Number(p.longitude)])).pad(0.15),{maxZoom:12, padding:[60,60]});
			} catch(_) { /* invalid/empty bounds — ignore */ }
		}
		// Invalidate size whenever the canvas or its ancestors resize. If
		// Leaflet's cached size was 0 (init happened before layout) a plain
		// invalidateSize still re-projects tiles correctly because the
		// deferred init above waits for real size — but we still force a
		// hard reset of the view if getSize disagrees with the DOM by >2px
		// so that any late layout (sidebar toggle, mobile orientation change)
		// re-centers the projection rather than leaving tiles at pixel (0,0).
		const ensureSize = () => {
			if (this.map !== map) return;
			const w = this.canvas[0].clientWidth, h = this.canvas[0].clientHeight;
			if (w < 20 || h < 20) return false;
			const sz = map.getSize();
			if (Math.abs(sz.x - w) > 2 || Math.abs(sz.y - h) > 2) {
				map.invalidateSize(false);
				// If size was previously near-zero, _resetView explicitly to
				// force tiles to re-fetch at the new pixel origin.
				if (sz.x < 20 || sz.y < 20) {
					map.setView(map.getCenter() || initCenter, map.getZoom() || initZoom, { animate: false });
				}
			}
			return true;
		};
		const tryInvalidate = delay => {
			setTimeout(() => {
				if (this.map !== map) return;
				if (ensureSize()) return;
				if (delay < 1600) tryInvalidate(delay * 2);
			}, delay);
		};
		tryInvalidate(50);
		requestAnimationFrame(() => ensureSize());
		setTimeout(() => ensureSize(), 250);
		setTimeout(() => ensureSize(), 800);
		if (window.ResizeObserver && !this._geoResizeObs) {
			this._geoResizeObs = new ResizeObserver(() => {
				if (this.map !== map) return;
				const w = this.canvas[0].clientWidth, h = this.canvas[0].clientHeight;
				if (!w || !h) return;
				const sz = map.getSize && map.getSize();
				if (sz && Math.abs(sz.x - w) < 1 && Math.abs(sz.y - h) < 1) return;
				map.invalidateSize();
			});
			this._geoResizeObs.observe(this.canvas[0]);
		}
		if (!this._geoShowHooked) {
			this._geoShowHooked = true;
			const revalidate = () => {
				if (this.map !== map) return;
				const w = this.canvas[0].clientWidth, h = this.canvas[0].clientHeight;
				if (!w || !h) return;
				setTimeout(()=>{ if (this.canvas[0].clientWidth && this.canvas[0].clientHeight) map.invalidateSize(); }, 50);
			};
			$(document).on('page_change section-toggled form-refresh list_view_rendered', revalidate);
		}

		/* ----- Advanced overlays (stats, readout, minimap, box-select) ----- */
		if (window.SirajMapAdvanced) {
			const self2 = this;
			// Counts belong under the map, not on top of the panel: canvas and
			// dock share one grid cell (a shell), so the dock is a real row
			// instead of a third grid item landing in the details column.
			let shell = this.canvas.parent('.sx-map-shell');
			if (!shell.length) {
				shell = this.canvas.wrap('<div class="sx-map-shell"></div>').parent();
			}
			let statsHost = shell.children('.sx-map-dock');
			if (!statsHost.length) {
				statsHost = $('<div class="sx-map-dock" role="status" aria-live="polite" aria-label="'
					+ __('Map statistics') + '"></div>').appendTo(shell);
			}
			const adv = window.SirajMapAdvanced.attach(map, {
				statsHost: statsHost[0],
				getData: () => {
					const st = filterStore.get();
					const visible = currentPoints.filter(p => {
						if (st.search && !(p.label||'').toLowerCase().includes(String(st.search).toLowerCase())) return false;
						if (st.types && st.types.length && !st.types.includes(p.doctype)) return false;
						return true;
					});
					const typeCounts = {};
					visible.forEach(p => { typeCounts[p.doctype] = (typeCounts[p.doctype]||0)+1; });
					// Relationship lines live on this.relLayer.layer — the old
					// overlayLines variable does not exist in this module.
					let edgesCount = 0;
					try {
						if (self2.relLayer && self2.relLayer.layer && map.hasLayer(self2.relLayer.layer)) {
							edgesCount = (currentEdges && currentEdges.length) || 0;
						}
					} catch(_) {}
					return {
						total: data.points ? data.points.length : 0,
						visible: visible.length,
						selected: selectedNode ? 1 : 0,
						edges: edgesCount,
						typeCounts,
						truncated: !!(data && data.truncated && data.truncated.length),
					};
				},
				minimap: { /* default OSM — cheap, sufficient for context */ },
				onBoxSelect: (bounds) => {
					const hits = currentPoints.filter(p => bounds.contains([Number(p.latitude),Number(p.longitude)]));
					if (hits.length === 1) { selectNode(hits[0]); return; }
					if (hits.length > 1) mapStatus(__('{0} records in selection area', [hits.length]));
				},
			});
			this._adv = adv;
			// Re-render stats dock safely (swallow errors from stale events
			// during map teardown so they don't surface to the console).
			const refresh = () => { try { adv && adv.refresh && adv.refresh(); } catch(_) {} };
			filterStore.subscribe(refresh);
			map.on('layeradd layerremove zoomend moveend', refresh);
			map.on('click', () => setTimeout(refresh, 20));
			setTimeout(refresh, 100);
		}
		} catch (err) {
			// Top-level diagnostic catch so any mid-render error surfaces in
			// console instead of silently aborting and leaving a blank map.
			console.error('[SIRAJ] geography render failed:', err);
			try {
				if (this.note) this.note.addClass('sx-warning').text(
					__('Map failed to render: {0}', [sirajErrText(err)])
				);
			} catch (_) {}
		}
	}
	async relationships(data, renderId) {
		await frappe.require(['/assets/siraj_research/vendor/vis-network/vis-network.min.js', ('/assets/siraj_research/css/siraj_explorer.css')]);
		if (renderId !== this.renderId) return;
		this.canvas.addClass('sx-graph');
		const types = [...new Set(data.nodes.map(n => n.doctype))];
		this.showLegend(types);
		const all = new Map(data.nodes.map(n => [this.id(n), n]));
		const edgeLookup = new Map(data.edges.map(e => [e.name, e]));
		const nodeSet = new vis.DataSet();
		const edgeSet = new vis.DataSet();
		let currentEdges = [], currentNodes = [], history = [], trail = [], currentId = null, centerIds = [];
		let searchTerm = '', selectedType = '', edgeType = '', hideEnded = false, evidenceOnly = false, evidenceLoaded = false, layout = 'force', maxDistance = 1, nodeLimit = 400;
		let centerButton, resetButton;

		// Build a unified pool of "centerable" records covering all four map-capable
		// core types plus other relatable endpoints so users can centre on any
		// person, place, institution, or unit (and deployments/events/sources that
		// appear as relationship endpoints).
		const CENTERABLE_TYPES = ['Person', 'Institution', 'Place', 'Military Unit', 'Operational Deployment', 'Siraj Event', 'Source'];
		const centerItems = data.nodes
			.filter(n => CENTERABLE_TYPES.indexOf(n.doctype) >= 0)
			.map(n => ({ id: this.id(n), label: n.label, sub: n.name, doctype: n.doctype }))
			.sort((a, b) => a.label.localeCompare(b.label));
		const graphHost = $('<div class="sx-graph-host"></div>').appendTo(this.canvas);
		const matrixHost = $('<div class="sx-atlas-matrix"></div>').hide().appendTo(this.canvas);
		// Generate a data-URI for each doctype so the network shows the same
		// glyph+colour that appears on map pins, list avatars, and form pills.
		const nodeImageCache = new Map();
		const nodeImage = doctype => {
			if (nodeImageCache.has(doctype)) return nodeImageCache.get(doctype);
			const colour = this.colors[doctype] || '#6a7a7e';
			// Use the server/boot GLYPH strings directly (just path/circle fragments
			// on a 24×24 grid), so we can draw them white inside a coloured disc.
			const meta = (window.sirajRecordMeta && window.sirajRecordMeta.glyphs) ? window.sirajRecordMeta.glyphs[doctype] : null;
			const glyphPaths = meta || (window.sirajIcons && window.sirajIcons.types[doctype] && window.sirajIcons.types[doctype].replace
				? window.sirajIcons.types[doctype]
				: '<path d="M6 3h9l3 3v15H6Z"/><path d="M9 10h6M9 14h6"/>');
			const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48"><circle cx="24" cy="24" r="21" fill="${colour}" stroke="#fff" stroke-width="3"/><g transform="translate(12 12) scale(1)" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${glyphPaths}</g></svg>`;
			const uri = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
			nodeImageCache.set(doctype, uri);
			return uri;
		};
		const itemGlyph = (doctype, size) => {
			const c = this.colors && this.colors[doctype] ? this.colors[doctype] : '#6a7a7e';
			const s = size || 14, pad = Math.ceil(s/3);
			const g = (window.sirajIcons && window.sirajIcons.svg)
				? window.sirajIcons.svg(doctype, {size: Math.round(s*0.7)})
				: '';
			return `<span class="sx-item-glyph" style="background:${c};width:${s+pad}px;height:${s+pad}px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;color:#fff;flex-shrink:0">${g}</span>`;
		};
		const CARET_SVG = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>';
		const escapeHtml = s => String(s == null ? '' : s).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
		const fmtValue = v => {
			if (v == null || v === '') return '';
			if (typeof v === 'object') {
				if (v.type === 'link') return v.title || v.name;
				if (v.type === 'attach') return v.url;
				return JSON.stringify(v);
			}
			return String(v);
		};
		this.network = new vis.Network(graphHost[0], { nodes: nodeSet, edges: edgeSet }, {
			interaction: { hover: true, navigationButtons: true, keyboard: true },
			physics: { stabilization: { iterations: 100 }, barnesHut: { gravitationalConstant: -5000, springLength: 150 } },
			nodes: { shape: 'circularImage', size: 22, borderWidth: 3, color: { border:'#fff', background:'#6a7a7e' }, font: { size:13, color:'#233b37' } },
			edges: { color: { color: '#9aa9b1', highlight: '#267b77' }, smooth: { type: 'dynamic' }, font: { size: 11, align: 'middle' } }
		});
		const showNode = (id, remember = true) => {
			const node = all.get(id);
			if (!node || !nodeSet.get(id)) return;
			if (remember && currentId && currentId !== id) history.push(currentId);
			currentId = id;
			if (centerButton) centerButton.prop('disabled', false);
			this.network.selectNodes([id]);
			this.network.focus(id, { scale: 1, animation: { duration: 400 } });
			this.showDetails(node.label, [[__('Type'), __(node.doctype)], [__('ID'), node.name], ...Object.entries(node.details || {}).map(([label, value]) => [__(label), value])], node);
			const connected = currentEdges.filter(e => JSON.stringify(e.source) === id || JSON.stringify(e.target) === id);
			// Connections heading with an inline "+ Add" button that opens the
			// dialog pre-filled to THIS selected node — keeps the action in the
			// context of the item the user just clicked.
			const connHead = $('<div class="sx-neighbors-head"></div>').appendTo(this.aside);
			$('<h5 class="sx-neighbors-heading"></h5>').text(__('Connections ({0})', [connected.length])).appendTo(connHead);
			$('<button type="button" class="btn btn-primary btn-xs sx-conn-add" aria-label="' + __('Add relationship from this record') + '">+ ' + __('Add') + '</button>')
				.on('click', () => {
					this.openAddRelationshipDialog(node, null, { onSaved: () => refreshGraph() });
				})
				.appendTo(connHead);
			// On-demand expansion: pull this record's direct neighbourhood
			// from the server and merge it into the current view.
			$('<button type="button" class="btn btn-default btn-xs sx-conn-expand" aria-label="' + __("Expand this record's connections") + '">' + __('Expand') + '</button>')
				.on('click', () => expandNode(node))
				.appendTo(connHead);
			if (!connected.length) $('<p class="sx-muted"></p>').text(__('No visible connections in this view. Use + Add to create one from this record.')).appendTo(this.aside);
			connected.forEach(edge => {
				const sourceId = JSON.stringify(edge.source), targetId = JSON.stringify(edge.target);
				const neighbor = all.get(sourceId === id ? targetId : sourceId);
				if (!neighbor) return;
				const row = $('<div class="sx-neighbor"></div>').appendTo(this.aside);
				this.button(edge.type || __('Relationship'), () => showEdge(edge)).addClass('sx-edge-link').appendTo(row);
				this.button(neighbor.label, () => showNode(this.id(neighbor))).addClass('sx-neighbor-link').appendTo(row);
			});

			// Suggested partners — quick "+" chips for likely missing edges.
			const suggestions = suggestPartners(id);
			if (suggestions.length) {
				$('<h5 class="sx-neighbors-heading"></h5>').text(__('Suggested connections')).appendTo(this.aside);
				const chipRow = $('<div class="sx-suggest-row"></div>').appendTo(this.aside);
				suggestions.forEach(other => {
					const chip = $('<button type="button" class="btn btn-xs btn-default sx-suggest-chip"></button>')
						.append(itemGlyph(other.doctype, 14))
						.append($('<span></span>').text(other.label))
						.on('click', () => {
							this.openAddRelationshipDialog(node, other, { onSaved: () => refreshGraph() });
						})
						.appendTo(chipRow);
				});
			}
		};
		// On-demand node expansion: fetch the selected record's direct
		// network from the server and merge unseen records/edges into the
		// loaded graph, then re-render with the node still selected.
		const expandNode = async node => {
			try {
				const res = await frappe.call({ method: 'siraj_research.api.map_relations.get_entity_network',
					args: { doctype: node.doctype, name: node.name, depth: 1, limit_nodes: 400, limit_edges: 600 } });
				if (renderId !== this.renderId) return;
				const net = res.message || {};
				let added = 0;
				(net.nodes || []).forEach(n => {
					const id = this.id(n);
					if (!all.has(id)) { all.set(id, n); data.nodes.push(n); added++; }
				});
				(net.edges || []).forEach(e => {
					if (!edgeLookup.has(e.name)) { edgeLookup.set(e.name, e); data.edges.push(e); }
				});
				update();
				this.note.text(added
					? __('Added {0} new record(s) from this connection.', [added])
					: __('All direct connections are already visible.'));
				showNode(this.id(node), false);
			} catch (err) {
				if (renderId === this.renderId) {
					this.note.text(__('Unable to expand this record.')).addClass('sx-warning');
				}
			}
		};
		const edgeCache = {};
		let edgeSeq = 0;
		const showEdge = edge => {
			if (!edge) return;
			currentId = null;
			if (centerButton) centerButton.prop('disabled', true);
			renderEdgePanel(edge);
		};
		const renderEdgePanel = async edge => {
			const E_TABS = [
				{ id:'overview', label: __('Overview') },
				{ id:'fields',   label: __('Details') },
				{ id:'evidence', label: __('Evidence') },
				{ id:'endpoints',label: __('Endpoints') },
			];
			const state = { tab: 'overview', sections: {} };

			this.aside.removeClass('sx-panel-hidden').empty();

			// Header
			const head = $('<div class="sx-panel-head"></div>').appendTo(this.aside);
			const title = $('<div class="sx-panel-title"></div>').appendTo(head);
			title.append(itemGlyph('Relationship', 28));
			const heading = $('<h4></h4>').attr('title', edge.type || edge.name)
				.text(edge.type ? __(edge.type) : __('Relationship')).appendTo(title);
			$('<span class="sx-type-chip"></span>').text(__('Relationship')).appendTo(title);
			if (edge.is_current || !edge.end_date) {
				$('<span class="sx-status-chip sx-status-active"></span>').text(__('Current')).appendTo(title);
			} else {
				$('<span class="sx-status-chip sx-status-ended"></span>').text(__('Ended')).appendTo(title);
			}
			const actions = $('<div class="sx-panel-actions"></div>').appendTo(head);
			$('<button type="button" class="btn btn-link btn-sm"></button>')
				.text(__('Add related'))
				.on('click', () => {
					const a = all.get(JSON.stringify(edge.source)), b = all.get(JSON.stringify(edge.target));
					this.openAddRelationshipDialog(a, null, { onSaved: () => refreshGraph() });
				})
				.appendTo(actions);
			$('<button type="button" class="btn btn-link btn-sm"></button>')
				.text(__('Open record'))
				.on('click', () => frappe.set_route('Form', 'Relationship', edge.name))
				.appendTo(actions);
			$('<button type="button" class="sx-panel-close"></button>').attr('aria-label', __('Close details')).html('&times;')
				.on('click', () => this.aside.addClass('sx-panel-hidden'))
				.appendTo(actions);

			// Direction banner
			const banner = $('<div class="sx-edge-banner"></div>').appendTo(this.aside);
			[['subject', edge.source], ['object', edge.target]].forEach(([role, key]) => {
				const id = JSON.stringify(key), node = all.get(id);
				const side = $('<div class="sx-edge-endpoint"></div>').addClass('sx-edge-' + role).appendTo(banner);
				if (node) {
					side.append(itemGlyph(node.doctype, 22));
					const txt = $('<div class="sx-edge-ep-text"></div>').appendTo(side);
					$('<span class="sx-edge-ep-role"></span>').text(role === 'subject' ? __('Subject') : __('Object')).appendTo(txt);
					$('<button type="button" class="btn btn-link btn-xs sx-edge-ep-name"></button>')
						.text(node.label)
						.attr('title', node.label + ' · ' + node.name)
						.on('click', () => showNode(id))
						.appendTo(txt);
				} else {
					side.append(itemGlyph('Source', 22));
					$('<div class="sx-edge-ep-text"></div>')
						.append($('<span class="sx-edge-ep-role"></span>').text(role === 'subject' ? __('Subject') : __('Object')))
						.append($('<span class="sx-muted"></span>').text(key[1] || ''))
						.appendTo(side);
				}
			});
			const arrow = $('<div class="sx-edge-arrow" aria-hidden="true"></div>').appendTo(banner);
			arrow.html(/^(directed|one.way)$/i.test(edge.direction || '') ? '→' : '↔');

			// Tab bar
			const tabBar = $('<div class="sx-panel-tabs" role="tablist"></div>').appendTo(this.aside);
			const tabBody = $('<div class="sx-panel-body" role="tabpanel"></div>').appendTo(this.aside);
			const setBadge = (tabId, text) => {
				const b = tabBar.find('.sx-tab-badge[data-tab-badge="'+tabId+'"]');
				if (text == null || text === '' || text === 0) b.text('').hide(); else b.text(String(text)).show();
			};
			const section = (tabId, key, titleText, countNode) => {
				const secKey = tabId + ':' + key;
				const stored = state.sections[secKey];
				const isOpen = stored == null ? true : !!stored;
				const sec = $('<details class="sx-section"></details>').attr('data-sx-section', secKey);
				if (isOpen) sec.attr('open', 'open');
				const sum = $('<summary></summary>').appendTo(sec);
				sum.append($('<span class="sx-section-caret">' + CARET_SVG + '</span>'));
				const lbl = $('<span class="sx-section-label"></span>');
				// The profile engine passes a localised label node; keep the
				// same contract as the entity panel's section() builder.
				if (typeof titleText === 'string') lbl.text(titleText); else lbl.append(titleText);
				sum.append(lbl);
				if (countNode != null) {
					const c = $('<span class="sx-section-count"></span>');
					c.text(String(typeof countNode === 'function' ? '…' : countNode));
					sum.append(c);
				}
				const body = $('<div class="sx-section-body"></div>').appendTo(sec);
				sum.on('click', ev => {
					ev.preventDefault();
					const opening = !sec.attr('open');
					if (opening) sec.attr('open','open'); else sec.removeAttr('open');
					state.sections[secKey] = opening;
				});
				return sec;
			};
			const switchTab = id => {
				state.tab = id;
				tabBar.find('button').removeClass('btn-primary').addClass('btn-default').attr('aria-selected','false');
				tabBar.find('button[data-tab="'+id+'"]').removeClass('btn-default').addClass('btn-primary').attr('aria-selected','true');
				renderTab(id);
			};
			E_TABS.forEach(t => $('<button type="button" class="btn btn-xs" role="tab"></button>')
				.addClass(state.tab===t.id?'btn-primary':'btn-default')
				.attr({'data-tab':t.id, 'aria-selected': state.tab===t.id ? 'true':'false'})
				.html(t.label + '<span class="sx-tab-badge" data-tab-badge="'+t.id+'"></span>')
				.on('click', () => switchTab(t.id))
				.appendTo(tabBar));

			const renderTab = id => {
				tabBody.empty();
				if (edgeCache[edge.name]) { mountTab(id, edgeCache[edge.name]); return; }
				const loading = $('<div class="sx-panel-loading"></div>')
					.html('<span>⏳</span> ' + __('Loading…'))
					.appendTo(tabBody);
				const seq = ++edgeSeq;
				frappe.call({ method:'siraj_research.api.relationship_profile.get_relationship_profile', args:{ name: edge.name } })
					.then(r => {
						if (seq !== edgeSeq) return;
						edgeCache[edge.name] = r.message || {};
						mountTab(id, edgeCache[edge.name]);
					})
					.catch(e => {
						if (seq !== edgeSeq) return;
						tabBody.empty();
						const err = $('<div class="sx-panel-error"></div>').appendTo(tabBody);
						$('<div></div>').text(__('Could not load details: {0}', [sirajErrText(e)])).appendTo(err);
						$('<button type="button" class="btn btn-xs btn-default"></button>')
							.text(__('Retry'))
							.on('click', () => { delete edgeCache[edge.name]; renderTab(id); })
							.appendTo(err);
					});
			};

			const mountTab = (id, prof) => {
				tabBody.empty();
				if (!prof) return;
				const pane = $('<div class="sx-tab-pane" data-tab-pane="'+id+'"></div>').appendTo(tabBody);

				if (id === 'overview') {
					const metaRows = [];
					if (prof.header && prof.header.status) metaRows.push([__('Status'), __(prof.header.status)]);
					metaRows.push([__('Direction'), (/^(directed|one.way)$/i.test((prof.header && prof.header.direction) || edge.direction || '') ? __('Directed') : __('Symmetric'))]);
					metaRows.push([__('Ongoing'), prof.header && prof.header.is_current ? __('Yes') : __('No')]);
					if (edge.description) metaRows.push([__('Description'), edge.description]);
					metaRows.push([__('Modified'), prof.header && prof.header.modified]);
					metaRows.push([__('Owner'), prof.header && prof.header.owner]);
					if (prof.permissions) {
						const perms = [];
						if (prof.permissions.can_write) perms.push(__('can edit'));
						if (prof.permissions.can_create) perms.push(__('can link'));
						if (perms.length) metaRows.push([__('Permissions'), perms.join(', ')]);
					}
					const sec = section('overview', 'meta', __('Relationship details')).appendTo(pane);
					const dl = $('<dl></dl>').appendTo(sec.find('.sx-section-body'));
					metaRows.forEach(([k, v]) => {
						if (v == null || v === '') return;
						$('<dt></dt>').text(k).appendTo(dl);
						$('<dd></dd>').attr('dir', 'auto').text(String(v)).appendTo(dl);
					});

					const counters = prof.counters || { evidence: Number(edge.evidence_count)||0, external_identifiers: 0 };
					const chipData = [
						{ label: __('Evidence'), n: counters.evidence || 0, color:'#53706b' },
						{ label: __('External IDs'), n: counters.external_identifiers || 0, color:'#6a7a7e' },
					];
					const nsSec = section('overview','counters',__('Summary')).appendTo(pane);
					const chipRow = $('<div class="sx-chip-row"></div>').appendTo(nsSec.find('.sx-section-body'));
					chipData.forEach(c => $('<span class="siraj-chip is-on" style="--chip-color:'+c.color+'"></span>')
						.html('<span class="siraj-chip-label">'+c.label+'</span><span class="siraj-chip-count">'+c.n+'</span>')
						.appendTo(chipRow));
					setBadge('evidence', counters.evidence || null);

				} else if (id === 'fields') {
					if (window.SirajProfileFields) {
						window.SirajProfileFields.mountFields({
							container: pane,
							profile: prof,
							sectionFactory: section,
							tables: [], // Relationship tables live in the Evidence tab.
							onCount: n => setBadge('fields', n || null),
						});
					} else {
						let fieldCount = 0;
						(prof.sections||[]).forEach(secDef => {
							const fields = secDef.fields || [];
							if (!fields.length) return;
							fieldCount += fields.length;
							const sec = section('fields', 'fld_'+(secDef.id || secDef.heading), __(secDef.heading || 'Fields'), String(fields.length)).appendTo(pane);
							const dl = $('<dl></dl>').appendTo(sec.find('.sx-section-body'));
							fields.forEach(f => {
								$('<dt></dt>').text(__(f.label)).appendTo(dl);
								$('<dd></dd>').text(fmtValue(f.value)).appendTo(dl);
							});
						});
						if (!fieldCount) $('<div class="sx-empty"></div>').text(__('No field data available.')).appendTo(pane);
						setBadge('fields', fieldCount || null);
					}

				} else if (id === 'evidence') {
					const children = prof.children || {};
					const names = ['evidence','external_identifiers'].filter(fn => children[fn] && children[fn].rows && children[fn].rows.length);
					if (!names.length) {
						$('<div class="sx-empty"></div>').text(__('No evidence attached.')).appendTo(pane);
					} else if (window.SirajProfileFields) {
						window.SirajProfileFields.mountTables({
							container: pane,
							profile: prof,
							sectionFactory: section,
							tables: names,
						});
					} else {
						names.forEach(fn => {
							const tbl = children[fn];
							const sec = section('evidence', fn, __(tbl.label), String(tbl.total || tbl.rows.length)).appendTo(pane);
							const body = sec.find('.sx-section-body');
							const keys = tbl.rows.reduce((acc,row) => Object.keys(row).filter(k => !acc.includes(k)).concat(acc), []);
							const t = $('<table class="table table-condensed"></table>').appendTo($('<div class="sx-table-wrap"></div>').appendTo(body));
							const trh = $('<tr></tr>').appendTo($('<thead></thead>').appendTo(t));
							keys.forEach(k => $('<th></th>').text(__(tbl.rows[0][k] ? tbl.rows[0][k].label : k)).appendTo(trh));
							const tbody = $('<tbody></tbody>').appendTo(t);
							tbl.rows.forEach(row => {
								const tr = $('<tr></tr>').appendTo(tbody);
								keys.forEach(k => $('<td></td>').text(fmtValue(row[k] && row[k].value)).appendTo(tr));
							});
						});
					}

				} else if (id === 'endpoints') {
					const ep = prof.endpoints || {};
					['subject','object'].forEach(role => {
						const p = ep[role];
						const sec = section('endpoints', role, role === 'subject' ? __('Subject') : __('Object')).appendTo(pane);
						const body = sec.find('.sx-section-body');
						if (!p || !p.name) {
							$('<div class="sx-empty"></div>').text(__('Endpoint unavailable.')).appendTo(body);
							return;
						}
						const card = $('<div class="sx-endpoint-card"></div>').appendTo(body);
						card.append(itemGlyph(p.doctype || 'Source', 24));
						const txt = $('<div class="sx-endpoint-text"></div>').appendTo(card);
						$('<div class="sx-endpoint-title"></div>').text(p.title || p.name).appendTo(txt);
						$('<div class="sx-endpoint-sub"></div>').text(__(p.doctype) + ' · ' + p.name).appendTo(txt);
						const idStr = JSON.stringify([p.doctype, p.name]);
						const btnRow = $('<div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap"></div>').appendTo(body);
						if (all.get(idStr)) {
							$('<button type="button" class="btn btn-xs btn-default"></button>')
								.text(__('Focus in network'))
								.on('click', () => showNode(idStr))
								.appendTo(btnRow);
						}
						if (p.readable) {
							$('<button type="button" class="btn btn-xs btn-default"></button>')
								.text(__('Open record'))
								.on('click', () => frappe.set_route('Form', p.doctype, p.name))
								.appendTo(btnRow);
						}
					});
				}
			};

			switchTab(state.tab);
		};
		const drawMatrix = (nodes, edges) => {
			matrixHost.empty();
			const NS = 'http://www.w3.org/2000/svg', step = 24, offset = 160;
			const side = Math.max(450, offset + nodes.length * step + 20);
			const svg = document.createElementNS(NS, 'svg');
			svg.setAttribute('width', side); svg.setAttribute('height', side);
			svg.setAttribute('role', 'group'); svg.setAttribute('aria-label', __('Relationship matrix'));
			matrixHost.append(svg);
			const positions = new Map(nodes.map((node, i) => [this.id(node), i]));
			const text = (x, y, label, transform, node) => {
				const el = document.createElementNS(NS, 'text'); el.setAttribute('x', x); el.setAttribute('y', y);
				if (transform) el.setAttribute('transform', transform);
				el.textContent = label.length > 22 ? label.slice(0, 21) + '…' : label;
				el.setAttribute('tabindex', '0'); el.setAttribute('role', 'button'); el.setAttribute('aria-label', label);
				el.setAttribute('class', 'sx-matrix-label');
				el.addEventListener('click', () => showNode(this.id(node)));
				el.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); showNode(this.id(node)); } });
				svg.appendChild(el);
			};
			nodes.forEach((n, i) => {
				const y = offset + i * step + 16, x = offset + i * step + 16;
				text(4, y, n.label, null, n); text(x, offset - 8, n.label, `rotate(-90 ${x} ${offset - 8})`, n);
			});
			const pairCounts = new Map();
			edges.forEach(edge => {
				const i = positions.get(JSON.stringify(edge.source)), j = positions.get(JSON.stringify(edge.target));
				if (i === undefined || j === undefined) return;
				const pair = i + ':' + j, overlap = pairCounts.get(pair) || 0; pairCounts.set(pair, overlap + 1);
				const rect = document.createElementNS(NS, 'rect');
				rect.setAttribute('x', offset + j * step + 2 + (overlap % 3) * 4);
				rect.setAttribute('y', offset + i * step + 2 + (overlap % 3) * 4);
				rect.setAttribute('width', 18 - (overlap % 3) * 4); rect.setAttribute('height', 18 - (overlap % 3) * 4);
				rect.setAttribute('fill', this.colors[nodes[i].doctype]); rect.setAttribute('class', 'sx-matrix-cell');
				rect.setAttribute('tabindex', '0'); rect.setAttribute('role', 'button');
				rect.setAttribute('aria-label', nodes[i].label + ' → ' + nodes[j].label + ': ' + (edge.type || __('Relationship')));
				const title = document.createElementNS(NS, 'title'); title.textContent = rect.getAttribute('aria-label'); rect.appendChild(title);
				rect.addEventListener('click', () => showEdge(edge));
				rect.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); showEdge(edge); } });
				svg.appendChild(rect);
			});
		};
		const update = () => {
			const term = searchTerm.toLocaleLowerCase();
			let nodes = data.nodes.filter(n => (!selectedType || n.doctype === selectedType) && (n.label + ' ' + n.name).toLocaleLowerCase().includes(term));
			let ids = new Set(nodes.map(n => this.id(n)));
			const eligibleEdges = data.edges.filter(e => ids.has(JSON.stringify(e.source)) && ids.has(JSON.stringify(e.target)) && (!edgeType || e.type === edgeType) && (!hideEnded || !e.end_date) && (!evidenceOnly || Number(e.evidence_count) > 0));
			const distance = new Map();
			const activeCenters = centerIds.filter(cid => ids.has(cid));
			if (activeCenters.length) {
				const neighbors = new Map();
				eligibleEdges.forEach(e => {
					const a = JSON.stringify(e.source), b = JSON.stringify(e.target);
					if (!neighbors.has(a)) neighbors.set(a, []);
					if (!neighbors.has(b)) neighbors.set(b, []);
					neighbors.get(a).push(b); neighbors.get(b).push(a);
				});
				// Multi-source BFS: each center starts at distance 0; with
				// multiple centers rings become a "union of balls" so the
				// orbit layout places all selected records on the innermost ring.
				const queue = [];
				activeCenters.forEach(cid => { distance.set(cid, 0); queue.push(cid); });
				for (let index = 0; index < queue.length; index++) {
					const id = queue[index], depth = distance.get(id);
					if (depth >= maxDistance) continue;
					(neighbors.get(id) || []).forEach(neighbor => {
						if (!distance.has(neighbor)) { distance.set(neighbor, depth + 1); queue.push(neighbor); }
					});
				}
				nodes = nodes.filter(n => distance.has(this.id(n)));
				ids = new Set(distance.keys());
			}
			// Node-limit control: cap what is rendered (deterministically —
			// ring distance first, then label) and say so in the status note.
			const totalBefore = nodes.length;
			let limitNote = '';
			if (nodeLimit > 0 && nodes.length > nodeLimit) {
				nodes = nodes.slice().sort((a, b) => {
					const da = activeCenters.length ? (distance.get(this.id(a)) ?? Number.MAX_SAFE_INTEGER) : 0;
					const db = activeCenters.length ? (distance.get(this.id(b)) ?? Number.MAX_SAFE_INTEGER) : 0;
					return da - db || String(a.label).localeCompare(String(b.label));
				}).slice(0, nodeLimit);
				ids = new Set(nodes.map(n => this.id(n)));
				limitNote = ' ' + __('Node limit reached: showing {0} of {1} records.', [nodes.length, totalBefore]);
			}
			currentEdges = eligibleEdges.filter(e => ids.has(JSON.stringify(e.source)) && ids.has(JSON.stringify(e.target)));
			currentNodes = nodes;
			edgeSet.clear(); nodeSet.clear(); history = []; currentId = null;
			if (centerButton) centerButton.prop('disabled', true);
			if (resetButton) resetButton.prop('disabled', activeCenters.length === 0);
			const large = nodes.length > 500;
			this.network.setOptions({ physics: { enabled: layout === 'force' && !large } });
			const columns = Math.ceil(Math.sqrt(nodes.length || 1));
			const positions = new Map(), rings = new Map();
			nodes.forEach(n => {
				const id = this.id(n), ring = activeCenters.length ? distance.get(id) : 1;
				if (!rings.has(ring)) rings.set(ring, []);
				rings.get(ring).push(id);
			});
			let previousRadius = 0;
			[...rings.keys()].sort((a, b) => a - b).forEach(ring => {
				const idsInRing = rings.get(ring);
				if (ring === 0) {
					// Lay all selected centers out on a small inner circle so
					// multi-centre views don't collapse to a point.
					const r = Math.max(40, idsInRing.length * 18);
					idsInRing.forEach((id, i) => {
						const angle = idsInRing.length === 1 ? 0 : 2 * Math.PI * i / idsInRing.length;
						positions.set(id, {x: r * Math.cos(angle), y: r * Math.sin(angle)});
					});
					previousRadius = r + 140;
					return;
				}
				const radius = Math.max(previousRadius + 180, idsInRing.length * 22);
				previousRadius = radius;
				idsInRing.forEach((id, i) => {
					const angle = 2 * Math.PI * i / idsInRing.length;
					positions.set(id, {x: radius * Math.cos(angle), y: radius * Math.sin(angle)});
				});
			});
			// Visually distinguish center nodes with a thicker border.
			const centerSet = new Set(activeCenters);
			nodeSet.add(nodes.map((n, i) => {
				const isCenter = centerSet.has(this.id(n));
				return { id: this.id(n), label: n.label, image: nodeImage(n.doctype),
					borderWidth: isCenter ? 6 : 3, color: { border: isCenter ? '#c69a21' : '#fff', background: this.colors[n.doctype] || '#6a7a7e', highlight:{border: isCenter ? '#c69a21' : '#fff', background: this.colors[n.doctype] || '#6a7a7e'} },
					...(layout === 'orbit' ? positions.get(this.id(n)) : large ? { x: (i % columns) * 180, y: Math.floor(i / columns) * 110 } : {}) };
			}));
			graphHost.toggle(layout !== 'matrix'); matrixHost.toggle(layout === 'matrix');
			if (layout === 'matrix') drawMatrix(nodes, currentEdges);
			edgeSet.add(currentEdges.map(e => ({ id: e.name, from: JSON.stringify(e.source), to: JSON.stringify(e.target), label: [e.type, e.authentication_level].filter(Boolean).join(' · '), arrows: /^(directed|one.way)$/i.test(e.direction) ? 'to' : '' })));
			const suffix = activeCenters.length
				? ' ' + __('Centered on {0} record(s).', [activeCenters.length])
				: '';
			this.note.text(__('Showing {0} records and {1} relationships. Only visible records and links are included.', [nodes.length, currentEdges.length]) + suffix + limitNote + ' ' + this.warning(data) + (evidenceOnly && data.edges.some(e => e.evidence_count == null) ? ' ' + __('Evidence counts are unavailable for some relationships.') : '') + ' ' + __('Tip: hold Shift and drag one node onto another to create a relationship.'));
			this.showDetails(__('Relationship map'), [[__('About this view'), __('Select one or more records (via the Centre picker or by clicking a node) to walk out N degrees. Drag nodes to rearrange the network. Click an edge to inspect the relationship.')]]);
		};
		this.network.on('selectNode', event => showNode(event.nodes[0]));
		this.network.on('selectEdge', event => showEdge(edgeLookup.get(event.edges[0])));
		$('<h5></h5>').text(__('Filters')).appendTo(this.rail);
		const filters = this.filterControls(types, (search, type) => { searchTerm = search; selectedType = type; centerIds = []; trail = []; centerSelect.set([]); update(); }, this.rail);
		$('<h5></h5>').text(__('Arrangement')).appendTo(this.rail);
		const layoutSelect = $('<select class="form-control input-sm"></select>').attr('aria-label', __('Relationship layout')).appendTo(this.rail);
		[['force', __('Force')], ['orbit', __('Orbit')], ['matrix', __('Matrix')]].forEach(([id, title]) => $('<option></option>').val(id).text(title).appendTo(layoutSelect));
		layoutSelect.on('change', () => { const selected = currentId; layout = layoutSelect.val(); update(); if (selected && nodeSet.get(selected)) showNode(selected, false); if (layout !== 'matrix') this.network.fit({animation: true}); });
		$('<h5></h5>').text(__('Relationship type')).appendTo(this.rail);
		const edgeSelect = $('<select class="form-control input-sm"></select>').attr('aria-label', __('Relationship type')).appendTo(this.rail);
		$('<option value=""></option>').text(__('All relationship types')).appendTo(edgeSelect);
		[...new Set(data.edges.map(e => e.type).filter(Boolean))].sort().forEach(type => $('<option></option>').val(type).text(type).appendTo(edgeSelect));
		edgeSelect.on('change', () => { edgeType = edgeSelect.val(); update(); });
		const ended = $('<label class="sx-check"></label>').appendTo(this.rail);
		$('<input type="checkbox">').on('change', e => { hideEnded = e.target.checked; update(); }).appendTo(ended);
		ended.append(document.createTextNode(__('Hide ended relationships')));
		const evidenceLabel = $('<label class="sx-check"></label>').appendTo(this.rail);
		const evidenceCheck = $('<input type="checkbox">').appendTo(evidenceLabel);
		evidenceLabel.append(document.createTextNode(__('Only relationships with evidence')));
		evidenceCheck.on('change', async () => {
			if (!evidenceCheck.prop('checked')) { evidenceOnly = false; update(); return; }
			if (!evidenceLoaded) {
				evidenceCheck.prop('disabled', true);
				try {
					const response = await frappe.call({method: 'siraj_research.visualization.relationship_data', args: {include_evidence: 1}});
					if (renderId !== this.renderId) return;
					const counts = new Map(response.message.edges.map(edge => [edge.name, edge.evidence_count]));
					data.edges.forEach(edge => { edge.evidence_count = counts.has(edge.name) ? counts.get(edge.name) : null; });
					evidenceLoaded = true;
				} catch (error) {
					if (renderId === this.renderId) { evidenceCheck.prop('checked', false); this.note.text(__('Unable to load evidence counts.')).addClass('sx-warning'); }
					return;
				} finally { evidenceCheck.prop('disabled', false); }
			}
			evidenceOnly = evidenceCheck.prop('checked'); update();
		});
		const depthSelect = $('<select class="form-control input-sm"></select>').attr('aria-label', __('Relationship depth')).appendTo(this.tools);
		[[1, __('Direct relationships')], [2, __('Two degrees')], [3, __('Three degrees')]].forEach(([value, title]) => $('<option></option>').val(value).text(title).appendTo(depthSelect));
		depthSelect.on('change', () => {
			maxDistance = Number(depthSelect.val()); update();
			if (centerIds.length && layout !== 'matrix') this.network.fit({animation: true});
		});
		// Node-limit control: cap how many records the view renders at once
		// (default 400, matching get_entity_network's limit_nodes convention).
		const limitSelect = $('<select class="form-control input-sm"></select>').attr('aria-label', __('Node limit')).appendTo(this.tools);
		[[100, '100'], [250, '250'], [400, '400'], [1000, '1000'], [0, __('All records')]].forEach(([value, title]) => $('<option></option>').val(value).text(title).appendTo(limitSelect));
		limitSelect.val('400');
		limitSelect.on('change', () => {
			nodeLimit = Number(limitSelect.val()); update();
			if (layout !== 'matrix') this.network.fit({animation: true});
		});
		const centerSelect = this.centerPicker(centerItems, ids => {
			centerIds = ids.slice();
			trail = [];
			update();
			if (layout !== 'matrix') this.network.fit({animation: true});
		}, this.tools);
		centerButton = this.button(__('Center on selected record'), () => {
			if (!currentId) return;
			// Toggle: if already a center, remove; otherwise add.
			const set = new Set(centerIds);
			if (set.has(currentId)) set.delete(currentId); else set.add(currentId);
			centerIds = [...set];
			centerSelect.set(centerIds);
			trail = [];
			update();
			showNode(currentId, false);
			if (layout !== 'matrix') this.network.fit({animation: true});
		}).prop('disabled', true).appendTo(this.tools);
		resetButton = this.button(__('Show all records'), () => { centerIds = []; trail = []; centerSelect.set([]); update(); }).prop('disabled', true).appendTo(this.tools);
		this.button(__('Back'), () => {
			while (history.length) { const id = history.pop(); if (nodeSet.get(id)) { showNode(id, false); return; } }
		}).appendTo(this.tools);

		// ---------- Advanced relationship authoring ----------
		// "Add relationship" — works with zero, one, or two pre-filled endpoints.
		// With a selected node it pre-fills the subject; with drag-link (see below)
		// it pre-fills both subject and object.
		const addBtn = this.button(__('+ Add relationship'), () => {
			const sel = currentId ? all.get(currentId) : null;
			this.openAddRelationshipDialog(sel, null, {
				onSaved: () => { refreshGraph(); },
			});
		}).addClass('btn-primary btn-sm').appendTo(this.tools);

		// Drag-link mode: hold Shift and drag from one node onto another to
		// immediately open the add-relationship dialog with both endpoints
		// pre-filled. A visual connector line follows the cursor during the drag.
		let dragLink = null; // {from:id}
		let ghostLine = null;
		const $canvas = $(graphHost);
		this.network.on('dragStart', params => {
			if (!params.nodes || !params.nodes.length) return;
			if (!(params.event && params.event.srcEvent && params.event.srcEvent.shiftKey)) return;
			dragLink = { from: params.nodes[0] };
			this.network.setOptions({ interaction: { dragNodes: false } });
		});
		this.network.on('dragging', params => {
			if (!dragLink) return;
			const dom = params.event && params.event.center;
			if (!dom) return;
			if (!ghostLine) {
				ghostLine = $('<div class="sx-link-ghost" aria-hidden="true"></div>').appendTo($canvas);
			}
			const a = this.network.getPositions([dragLink.from])[dragLink.from];
			if (!a) return;
			const ap = this.network.canvasToDOM({x:a.x, y:a.y});
			ghostLine.css({
				left: ap.x, top: ap.y,
				width: Math.hypot(dom.x - ap.x, dom.y - ap.y),
				transform: `rotate(${Math.atan2(dom.y - ap.y, dom.x - ap.x)}rad)`,
			});
		});
		this.network.on('dragEnd', params => {
			if (!dragLink) return;
			this.network.setOptions({ interaction: { dragNodes: true } });
			if (ghostLine) { ghostLine.remove(); ghostLine = null; }
			const targetId = params.nodes && params.nodes.length ? params.nodes[params.nodes.length - 1] : null;
			// If the drop landed on a different node, open the dialog pre-filled.
			if (targetId && targetId !== dragLink.from && all.get(targetId)) {
				this.openAddRelationshipDialog(all.get(dragLink.from), all.get(targetId), {
					onSaved: () => refreshGraph(),
				});
			}
			dragLink = null;
		});

		// Suggested-connections hint: when a single node is selected, scan the
		// node set for same-type/places-in-common/commander-parent partners that
		// aren't yet linked and surface up to 5 as one-click chips in the panel.
		function suggestPartners(nodeId) {
			if (!nodeId) return [];
			const n = all.get(nodeId);
			if (!n) return [];
			const existing = new Set();
			data.edges.forEach(e => {
				const a = JSON.stringify(e.source), b = JSON.stringify(e.target);
				if (a === nodeId) existing.add(b);
				if (b === nodeId) existing.add(a);
			});
			const score = new Map();
			data.nodes.forEach(other => {
				const oid = JSON.stringify([other.doctype, other.name]);
				if (oid === nodeId || existing.has(oid)) return;
				let s = 0;
				// Same place or shared linked_place/birthplace → small boost.
				const nPlace = (n.details && n.details['Place (HQ location)']) || (n.details && n.details.Place) || n.place || n.birthplace;
				const oPlace = (other.details && other.details['Place (HQ location)']) || (other.details && other.details.Place) || other.place || other.birthplace;
				if (nPlace && oPlace && nPlace === oPlace) s += 5;
				// Same echelon or type → boost.
				if (n.doctype === other.doctype) s += 2;
				if (n.doctype === 'Military Unit' && other.doctype === 'Military Unit') {
					if (n.details && other.details && n.details.Echelon === other.details.Echelon) s += 3;
				}
				// Persons sharing a unit / institution → boost.
				if (s > 0) score.set(oid, s);
			});
			return [...score.entries()].sort((a,b) => b[1] - a[1]).slice(0, 5).map(([id]) => all.get(id)).filter(Boolean);
		}

		// refreshGraph: refetch relationship data (so the new edge appears).
		const refreshGraph = async () => {
			try {
				const res = await frappe.call({ method: 'siraj_research.visualization.relationship_data', args: { include_evidence: evidenceLoaded ? 1 : 0 } });
				if (res && res.message) {
					// Preserve any previously-loaded evidence counts.
					const oldCounts = new Map(data.edges.map(e => [e.name, e.evidence_count]));
					data = res.message;
					if (!Array.isArray(data.nodes)) data.nodes = [];
					if (!Array.isArray(data.edges)) data.edges = [];
					if (evidenceLoaded) {
						data.edges.forEach(e => {
							if (oldCounts.has(e.name)) e.evidence_count = oldCounts.get(e.name);
						});
					}
					data.edges.forEach(e => edgeLookup.set(e.name, e));
					data.nodes.forEach(n => all.set(this.id(n), n));
					// Refresh the center picker items with any new nodes.
					centerItems.length = 0;
					data.nodes.filter(n => CENTERABLE_TYPES.indexOf(n.doctype) >= 0)
						.map(n => ({ id: this.id(n), label: n.label, sub: n.name, doctype: n.doctype }))
						.sort((a, b) => a.label.localeCompare(b.label))
						.forEach(it => centerItems.push(it));
				}
			} catch (e) { /* ignore: offline or perm */ }
			update();
			if (currentId && nodeSet.get(currentId)) showNode(currentId, false);
		};
		this.button(__('Export SVG'), () => {
			const ns = 'http://www.w3.org/2000/svg';
			const make = (tag, attrs, text) => {
				const el = document.createElementNS(ns, tag);
				Object.entries(attrs || {}).forEach(([key, value]) => el.setAttribute(key, value));
				if (text != null) el.textContent = text;
				return el;
			};
			let svg;
			if (layout === 'matrix') {
				svg = matrixHost.find('svg')[0].cloneNode(true);
				svg.querySelectorAll('text').forEach(el => { el.setAttribute('font-family', 'sans-serif'); el.setAttribute('font-size', '11'); el.setAttribute('fill', '#233b37'); });
				svg.querySelectorAll('rect').forEach(el => { el.setAttribute('stroke', '#fff'); el.setAttribute('stroke-width', '1'); });
			} else {
				// vis-network is canvas-based. Export a standalone vector rendering
				// of the current nodes/edges at their current network positions.
				const positions = this.network.getPositions(currentNodes.map(n => this.id(n)));
				const placed = currentNodes.filter(n => positions[this.id(n)] && Number.isFinite(positions[this.id(n)].x) && Number.isFinite(positions[this.id(n)].y));
				if (placed.length !== currentNodes.length) {
					this.note.text(__('Unable to export: some node positions are unavailable. Try again after the layout settles.')).addClass('sx-warning');
					return;
				}
				let minX = 0, maxX = 0, minY = 0, maxY = 0;
				if (placed.length) {
					minX = maxX = positions[this.id(placed[0])].x; minY = maxY = positions[this.id(placed[0])].y;
					placed.forEach(n => { const p = positions[this.id(n)]; minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x); minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y); });
				}
				const pairKey = edge => JSON.stringify([JSON.stringify(edge.source), JSON.stringify(edge.target)].sort());
				const pairTotals = new Map();
				currentEdges.forEach(edge => { const key = pairKey(edge); pairTotals.set(key, (pairTotals.get(key) || 0) + 1); });
				let padding = 180;
				pairTotals.forEach(total => { padding = Math.max(padding, 70 + total * 25); });
				placed.forEach(node => { padding = Math.max(padding, String(node.label).length * 8); });
				currentEdges.forEach(edge => { padding = Math.max(padding, String(edge.type || '').length * 7); });
				svg = make('svg', {xmlns: ns, viewBox: `${minX - padding} ${minY - padding} ${Math.max(2 * padding, maxX - minX + 2 * padding)} ${Math.max(2 * padding, maxY - minY + 2 * padding)}`, role: 'img', 'aria-label': __('Relationship map')});
				const defs = make('defs');
				const arrow = make('marker', {id: 'sx-arrow', viewBox: '0 0 10 10', refX: '9', refY: '5', markerWidth: '6', markerHeight: '6', orient: 'auto-start-reverse'});
				arrow.appendChild(make('path', {d: 'M 0 0 L 10 5 L 0 10 z', fill: '#64777d'})); defs.appendChild(arrow); svg.appendChild(defs);
				const multiplicity = new Map();
				currentEdges.forEach(edge => {
					const a = positions[JSON.stringify(edge.source)], b = positions[JSON.stringify(edge.target)];
					if (!a || !b || ![a.x, a.y, b.x, b.y].every(Number.isFinite)) return;
					const pair = pairKey(edge);
					const index = multiplicity.get(pair) || 0; multiplicity.set(pair, index + 1);
					let path, labelX, labelY;
					if (a.x === b.x && a.y === b.y) {
						const r = 35 + index * 12;
						path = `M ${a.x - 10} ${a.y - 10} C ${a.x - r} ${a.y - r * 2}, ${a.x + r} ${a.y - r * 2}, ${a.x + 10} ${a.y - 10}`;
						labelX = a.x; labelY = a.y - r * 1.5;
					} else {
						const dx = b.x - a.x, dy = b.y - a.y, length = Math.hypot(dx, dy), offset = index ? (Math.ceil(index / 2) * 25 * (index % 2 ? 1 : -1)) : 0;
						const x1 = a.x + dx / length * 14, y1 = a.y + dy / length * 14, x2 = b.x - dx / length * 18, y2 = b.y - dy / length * 18;
						const cx = (a.x + b.x) / 2 - dy / length * offset, cy = (a.y + b.y) / 2 + dx / length * offset;
						path = `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`;
						labelX = (x1 + 2 * cx + x2) / 4; labelY = (y1 + 2 * cy + y2) / 4;
					}
					const line = make('path', {d: path, fill: 'none', stroke: '#64777d', 'stroke-width': 2});
					if (/^(directed|one.way)$/i.test(edge.direction)) line.setAttribute('marker-end', 'url(#sx-arrow)');
					line.appendChild(make('title', {}, edge.type || __('Relationship'))); svg.appendChild(line);
					if (edge.type) svg.appendChild(make('text', {x: labelX, y: labelY - 4, 'text-anchor': 'middle', 'font-family': 'sans-serif', 'font-size': 11, fill: '#344c4c'}, edge.type));
				});
				placed.forEach(node => {
					const p = positions[this.id(node)], group = make('g', {});
					group.appendChild(make('circle', {cx: p.x, cy: p.y, r: 13, fill: this.colors[node.doctype] || '#64777d', stroke: '#344c4c', 'stroke-width': 2}));
					group.appendChild(make('text', {x: p.x, y: p.y + 31, 'text-anchor': 'middle', 'font-family': 'sans-serif', 'font-size': 13, fill: '#233b37'}, node.label));
					group.appendChild(make('title', {}, __(node.doctype) + ' · ' + node.name)); svg.appendChild(group);
				});
			}
			svg.setAttribute('xmlns', ns);
			const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], {type: 'image/svg+xml'}));
			const a = document.createElement('a'); a.href = url; a.download = 'siraj-relationships.svg'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
		}).appendTo(this.tools);
		this.button(__('Fit network'), () => this.network.fit({ animation: true })).appendTo(this.tools);
		this.button(__('Stabilize layout'), () => this.network.stabilize()).appendTo(this.tools);
		update();
	}

	async structures(renderId) {
		await frappe.require(['/assets/siraj_research/vendor/d3/d3.min.js', ('/assets/siraj_research/css/siraj_explorer.css')]);
		await frappe.require('/assets/siraj_research/vendor/d3-sankey/d3-sankey.min.js');
		await frappe.require('/assets/siraj_research/js/structure_deck.js');
		if (renderId !== this.renderId) return;
		this.canvas.removeClass('sx-canvas').addClass('sx-structure-host');

		// ---------- Dataset registry (with groups for the multi-select chip bar) -----
		const SOURCES = [
			{ id: 'people',        label: __('People'),          glyph: 'Person',               group: __('Entities') },
			{ id: 'institutions',  label: __('Institutions'),    glyph: 'Institution',          group: __('Entities') },
			{ id: 'places',        label: __('Places'),          glyph: 'Place',                group: __('Entities') },
			{ id: 'mil_units',     label: __('Military Units'),  glyph: 'Military Unit',        group: __('Military') },
			{ id: 'forces',        label: __('Forces (echelon)'),glyph: 'Military Unit',        group: __('Military') },
			{ id: 'units',         label: __('Command hierarchy'), glyph: 'Military Unit',      group: __('Military') },
			{ id: 'units-ops',     label: __('Units × Operations'), glyph: 'Military Unit',    group: __('Military') },
			{ id: 'deployments',   label: __('Deployments'),     glyph: 'Operational Deployment', group: __('Military') },
			{ id: 'missions',      label: __('Missions'),        glyph: 'Mission',              group: __('Military') },
			{ id: 'exercises',     label: __('Training exercises'), glyph: 'Training Exercise', group: __('Military') },
			{ id: 'events',        label: __('Siraj events'), glyph: 'Siraj Event',       group: __('Research') },
			{ id: 'relationships', label: __('Relationships'),   glyph: 'Relationship',         group: __('Research') },
			{ id: 'sources',       label: __('Sources'),         glyph: 'Source',               group: __('Research') },
		];

		// ---------- Filter bar (search + multi-select chips + view switcher) ----------
		const filterBar = $('<div class="sx-struct-filter" role="toolbar" aria-label="Structure filters"></div>').appendTo(this.tools);
		const searchWrap = $('<div class="sx-struct-search"></div>').appendTo(filterBar);
		const searchInput = $('<input type="search" class="form-control input-sm" autocomplete="off">')
			.attr({'aria-label': __('Search structure views'), placeholder: __('Search datasets or filter content…')})
			.appendTo(searchWrap);
		$('<span class="sx-struct-search-icon" aria-hidden="true">⌕</span>').prependTo(searchWrap);

		const activeSource = $('<div class="sx-struct-active" aria-live="polite"></div>').appendTo(filterBar);
		const chipHost = $('<div class="sx-struct-chips"></div>').appendTo(this.tools);
		const groupHeaders = {};

		function renderChips(term = '') {
			chipHost.empty();
			const q = term.trim().toLocaleLowerCase();
			const groups = new Map();
			SOURCES.forEach(src => {
				if (q && src.label.toLocaleLowerCase().indexOf(q) < 0 && src.group.toLocaleLowerCase().indexOf(q) < 0) return;
				if (!groups.has(src.group)) groups.set(src.group, []);
				groups.get(src.group).push(src);
			});
			if (!groups.size) {
				$('<span class="sx-muted"></span>').text(__('No matching views')).appendTo(chipHost);
				return;
			}
			for (const [group, list] of groups) {
				const header = $('<div class="sx-struct-group-head"></div>').text(group).appendTo(chipHost);
				const row = $('<div class="sx-struct-chip-row" role="group"></div>').attr('aria-label', group).appendTo(chipHost);
				list.forEach(src => {
					const chip = $('<button type="button" class="btn btn-sm sx-struct-chip"></button>')
						.attr('aria-pressed', src.id === currentId ? 'true' : 'false')
						.toggleClass('active', src.id === currentId)
						.appendTo(row);
					chip.append($('<span class="sx-struct-chip-glyph"></span>').html((window.sirajIcons && window.sirajIcons.svg(src.glyph, {size:14})) || ''));
					chip.append($('<span class="sx-struct-chip-label"></span>').text(src.label));
					chip.on('click', () => selectSource(src.id));
				});
			}
		}

		// Default starting source.
		let currentId = 'people';
		let request = 0;
		let currentDeck = null;
		const filterTerm = () => searchInput.val() || '';

		const selectSource = async (id) => {
			currentId = id;
			activeSource.empty();
			const src = SOURCES.find(s => s.id === id);
			if (src) {
				activeSource.append($('<span class="sx-struct-active-glyph"></span>').html((window.sirajIcons && window.sirajIcons.svg(src.glyph, {size:14})) || ''));
				activeSource.append($('<strong></strong>').text(src.label));
				activeSource.append($('<span class="sx-struct-active-group"></span>').text(src.group));
			}
			renderChips(filterTerm());
			const seq = ++request;
			this.structureDeck = null;
			this.canvas.find('.sd-bar, .sd-stage, .sd-legend, .sd-crumbs, .sd-footer, .sd-table').remove();
			this.aside.empty();
			this.note.removeClass('sx-warning').text(__('Loading…'));
			try {
				const result = await frappe.call({ method: 'siraj_research.visualization.structure_data', args: { source: id } });
				if (renderId !== this.renderId || seq !== request) return;
				const data = result.message;
				this.note.text(__('Counting {0} visible records.', [data.count])
					+ ' ' + __('Source:') + ' ' + (src ? src.label : id)
					+ (data.unavailable_types && data.unavailable_types.length ? ' ' + __('Some record types are not readable: {0}', [data.unavailable_types.map(type => __(type)).join(', ')]) : ''));
				currentDeck = new window.SirajStructureDeck(this, this.canvas, this.aside, data);
				// Apply in-deck search if user typed into the filter bar.
				const t = filterTerm();
				if (t && currentDeck) {
					// Defer so the find input (if any) can be referenced.
					setTimeout(() => currentDeck.find(t), 0);
				}
			} catch (error) {
				if (renderId !== this.renderId || seq !== request) return;
				this.aside.empty();
				this.note.text(__('Unable to load this structure. Check permissions.')).addClass('sx-warning');
				console.error(error);
			}
		};

		searchInput.on('input', () => {
			const term = filterTerm();
			renderChips(term);
			// Live filter within the deck too (if already loaded).
			if (currentDeck && term.length >= 2) currentDeck.find(term);
		});

		// Keyboard: focus filter bar with "/"
		this.canvas.off('keydown.structfilter').on('keydown.structfilter', e => {
			if (e.key === '/' && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) {
				e.preventDefault(); searchInput.trigger('focus').select();
			}
		});

		renderChips();
		await selectSource(currentId);
	}
}
