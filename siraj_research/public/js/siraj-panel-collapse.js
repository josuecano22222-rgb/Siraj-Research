/* siraj-panel-collapse.js — collapsible sections for the Explorer app panel.
 *
 * The panel holds three sections and, inside them, a dozen blocks (search
 * rows, presets, type chips, record list, export). On a laptop the panel
 * overflows, so every block has to be able to fold away without losing what it
 * contains or what the user chose.
 *
 * Design rules, all of them testable from Node:
 *
 *  - Progressive: install() never rebuilds a section, it *wraps* the children
 *    that are already there into .sx-collapse-body. Handlers bound by the
 *    caller keep working, because the elements themselves never move out of
 *    the document and keep their listeners.
 *  - State is per block id and persisted in localStorage under
 *    "siraj.panel.<scope>.<id>". Re-opening the page restores exactly what the
 *    user left folded. Storage failures (private mode, quota) degrade to
 *    in-memory state instead of throwing.
 *  - Accessible: the header is a real <button> with aria-expanded and
 *    aria-controls; the body is a labelled region; ArrowLeft/ArrowRight fold
 *    and unfold from the header, because that is what a tree/listbox user
 *    expects and it costs four lines.
 *  - Idempotent: installing twice on the same node returns the same records
 *    instead of nesting headers inside headers. A re-render that keeps the
 *    section element keeps its state.
 *
 * The header stays visible when a block is folded and can carry a one-line
 * summary (setSummary), so a folded "Mapped records" still says how many
 * records it hides — folding must cost the user information, not context.
 */
