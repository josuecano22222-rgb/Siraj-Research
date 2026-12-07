// Country form: the civil catalogue panel must say the truth, and offer the
// honest action. Run with: node tests/test_country_catalogue_panel.js
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const source = fs.readFileSync(
	path.join(__dirname, '..', 'siraj_research', 'public', 'js', 'country_catalogue.js'),
	'utf8',
);

function boot({ hasRole = true, payload, preview = null, run = null } = {}) {
	const dom = new JSDOM('<!doctype html><div id="host"></div>', { runScripts: 'outside-only' });
	const calls = [];
	const alerts = [];
	const messages = [];
	const confirmed = [];
	dom.window.__ = (text, args) => (Array.isArray(args)
		? text.replace(/\{(\d+)\}/g, (match, index) => args[Number(index)])
		: text);
	dom.window.frappe = {
		boot: { site_name: 'bench.local' },
		user: { has_role: () => hasRole },
		call(options) {
			calls.push(options);
			if (options.method.endsWith('.coverage')) {
				options.callback({ message: payload });
			} else if (options.method.endsWith('.preview')) {
				options.callback({ message: preview });
			} else if (options.method.endsWith('.run')) {
				options.callback({ message: run });
			}
		},
		msgprint: (o) => messages.push(o),
		show_alert: (o) => alerts.push(o),
		confirm: (message, onYes) => {
			confirmed.push(message);
			onYes();
		},
		ui: { form: { on: (doctype, handlers) => { dom.window.__handlers = { doctype, handlers }; } } },
	};
	dom.window.document.getElementById('host').innerHTML = '';
	dom.window.eval(source);
	return { dom, calls, alerts, messages, confirmed, panel: dom.window.SirajCataloguePanel };
}

const palestine = {
	pack: 'siraj-civil-catalogue-1',
	licence: 'CC BY 4.0',
	attribution: 'Administrative divisions from openadmindata.org',
	verify: { ok: true },
	levels: [
		{ level: 1, doctype: 'Governorate', parent: 'Country' },
		{ level: 2, doctype: 'District', parent: 'Governorate' },
	],
	countries: [
		{
			country: 'PS',
			country_document: 'Palestine',
			published: 18,
			placeable: 16,
			stored: 16,
			missing: 2,
			complete: false,
			counts: { 1: 2, 2: 16 },
			stored_by_level: { 1: 16, 2: 0 },
			mapping: { 2: 1 },
			unmapped: [1],
			levels: { 1: 'Region', 2: 'Governorate' },
		},
	],
};

function table(dom) {
	return [...dom.window.document.querySelectorAll('.siraj-catalogue-levels tbody tr')].map(
		(tr) => [...tr.children].map((td) => td.textContent),
	);
}

// 1. The three numbers, and the table that explains them.
{
	const { dom, panel } = boot({ payload: palestine });
	const host = dom.window.document.getElementById('host');
	panel.render(host, palestine, { doc: { code: 'PS' } });
	// "Published" counts what can be stored: 16, not the 18 the source publishes.
	assert.ok(!host.querySelector('.siraj-catalogue-head').textContent.includes('18'),
		'an unplaceable level must not inflate the headline');
	assert.ok(host.querySelector('.siraj-catalogue-head').textContent.includes('Published 16'));
	assert.deepStrictEqual(table(dom)[0], ['Governorate', 'Governorate', '16', '16']);
	// District is a real SIRAJ level this country does not publish: zero, not blank.
	assert.deepStrictEqual(table(dom)[1], ['District', 'not published', '0', '0']);
	// The unmapped source level is shown, not hidden: 2 Regions exist and are not stored.
	assert.deepStrictEqual(table(dom)[2], ['No SIRAJ level', 'Region', '2', '0']);
	assert.ok(host.querySelector('.siraj-catalogue-attribution').textContent.includes('CC BY 4.0'));
}

