/* tests/test_panel_collapse.js — every block in the Explorer panel must fold.
 *
 * The panel (Advanced search · Mapped records · Data) overflows a laptop
 * viewport, so each section and each block inside it is a disclosure. These
 * tests pin the contract the UI depends on:
 *
 *   - install() wraps existing children into a body instead of rebuilding them,
 *     so handlers bound by the caller survive (the record list, the chips, the
 *     export button all keep their listeners);
 *   - a fold is remembered per scope+id across page loads;
 *   - folding never destroys content, and the header keeps a summary visible;
 *   - collapseAll/expandAll reach nested groups, not just top-level sections;
 *   - an empty auto-hide group disappears rather than showing an empty fold.
 *
 * Run: NODE_PATH=/tmp/jsdt/node_modules node tests/test_panel_collapse.js
 */
const assert = require('assert');
const { JSDOM } = require('jsdom');

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
	url: 'https://siraj.test/app/siraj-explorer',
});
global.window = dom.window;
global.document = dom.window.document;
global.localStorage = dom.window.localStorage;
global.CustomEvent = dom.window.CustomEvent;
global.MutationObserver = dom.window.MutationObserver;
global.navigator = dom.window.navigator;

const modPath = require('path').join(
	__dirname, '..', 'siraj_research', 'public', 'js', 'siraj-panel-collapse.js',
);
function load() {
	delete require.cache[require.resolve(modPath)];
	return require(modPath);
}

function section(id, title, children) {
	const s = document.createElement('div');
	s.className = 'sx-app-section';
	if (id) s.setAttribute('data-sx-collapse-id', id);
	const h5 = document.createElement('h5');
	h5.textContent = title;
	s.appendChild(h5);
	(children || []).forEach((c) => s.appendChild(c));
	return s;
}

function block(cls, text) {
	const d = document.createElement('div');
	d.className = cls;
	d.textContent = text || cls;
	return d;
}

let passed = 0;
function check(name, fn) {
	try {
		fn();
		passed += 1;
		console.log('PASS', name);
	} catch (e) {
		console.log('FAIL', name, e.message);
		process.exitCode = 1;
	}
}

// ---- 1. install wraps, does not rebuild ------------------------------------
check('install wraps children and swaps the heading for a button', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	panel.className = 'sx-app-panel';
	const search = section(null, 'Advanced search', [block('sms-row'), block('sms-preset-row')]);
	const records = section(null, 'Mapped records', [block('siraj-chip-row'), block('siraj-chip-row', 'x')]);
	panel.appendChild(search);
	panel.appendChild(records);
	document.body.appendChild(panel);

	const firstChild = panel.querySelector('.sms-row');
	const api = Collapse.install(panel, { scope: 'test.1' });

	assert.strictEqual(api.sections.length, 2, 'both sections became foldable');
	assert.deepStrictEqual(Object.keys(api.byId).sort(), ['advanced-search', 'mapped-records']);
	// ids derive from the heading when the caller did not set one
	const head = search.querySelector(':scope > .sx-collapse-head');
	assert(head, 'header button inserted');
	assert.strictEqual(head.tagName, 'BUTTON', 'header is a real button (keyboard free)');
	assert.strictEqual(head.getAttribute('aria-expanded'), 'true');
	const body = search.querySelector(':scope > .sx-collapse-body');
	assert.strictEqual(head.getAttribute('aria-controls'), body.id);
	assert.strictEqual(body.getAttribute('role'), 'region');
	assert.strictEqual(search.querySelector('h5'), null, 'heading replaced by the button');
	assert.strictEqual(body.querySelector('.sms-row'), firstChild, 'the same node was moved, not cloned');
	assert.strictEqual(body.children.length, 2);
	assert(!body.hidden, 'sections start open by default');
});

// ---- 2. toggling, aria, persistence ---------------------------------------
check('folding hides the body, flips aria and is remembered', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	panel.appendChild(section('search', 'Advanced search', [block('sms-row')]));
	document.body.appendChild(panel);
	const api = Collapse.install(panel, { scope: 'test.2' });
	const rec = api.byId.search;

	rec.head.click();
	assert.strictEqual(rec.head.getAttribute('aria-expanded'), 'false');
	assert.strictEqual(rec.body.hidden, true, 'body folded');
	assert.strictEqual(localStorage.getItem('siraj.panel.test.2.search'), '0');
	assert(rec.container.classList.contains('is-collapsed'));

	// A fresh page with the same scope+id restores the fold.
	const panel2 = document.createElement('div');
	panel2.appendChild(section('search', 'Advanced search', [block('sms-row')]));
	document.body.appendChild(panel2);
	const api2 = Collapse.install(panel2, { scope: 'test.2' });
	assert.strictEqual(api2.byId.search.body.hidden, true, 'fold restored across installs');
	assert.strictEqual(api2.byId.search.head.getAttribute('aria-expanded'), 'false');

	api2.byId.search.head.click();
	assert.strictEqual(localStorage.getItem('siraj.panel.test.2.search'), '1', 'opening is persisted too');
});

