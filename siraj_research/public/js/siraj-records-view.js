/* siraj-records-view.js — order, group and draw the Explorer's Mapped-records
 * list.
 *
 * The list is an index of the pins on the map, so every row has to answer two
 * questions quickly: *which record is this* and *how much can I trust the
 * pin*. The label answers the first; the record name, plus a chip that
 * appears **only** when the coordinate is not exact, answers the second.
 *
 * Ordering and DOM building live here rather than in the page script so they
 * can be tested without a map, a server or a browser: `order()` is pure,
 * `group()` is pure, and `render()` takes a host element and returns
 * `{shown, total, hasMore}`.
 *
 * No jQuery, no innerHTML for user data: labels and names go in through
 * textContent, so a record called `<script>` is just a record called
 * `<script>`.
 */
(function (root, factory) {
	if (typeof module === 'object' && module.exports) module.exports = factory();
	else root.SirajRecordsView = factory();
})(typeof self !== 'undefined' ? self : this, function () {
	'use strict';

	/* Precision vocabulary used by the geography schema. "exact" and its
	 * aliases produce no chip at all: a chip on every row would say nothing. */
	const EXACT = ['exact', 'rooftop', 'precise', 'building'];

	/* One branch per label rather than a lookup table: the literals then sit
	 * inside tr(...) where the translation audit can see them, and they are
	 * translated at render time, not at load time. */
	function precisionLabel(raw, translate) {
		switch (raw) {
			case 'approximate': return tr(translate, 'Approximate');
			case 'city': return tr(translate, 'City-level');
			case 'region': return tr(translate, 'Region-level');
			case 'country': return tr(translate, 'Country-level');
			case 'centroid': return tr(translate, 'Centroid');
			case 'unknown': return tr(translate, 'Precision unknown');
			default: return raw;
		}
	}

	const str = v => (v == null ? '' : String(v));
	const asNumber = v => {
		const n = Number(v);
		return Number.isFinite(n) ? n : null;
	};
	const tr = (translate, text, args) => {
		if (typeof translate !== 'function') return text;
		return args === undefined ? translate(text) : translate(text, args);
	};
	const nameKey = p => str(p && p.name);

	/** Stable, locale-aware comparison on record name (PARCEL-2 before PARCEL-10). */
	function byName(a, b) {
		return nameKey(a).localeCompare(nameKey(b), undefined, {
			numeric: true,
			sensitivity: 'base',
		});
	}

	/**
	 * Squared angular distance from `center`, corrected in longitude by the
	 * cosine of the centre latitude. Monotonic with true distance over a
	 * region, which is all a "nearest first" sort needs — no projection, no
	 * ellipsoid, and no surprises near the poles.
	 */
	function distance2(p, center) {
		if (!center) return 0;
		const lat = asNumber(p && p.latitude);
		const lng = asNumber(p && p.longitude);
		if (lat == null || lng == null) return Infinity;
		const dy = lat - Number(center.lat || 0);
		const dx = (lng - Number(center.lng || 0)) * Math.cos((Number(center.lat) || 0) * Math.PI / 180);
		return (dy * dy) + (dx * dx);
	}

	/**
	 * Order points for display.
	 *
	 * mode 'type'     — legend order, then name (the default: it keeps the
	 *                   grouping headers contiguous);
	 * mode 'name'     — name only;
	 * mode 'distance' — nearest to `center` first, name as tie-break.
	 *
	 * Unknown types sort after known ones instead of throwing away their
	 * ordering, and the input array is never mutated.
	 */
	function order(points, opts) {
		const arr = (points || []).slice();
		const options = opts || {};
		const types = options.types || [];
		const mode = options.mode || 'type';
		if (mode === 'distance') {
			arr.sort((a, b) => (distance2(a, options.center) - distance2(b, options.center)) || byName(a, b));
			return arr;
		}
		if (mode === 'name') {
			arr.sort(byName);
			return arr;
		}
		const rank = t => {
			const i = types.indexOf(t);
			return i < 0 ? types.length : i;
		};
		arr.sort((a, b) => (rank(a && a.doctype) - rank(b && b.doctype)) || byName(a, b));
		return arr;
	}

	/**
	 * Consecutive runs of one DocType, preserving the order they arrive in.
	 * Returns [{doctype, points}]; an empty list for an empty input.
	 */
	function group(points) {
		const out = [];
		let current = null;
		(points || []).forEach(p => {
			const dt = str(p && p.doctype);
			if (!current || current.doctype !== dt) {
				current = { doctype: dt, points: [] };
				out.push(current);
			}
			current.points.push(p);
		});
		return out;
	}

	/**
	 * The chips for one row. Empty for a record with an exact coordinate and a
	 * directly entered location — the common, trustworthy case.
	 */
	function flags(p, translate) {
		const out = [];
		const raw = str(p && p.geo_precision).toLowerCase();
		if (raw && EXACT.indexOf(raw) < 0) {
			const unc = asNumber(p && p.geo_uncertainty_m);
			const hasUnc = unc != null && unc > 0;
			out.push({
				kind: 'precision',
				label: precisionLabel(raw, translate) + (hasUnc ? ' ±' + Math.round(unc) + ' m' : ''),
				title: hasUnc
					? tr(translate, 'Coordinates are approximate (±{0} m)', [Math.round(unc)])
					: tr(translate, 'Coordinates are approximate'),
			});
		}
		if (str(p && p.location_source).indexOf('inferred') === 0) {
			out.push({
				kind: 'provenance',
				label: tr(translate, 'Inferred'),
				title: tr(translate, 'Location inferred from a related record, not entered directly'),
			});
		}
		return out;
	}

	/** Label for the visible line; the name is the fallback, never a blank row. */
	function labelOf(p) {
		return str(p && (p.label || p.name));
	}

	function el(tag, className) {
		const node = document.createElement(tag);
		if (className) node.className = className;
		return node;
	}

	function buildRow(p, options) {
		const translate = options.translate;
		const row = el('button', 'sx-record-item');
		row.type = 'button';
		row.setAttribute('data-sx-name', nameKey(p));
		row.setAttribute('title', tr(translate, p && p.doctype) + ' · ' + labelOf(p) + ' · ' + nameKey(p));

		const glyph = typeof options.glyph === 'function' ? options.glyph(p && p.doctype) : null;
		if (glyph) row.appendChild(glyph);

		const body = el('span', 'sx-item-body');
		const label = el('span', 'sx-item-label');
		label.textContent = labelOf(p);
		body.appendChild(label);

		const meta = el('span', 'sx-item-meta');
		const name = el('code', 'sx-item-name');
		name.textContent = nameKey(p);
		name.title = nameKey(p);
		meta.appendChild(name);
		flags(p, translate).forEach(f => {
			const chip = el('span', 'sx-item-flag is-' + f.kind);
			chip.textContent = f.label;
			chip.title = f.title;
			meta.appendChild(chip);
		});
		body.appendChild(meta);
		row.appendChild(body);

		if (typeof options.onSelect === 'function') {
			row.addEventListener('click', () => options.onSelect(p));
		}
		return row;
	}

	function buildEmpty(options) {
		const wrap = el('div', 'sx-rec-empty');
		const text = el('div');
		text.textContent = options.total
			? tr(options.translate, 'No records match the filters.')
			: tr(options.translate, 'No located records in this dataset.');
		wrap.appendChild(text);
		if (!options.total && options.hasUnfilteredData && typeof options.onClearFilters === 'function') {
			const clear = el('button', 'btn btn-xs btn-default');
			clear.type = 'button';
			clear.textContent = tr(options.translate, 'Clear filters');
			clear.addEventListener('click', options.onClearFilters);
			wrap.appendChild(clear);
		}
		return wrap;
	}

	/**
	 * Draw the list into `host` (emptied first).
	 *
	 * options: {points, total, limit, mode, types, center, translate, glyph,
	 *           onSelect, onClearFilters, hasUnfilteredData, selected}
	 * returns: {shown, total, hasMore}
	 */
	function render(host, options) {
		const opts = options || {};
		if (!host) return { shown: 0, total: 0, hasMore: false };
		const translate = opts.translate;
		const total = typeof opts.total === 'number' ? opts.total : (opts.points || []).length;
		const limit = typeof opts.limit === 'number' ? opts.limit : (opts.points || []).length;
		const ordered = order(opts.points || [], opts);
		const shown = ordered.slice(0, Math.max(0, limit));

		while (host.firstChild) host.removeChild(host.firstChild);

		if (!shown.length) {
			host.appendChild(buildEmpty({ translate, total, hasUnfilteredData: !!opts.hasUnfilteredData, onClearFilters: opts.onClearFilters }));
			return { shown: 0, total, hasMore: false };
		}

		if ((opts.mode || 'type') === 'type') {
			group(shown).forEach(g => {
				const count = (opts.points || []).filter(q => q && str(q.doctype) === g.doctype).length;
				const block = el('div', 'sx-rec-group');
				block.setAttribute('role', 'group');
				block.setAttribute('aria-label', tr(translate, g.doctype) + ' · ' + count);
				const head = el('div', 'sx-rec-group-head');
				const swatch = el('span', 'sx-rec-swatch');
				swatch.style.background = (opts.colors && opts.colors[g.doctype]) || '#6a7a7e';
				head.appendChild(swatch);
				const label = el('span', 'sx-rec-group-label');
				label.textContent = tr(translate, g.doctype);
				head.appendChild(label);
				const badge = el('span', 'sx-rec-group-count');
				badge.textContent = String(count);
				head.appendChild(badge);
				block.appendChild(head);
				g.points.forEach(p => {
					const row = buildRow(p, opts);
					if (opts.selected && nameKey(opts.selected) === nameKey(p)) {
						row.classList.add('is-selected');
						row.setAttribute('aria-current', 'true');
					}
					block.appendChild(row);
				});
				host.appendChild(block);
			});
		} else {
			shown.forEach(p => {
				const row = buildRow(p, opts);
				if (opts.selected && nameKey(opts.selected) === nameKey(p)) {
					row.classList.add('is-selected');
					row.setAttribute('aria-current', 'true');
				}
				host.appendChild(row);
			});
		}

		return { shown: shown.length, total, hasMore: total > shown.length };
	}

	return {
		order,
		group,
		flags,
		labelOf,
		precisionLabel,
		render,
		EXACT,
		_internals: { byName, distance2 },
	};
});
