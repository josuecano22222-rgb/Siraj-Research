// Real-browser visual/interaction smoke with synthetic data, not a Frappe integration test.
//   CHROME_PATH=/usr/bin/google-chrome npm run test:browser
const assert = require('assert');
const path = require('path');
const fs = require('fs');
const zlib = require('zlib');
const {launch} = require('./chrome');
const ROOT = path.resolve(__dirname, '../..');
const asset = name => path.join(ROOT, 'siraj_research/public', name);

/** An empty PNG. Its width tells the map where a tile comes from. */
function png(width) {
	const chunk = (type, data) => {
		const body = Buffer.concat([Buffer.from(type), data]), ends = Buffer.alloc(8);
		ends.writeUInt32BE(data.length, 0);
		ends.writeUInt32BE(zlib.crc32(body), 4);
		return Buffer.concat([ends.subarray(0, 4), body, ends.subarray(4)]);
	};
	const head = Buffer.from([0, 0, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, 0]); // 8 bit, grey
	head.writeUInt32BE(width, 0);
	head.writeUInt32BE(width, 4);
	return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head),
		chunk('IDAT', zlib.deflateSync(Buffer.alloc((width + 1) * width, 230))), chunk('IEND', Buffer.alloc(0))]);
}

(async () => {
	const browser = await launch();
	const page = await browser.newPage();
	const errors = [], tileRequests = [], elsewhere = [];
	let tile = png(256); // as from a provider
	await page.setRequestInterception(true);
	page.on('request', request => {
		if (request.url().startsWith('https://site.test/api/method/siraj_research.tile_cache.tile?')) {
			tileRequests.push(request.url());
			request.respond({status:200, contentType:'image/png', body:tile});
		} else {
			if (!/^(data|blob|about):/.test(request.url())) elsewhere.push(request.url());
			request.continue();
		}
	});
	page.on('pageerror', error => errors.push(error.stack));
	page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()); });
	try {
		await page.setViewport({width: 1440, height: 1000});
		await page.setContent('<!doctype html><html><head><base href="https://site.test/"></head><body><div id="host"></div></body></html>');
		await page.evaluate(() => { window.__ = s => s; window.frappe = {boot:{}}; });
		for (const file of ['vendor/leaflet/leaflet.css', 'css/siraj-map-toolbar.css', 'css/siraj_explorer.css']) await page.addStyleTag({path: asset(file)});
		for (const file of [require.resolve('jquery/dist/jquery.js'), ...['vendor/leaflet/leaflet.js', 'js/siraj-record-meta.js', 'js/siraj-map-toolbar.js', 'vendor/leaflet-markercluster/leaflet.markercluster.js', 'vendor/topojson/topojson-client.min.js', 'vendor/vis-network/vis-network.min.js', 'vendor/d3/d3.min.js', 'vendor/d3-sankey/d3-sankey.min.js', 'js/structure_deck.js', 'js/siraj-map-kit.js', 'js/siraj-map/siraj-filters.js', 'js/siraj-server.js', 'js/siraj-basemap.js', 'js/siraj-records-view.js', 'js/siraj-profile-fields.js'].map(asset)]) await page.addScriptTag({path: file});
		const world = JSON.parse(fs.readFileSync(asset('vendor/world-atlas/countries-110m.json'), 'utf8'));
		await page.evaluate((world) => {
			window.__ = (s, args) => args ? s.replace(/\{(\d+)\}/g, (_, i) => args[i]) : s;
			window.provider = {state: 'ready'};
			const answers = {
				'countries-110m': () => world,
				'tile_cache.active_layer': () => ({message: {layers: ['standard', 'aerial', 'hybrid', 'local'].map(key => (
					{key, label: key, attribution: 'Tiles of ' + key, minZoom: 0, maxZoom: 19, overlay: false}))}}),
				'tile_cache.provider': () => ({message: window.provider}),
				'local_map.labels': () => ({message: [{name_en: 'Baghdad', name_ar: 'بغداد', lat: 33.3, lon: 44.4}]}),
			};
			window.fetch = async url => {
				const name = Object.keys(answers).find(part => url.includes(part));
				return name ? {ok:true, json:async()=>answers[name]()} : {ok:false, status:404};
			};
			window.downloads = [];
			URL.createObjectURL = blob => { window.downloads.push(blob); return 'blob:test'; };
			URL.revokeObjectURL = () => {};
			HTMLAnchorElement.prototype.click = function () {};
			const countries = ['Iraq', 'Jordan', 'Syria', 'Lebanon', 'Yemen', 'Egypt', 'Turkey'];
			const groups = countries.map(label => ({label, count: 60, group_count: 5, children: ['Researcher', 'Historian', 'Analyst', 'Officer', 'Author'].map(label => ({label, count: 12, group_count: 3, children: [3, 4, 5].map((count, i) => ({label: ['Draft', 'Reviewed', 'Published'][i], count, group_count: 0, children: []}))}))}));
			const nodes = Array.from({length: 20}, (_, i) => ({doctype: i % 2 ? 'Person' : 'Institution', name: 'n' + i, label: 'Record ' + i, details: {Status: 'Draft'}}));
			nodes[1].label = 'Record <1> & friends';
			const graph = {nodes, edges: nodes.slice(1).map((n, i) => ({name: 'r' + i, source: [nodes[0].doctype, nodes[0].name], target: [n.doctype, n.name], type: 'Member', direction: 'Directed'})), truncated: []};
			graph.edges.push({name:'parallel', source:[nodes[0].doctype,nodes[0].name], target:[nodes[1].doctype,nodes[1].name], type:'Parallel', direction:'Symmetric'}, {name:'loop', source:[nodes[1].doctype,nodes[1].name], target:[nodes[1].doctype,nodes[1].name], type:'Loop', direction:'Directed'});
			const points = nodes.map((n, i) => ({...n, latitude: 30 + i * .25, longitude: 43 + i * .35}));
			window.frappe = {
				pages: {'siraj-explorer': {}},
				ui: {make_app_page: ({parent}) => ({main: $(parent)})},
				utils: {escape_html: text => $('<i>').text(text).html()},
				require: async () => {},
				set_route() {},
				call: async ({method}) => {
					if (method.endsWith('geographic_data')) return {message: {points, truncated: []}};
					if (method.endsWith('relationship_data')) return {message: graph};
					if (method.endsWith('get_entity_network')) return {message: {nodes: [], edges: [], unmapped: [], truncated: false, types: {}}};
					return {message: {doctype: 'Person', dimensions: ['Nationality', 'Classification', 'Status'], count: 420, group_count: 7, children: groups}};
				},
			};
		}, world);
		await page.addScriptTag({path: path.join(ROOT, 'siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.js')});
		await page.evaluate(() => frappe.pages['siraj-explorer'].on_page_load(document.getElementById('host')));
		await page.waitForSelector('.sx-record-item');
		assert.strictEqual(await page.$$eval('.sx-record-item', list => list.length), 20);
		const aerialTileRequest = page.waitForRequest(request => request.url().includes('tile_cache.tile?layer=aerial'));
		await page.click('button[data-siraj-key="basemap_satellite"]');
		await aerialTileRequest;
		await page.waitForFunction(() => [...document.querySelectorAll('.leaflet-tile')].some(t => t.complete && t.naturalWidth > 0));
		assert(tileRequests.some(url => url.includes('layer=aerial')));
		assert.equal(await page.$eval('.leaflet-control-attribution', e => e.querySelectorAll('img').length), 0);
		assert.equal(await page.$('.siraj-map-notice:not([hidden])'), null, 'a working provider needs no notice');

		// The provider fails: the bench draws the tiles, the map says so and writes the names.
		tile = png(510);
		await page.evaluate(() => { window.provider = {state: 'paused', text: 'No connection.', retry_in: 60}; });
		await page.click('button[data-siraj-key="basemap_hybrid"]');
		await page.waitForFunction(() => /No connection/.test((document.querySelector('.siraj-map-notice:not([hidden])') || {}).textContent));
		await page.waitForFunction(() => [...document.querySelectorAll('.siraj-map-name')].some(name => name.textContent === 'Baghdad'));
		assert(await page.$('.leaflet-sirajLand-pane :is(path, canvas)'), 'the outlines of the countries lie below the tiles');
		await page.click('.sx-record-item');
		await page.waitForSelector('.sx-aside .sx-record-title');
		assert.strictEqual(await page.$eval('.sx-aside .sx-record-title', e => e.textContent), 'Record 0');
		await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent === 'Structures').click());
		await page.waitForSelector('.sd-tabs');
		for (const mode of ['treemap', 'rings', 'flow', 'matrix', 'discs', 'tree']) {
			await page.click(`.sd-tabs [data-mode="${mode}"]`);
			assert(await page.$('.sd-stage svg'), `${mode} must render an SVG`);
			assert((await page.$$('.sd-mark')).length, `${mode} must render selectable marks`);
			assert.strictEqual(await page.$$eval('.sd-stage [d]', els => els.filter(e => /NaN|Infinity/.test(e.getAttribute('d'))).length), 0);
		}
		await page.select('select[aria-label="Structure depth"]', '1');
		assert(await page.$eval('.sd-stage', el => el.textContent.includes('▸ 5')), 'depth-collapsed tree must show the group count');
		await page.select('select[aria-label="Structure depth"]', '3');
		await page.focus('.sd-stage'); await page.keyboard.press('2');
		assert(await page.$eval('.sd-tabs [data-mode="rings"]', el => el.classList.contains('active')), 'number key should switch layout');
		await page.click('.sd-tabs [data-mode="tree"]');
		await page.click('.sd-toggle[aria-label="Expand branch"]');
		assert((await page.$$('.sd-mark')).length > 8, 'tree expansion must reveal children');
		await page.type('.sd-find', 'Historian'); await page.keyboard.press('Enter');
		assert.strictEqual(await page.$eval('.sx-aside h4', el => el.textContent), 'Historian');
		assert(await page.$eval('.sd-crumbs', el => el.textContent.includes('Iraq')));
		await page.click('.sd-tabs [data-mode="flow"]');
		const stroke = await page.$eval('.sd-stage path.sd-mark', el => ({stroke: getComputedStyle(el).stroke, width: parseFloat(getComputedStyle(el).strokeWidth)}));
		assert(stroke.width > 1 && stroke.stroke !== 'rgb(255, 255, 255)', 'flow links must be visible');
		await page.evaluate(() => [...document.querySelectorAll('.sd-bar button')].find(b => b.textContent === 'Zoom in').click());
		assert(await page.$eval('.sd-stage svg > g', el => /scale\(1.25\)/.test(el.getAttribute('transform'))));
		await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent === 'Relationship map').click());
		await page.waitForSelector('select[aria-label="Relationship layout"]');
		await page.evaluate(() => [...document.querySelectorAll('.sx-tools button')].find(b => b.textContent === 'Export SVG').click());
		const networkExport = await page.evaluate(() => window.downloads.at(-1).text());
		assert(networkExport.includes('Record 0') && networkExport.includes('marker-end') && networkExport.includes('Member') && networkExport.includes('Loop') && networkExport.includes('Parallel'));
		assert(!networkExport.includes('NaN') && !networkExport.includes('Infinity'));
		assert(networkExport.includes('Record &lt;1&gt; &amp; friends'));
		assert(await page.evaluate(text => !new DOMParser().parseFromString(text, 'image/svg+xml').querySelector('parsererror'), networkExport), 'network SVG must parse');
		await page.select('select[aria-label="Relationship layout"]', 'matrix');
		assert.strictEqual(await page.$$eval('.sx-matrix-cell', list => list.length), 21);
		await page.evaluate(() => [...document.querySelectorAll('.sx-tools button')].find(b => b.textContent === 'Export SVG').click());
		const matrixExport = await page.evaluate(() => window.downloads.at(-1).text());
		assert(matrixExport.includes('Record 0') && matrixExport.includes('font-family="sans-serif"') && matrixExport.includes('stroke-width="1"'));
		assert(await page.evaluate(text => !new DOMParser().parseFromString(text, 'image/svg+xml').querySelector('parsererror'), matrixExport), 'matrix SVG must parse');
		await page.click('.sx-matrix-cell');
		assert.strictEqual(await page.$eval('.sx-aside h4', e => e.textContent), 'Parallel');
		await page.type('.sx-atlas-rail input[type="search"]', 'Record 0');
		await page.evaluate(() => [...document.querySelectorAll('.sx-tools button')].find(b => b.textContent === 'Export SVG').click());
		const filteredExport = await page.evaluate(() => window.downloads.at(-1).text());
		assert(filteredExport.includes('Record 0') && !filteredExport.includes('Record 2'));
		await page.setViewport({width: 390, height: 844});
		await page.evaluate(() => { document.documentElement.dir = 'rtl'; [...document.querySelectorAll('button')].find(b => b.textContent === 'Structures').click(); });
		await page.waitForSelector('.sd-tabs');
		await page.click('.sd-tabs [data-mode="rings"]');
		assert.strictEqual(await page.$eval('.sd-stage svg', svg => svg.getAttribute('direction')), 'ltr');
		assert(await page.$eval('.sd-stage', el => el.getBoundingClientRect().width > 0));
		assert.deepStrictEqual(errors, []);
		assert.deepStrictEqual(elsewhere, [], 'the page asks no other server');
		console.log('Headless Chromium smoke passed: local map, six structure layouts, tree expansion, flow visibility, zoom and relationship matrix.');
	} finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