// ---- 3. keyboard -----------------------------------------------------------
check('ArrowLeft folds, ArrowRight unfolds, other keys ignored', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	panel.appendChild(section('search', 'Advanced search', [block('sms-row')]));
	document.body.appendChild(panel);
	const rec = Collapse.install(panel, { scope: 'test.3' }).byId.search;
	const press = (key) => rec.head.dispatchEvent(
		new dom.window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
	);

	press('ArrowLeft');
	assert.strictEqual(rec.body.hidden, true);
	press('ArrowRight');
	assert.strictEqual(rec.body.hidden, false);
	press('Enter');                       // Enter belongs to the button's click
	assert.strictEqual(rec.body.hidden, false, 'keydown handler does not hijack Enter');
});

// ---- 4. collapseAll / expandAll reach nested groups ------------------------
check('collapseAll and expandAll reach groups inside sections', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	const search = section('search', 'Advanced search', [block('sms-row'), block('sms-filter-row')]);
	panel.appendChild(search);
	document.body.appendChild(panel);
	const api = Collapse.install(panel, { scope: 'test.4' });
	const group = Collapse.group(search, {
		scope: 'test.4', id: 'search.levels', label: 'Region levels', selector: '.sms-filter-row',
	});
	assert(group, 'group created');
	assert.strictEqual(group.body.querySelector('.sms-filter-row').textContent, 'sms-filter-row');

	Collapse.collapseAll(panel);
	assert.strictEqual(api.byId.search.expanded, false);
	assert.strictEqual(group.expanded, false, 'nested group folded too');
	Collapse.expandAll(panel);
	assert.strictEqual(api.byId.search.expanded, true);
	assert.strictEqual(group.expanded, true, 'nested group expanded too');
});

// ---- 5. grouping by element references keeps order and content -------------
check('group() takes node references and keeps layout order', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	const recSection = section('records', 'Mapped records', []);
	const chips = block('siraj-chip-row');
	const actions = block('sx-actions');
	const list = block('sx-list');
	recSection.appendChild(chips);
	recSection.appendChild(actions);
	recSection.appendChild(list);
	panel.appendChild(recSection);
	document.body.appendChild(panel);
	const api = Collapse.install(panel, { scope: 'test.5' });

	const groupTypes = Collapse.group(recSection, {
		scope: 'test.5', id: 'records.types', label: 'Visible types', elements: [chips, actions],
	});
	const groupList = Collapse.group(recSection, {
		scope: 'test.5', id: 'records.list', label: 'Records', elements: [list],
	});
	assert(groupTypes.body.contains(chips) && groupTypes.body.contains(actions));
	assert(groupList.body.contains(list));
	// types group sits before the list group, mirroring the original order
	assert.strictEqual(
		groupTypes.container.compareDocumentPosition(groupList.container)
			& dom.window.Node.DOCUMENT_POSITION_FOLLOWING,
		dom.window.Node.DOCUMENT_POSITION_FOLLOWING,
	);
});

// ---- 6. empty auto-hide groups vanish -------------------------------------
check('an auto-hide group disappears while its contents are hidden', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	const search = section('search', 'Advanced search', []);
	const bar = block('sms-filter-bar');
	bar.hidden = true;
	search.appendChild(bar);
	panel.appendChild(search);
	document.body.appendChild(panel);
	Collapse.install(panel, { scope: 'test.6' });
	const group = Collapse.group(search, {
		scope: 'test.6', id: 'search.active', label: 'Active filters',
		selector: '.sms-filter-bar', autoHideEmpty: true,
	});
	assert.strictEqual(group.container.hidden, true, 'empty fold is not shown');

	bar.hidden = false;
	group.sync();                          // MutationObserver does this in the browser
	assert.strictEqual(group.container.hidden, false, 'fold appears with its content');
});

// ---- 7. idempotency -------------------------------------------------------
check('installing twice does not nest headers', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	panel.appendChild(section('data', 'Data', [block('x')]));
	document.body.appendChild(panel);
	const first = Collapse.install(panel, { scope: 'test.7' });
	const second = Collapse.install(panel, { scope: 'test.7' });
	assert.strictEqual(second, first, 'same api returned');
	assert.strictEqual(panel.querySelectorAll('.sx-collapse-head').length, 1);
	assert.strictEqual(panel.querySelectorAll('.sx-collapse-body').length, 1);
});

// ---- 8. summary survives folding ------------------------------------------
check('a summary stays visible on a folded section', () => {
	const Collapse = load();
	localStorage.clear();
	const panel = document.createElement('div');
	panel.appendChild(section('records', 'Mapped records', [block('siraj-chip-row')]));
	document.body.appendChild(panel);
	const rec = Collapse.install(panel, { scope: 'test.8' }).byId.records;
	rec.setSummary('Showing all 4 types · 4 records');
	rec.set(false);
	const summary = rec.head.querySelector('.sx-collapse-summary');
	assert.strictEqual(summary.textContent, 'Showing all 4 types · 4 records');
	assert.strictEqual(summary.hidden, false, 'context is not folded away with the content');
});

console.log(`\nPanel collapse: ${passed}/8 checks passed`);