((root, factory) => {
	// The factory takes root as a parameter: without it the inner code cannot
	// see the global at all and every storage access throws silently.
	if (typeof module === 'object' && module.exports) module.exports = factory(root);
	else root.SirajPanelCollapse = factory(root);
})(typeof globalThis !== 'undefined' ? globalThis : this, (root) => {
	'use strict';

	const STORAGE_PREFIX = 'siraj.panel.';
	const CARET = '<svg class="sx-collapse-caret" viewBox="0 0 12 12" width="9" height="9"'
		+ ' aria-hidden="true" focusable="false"><path d="M4 1.5 8.5 6 4 10.5" fill="none"'
		+ ' stroke="currentColor" stroke-width="1.8" stroke-linecap="round"'
		+ ' stroke-linejoin="round"/></svg>';

	// In-memory fallback: the source of truth when localStorage is unavailable,
	// and the write-through cache when it is.
	const memory = new Map();

	function storage() {
		try {
			const s = root.localStorage;
			if (!s) return null;
			// Touch it: Safari private mode throws on the first write, not on get.
			const probe = STORAGE_PREFIX + '__probe__';
			s.setItem(probe, '1');
			s.removeItem(probe);
			return s;
		} catch (_) {
			return null;
		}
	}

	function readState(key, fallback) {
		if (memory.has(key)) return memory.get(key);
		const s = storage();
		if (!s) return fallback;
		try {
			const raw = s.getItem(key);
			if (raw === '1' || raw === '0') {
				const value = raw === '1';
				memory.set(key, value);
				return value;
			}
		} catch (_) { /* fall through to the default */ }
		return fallback;
	}

	function writeState(key, value) {
		memory.set(key, value);
		const s = storage();
		if (!s) return;
		try { s.setItem(key, value ? '1' : '0'); } catch (_) { /* quota */ }
	}

	function slug(text) {
		return String(text || '')
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, '-')
			.replace(/^-+|-+$/g, '')
			.slice(0, 48) || 'block';
	}

	function node(el) {
		if (!el) return null;
		return el.nodeType === 1 ? el : (el[0] || null);   // accept jQuery objects
	}

	function uid(scope, id) {
		return 'sx-collapse-' + slug(scope) + '-' + slug(id) + '-' + (uid.seq = (uid.seq || 0) + 1);
	}

	function labelOf(el) {
		const explicit = el.getAttribute && el.getAttribute('data-sx-collapse-label');
		if (explicit) return explicit;
		const heading = el.querySelector(':scope > h5, :scope > .sx-collapse-title');
		return heading ? heading.textContent.trim() : 'Section';
	}

	function makeRecord(container, options) {
		const opts = options || {};
		const scope = opts.scope || 'panel';
		const id = opts.id || slug(labelOf(container));
		const key = STORAGE_PREFIX + scope + '.' + id;
		const label = opts.label || labelOf(container);
		const open = readState(key, opts.open !== false);

		const head = document.createElement('button');
		head.type = 'button';
		head.className = 'sx-collapse-head';
		head.setAttribute('aria-expanded', open ? 'true' : 'false');
		head.innerHTML = CARET;
		const title = document.createElement('span');
		title.className = 'sx-collapse-label';
		title.textContent = label;
		head.appendChild(title);
		const summary = document.createElement('span');
		summary.className = 'sx-collapse-summary';
		head.appendChild(summary);

		const body = document.createElement('div');
		body.className = 'sx-collapse-body';
		body.id = uid(scope, id);
		body.setAttribute('role', 'region');
		body.hidden = !open;
		head.setAttribute('aria-controls', body.id);
		body.setAttribute('aria-labelledby', body.id + '-head');
		head.id = body.id + '-head';

		const record = {
			id,
			key,
			container,
			head,
			body,
			get expanded() { return head.getAttribute('aria-expanded') === 'true'; },
			setSummary(text) {
				summary.textContent = text || '';
				summary.hidden = !text;
				return record;
			},
			set(value) {
				const next = !!value;
				head.setAttribute('aria-expanded', next ? 'true' : 'false');
				body.hidden = !next;
				if (!record.silent) writeState(key, next);
				container.classList.toggle('is-collapsed', !next);
				container.dispatchEvent(new CustomEvent('siraj:collapse', {
					bubbles: true, detail: { id, expanded: next },
				}));
				return next;
			},
			toggle() { return record.set(!record.expanded); },
		};
		summary.hidden = true;

		head.addEventListener('click', (event) => {
			event.preventDefault();
			record.toggle();
		});
		head.addEventListener('keydown', (event) => {
			if (event.key === 'ArrowRight' && !record.expanded) { event.preventDefault(); record.set(true); }
			else if (event.key === 'ArrowLeft' && record.expanded) { event.preventDefault(); record.set(false); }
		});

		container.classList.add('sx-collapse');
		container.dataset.sxCollapseId = id;
		container.insertBefore(head, container.firstChild);
		container.appendChild(body);
		record.silent = true;
		record.set(open);         // paint the restored state without re-saving it
		record.silent = false;
		container.__sxCollapseRecord = record;
		return record;
	}

	/**
	 * Wrap every direct `.sx-app-section` (or `options.selector`) child of
	 * `rootEl` into a foldable section. Returns { sections, byId }.
	 */
	function install(rootEl, options) {
		const host = node(rootEl);
		const opts = options || {};
		const selector = opts.selector || ':scope > .sx-app-section';
		if (!host) return { sections: [], byId: {} };
		if (host.dataset && host.dataset.sxCollapseInstalled === '1') {
			return host.__sxCollapseApi || { sections: [], byId: {} };
		}

		const sections = [];
		const byId = {};
		const candidates = Array.from(host.querySelectorAll(selector));
		candidates.forEach((section) => {
			const heading = section.querySelector(':scope > h5');
			const label = heading ? heading.textContent.trim() : 'Section';
			if (heading) heading.remove();          // the button replaces it
			const id = section.getAttribute('data-sx-collapse-id') || slug(label);
			const record = makeRecord(section, {
				scope: opts.scope,
				id,
				label,
				open: opts.open !== false,
			});
			// Move the section's own children into the body.
			Array.from(section.children).forEach((child) => {
				if (child === record.head || child === record.body) return;
				record.body.appendChild(child);
			});
			sections.push(record);
			byId[id] = record;
		});

		const api = {
			sections,
			byId,
			host,
			collapseAll() { sections.forEach((s) => s.set(false)); return api; },
			expandAll() { sections.forEach((s) => s.set(true)); return api; },
			state() {
				return {
					total: sections.length,
					expanded: sections.filter((s) => s.expanded).length,
				};
			},
		};
		host.dataset.sxCollapseInstalled = '1';
		host.__sxCollapseApi = api;
		return api;
	}

	/**
	 * Fold a group of existing elements into one block.
	 *
	 * `selector` matches descendants of `host`; `elements` takes nodes directly
	 * (useful when the caller holds references, e.g. a jQuery button). The
	 * block is inserted where the first matched element was, so the panel keeps
	 * its layout order. With `autoHideEmpty` the whole block disappears while
	 * every child is hidden — a folded "Active filters" with nothing in it is
	 * noise, not structure.
	 */
	function group(hostEl, options) {
		const host = node(hostEl);
		const opts = options || {};
		if (!host) return null;
		const targets = opts.elements
			? opts.elements.map(node).filter(Boolean)
			: Array.from(host.querySelectorAll(opts.selector || ''));
		if (!targets.length) return null;
		if (targets[0].closest('.sx-collapse-group')) return null;   // already grouped

		const container = document.createElement('div');
		container.className = 'sx-collapse sx-collapse-group';
		if (opts.className) container.classList.add(opts.className);
		targets[0].parentNode.insertBefore(container, targets[0]);

		const record = makeRecord(container, {
			scope: opts.scope,
			id: opts.id || slug(opts.label || 'group'),
			label: opts.label || 'More',
			open: opts.open !== false,
		});
		targets.forEach((el) => record.body.appendChild(el));

		if (opts.autoHideEmpty) {
			const sync = () => {
				const anyVisible = Array.from(record.body.children)
					.some((child) => !child.hidden);
				container.hidden = !anyVisible;
			};
			sync();
			if (typeof MutationObserver !== 'undefined') {
				record.observer = new MutationObserver(sync);
				record.observer.observe(record.body, {
					attributes: true, attributeFilter: ['hidden'], childList: true, subtree: false,
				});
			}
			record.sync = sync;
		}
		return record;
	}

	function setAll(rootEl, expanded) {
		const host = node(rootEl);
		if (!host) return 0;
		const records = Array.from(host.querySelectorAll('.sx-collapse'))
			.map((el) => el.__sxCollapseRecord)
			.filter(Boolean);
		records.forEach((r) => r.set(expanded));
		return records.length;
	}

	return {
		install: (hostEl, options) => install(hostEl, options),
		group: (hostEl, options) => group(hostEl, options),
		collapseAll: (hostEl) => setAll(hostEl, false),
		expandAll: (hostEl) => setAll(hostEl, true),
		_STORAGE_PREFIX: STORAGE_PREFIX,
		_internals: { slug, labelOf, makeRecord, readState, writeState },
	};
});