// 2. A small country with missing rows gets the Store button; pressing it runs.
{
	const { dom, panel, confirmed, alerts } = boot({
		payload: palestine,
		run: { created: 2, matched: 16, skipped: 0 },
	});
	const host = dom.window.document.getElementById('host');
	panel.render(host, palestine, { doc: { code: 'PS' } });
	const store = [...host.querySelectorAll('button')].find((b) => b.textContent.includes('Store'));
	assert.ok(store, 'a small country should offer Store');
	store.click();
	assert.strictEqual(confirmed.length, 1);
	assert.ok(alerts[0].message.includes('2'));
}

// 3. A country too big for a request gets the bench command instead of a button.
{
	const big = JSON.parse(JSON.stringify(palestine));
	big.countries[0] = { ...big.countries[0], country: 'TH', published: 88187,
		placeable: 88187, stored: 0, missing: 88187 };
	const { dom, panel } = boot({ payload: big });
	const host = dom.window.document.getElementById('host');
	panel.render(host, big, { doc: { code: 'TH' } });
	assert.strictEqual([...host.querySelectorAll('button')].filter((b) => b.textContent.includes('Store')).length, 0);
	const code = host.querySelector('.siraj-catalogue-command');
	assert.ok(code.textContent.includes('civil-catalogue-import --country TH'));
	assert.ok(code.textContent.includes('bench --site bench.local'));
}

// 4. Without System Manager the button is never offered, even for a small country.
{
	const { dom, panel } = boot({ payload: palestine, hasRole: false });
	const host = dom.window.document.getElementById('host');
	panel.render(host, palestine, { doc: { code: 'PS' } });
	assert.strictEqual([...host.querySelectorAll('button')].filter((b) => b.textContent.includes('Store')).length, 0);
	assert.ok(host.querySelector('.siraj-catalogue-command'));
}

// 5. Preview asks the server and reports without writing.
{
	const { dom, panel, messages, calls } = boot({
		payload: palestine,
		preview: { created: 16, matched: 0, skipped: 0, dry_run: true },
	});
	const host = dom.window.document.getElementById('host');
	panel.render(host, palestine, { doc: { code: 'PS' } });
	[...host.querySelectorAll('button')].find((b) => b.textContent.includes('Preview')).click();
	assert.strictEqual(calls[0].method, 'siraj_research.api.civil_catalogue.preview');
	assert.strictEqual(calls[0].args.country, 'PS');
	assert.ok(messages[0].message.includes('16'));
}

// 6. The form hook mounts on a saved Country and skips a new one.
{
	const { panel, calls } = boot({ payload: palestine });
	const sections = [];
	const frm = {
		doc: { code: 'PS' },
		is_new: () => false,
		dashboard: { add_section: (el, title) => sections.push([el, title]) },
	};
	panel.mount(frm);
	assert.strictEqual(sections.length, 1);
	assert.strictEqual(sections[0][1], 'Civil catalogue');
	assert.strictEqual(calls[0].method, 'siraj_research.api.civil_catalogue.coverage');

	const fresh = { doc: {}, is_new: () => true, dashboard: { add_section: () => { throw new Error('no'); } } };
	panel.mount(fresh); // must not throw
}

// 7. A complete country says so.
{
	const done = JSON.parse(JSON.stringify(palestine));
	done.countries[0] = { ...done.countries[0], stored: 16, placeable: 16, missing: 0,
		complete: true, stored_by_level: { 1: 16, 2: 0 } };
	const { dom, panel } = boot({ payload: done });
	const host = dom.window.document.getElementById('host');
	panel.render(host, done, { doc: { code: 'PS' } });
	assert.strictEqual(host.querySelector('.siraj-catalogue-head').getAttribute('data-complete'), '1');
	assert.ok(host.querySelector('.siraj-catalogue-head').textContent.includes('Missing 0'));
}

console.log('Civil catalogue panel: coverage, preview, store, and the bench fallback all behave.');
