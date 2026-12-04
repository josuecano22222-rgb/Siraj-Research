// Contract test for the SIRAJ Leaflet lease (public/js/siraj-map/siraj-leaflet-loader.js).
//
// The defect this guards against: frappe.require(list) runs the whole list
// through Promise.all, so listing leaflet.js and leaflet.markercluster.js
// together never guaranteed order. The plugin resolves the bare global `L`
// when it evaluates, so when it ran first (or when desk's own Leaflet 1.2.0
// owned `window.L`) it threw "<undefined>.extend" and the Explorer lost the
// whole geography view. The loader must (1) impose order, (2) refuse to hand
// a non-Leaflet `window.L` to the plugin, (3) report clustering availability
// instead of throwing, and (4) allow a retry after a failed load.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const root = path.resolve(__dirname, '..') + '/';
const loaderSource = fs.readFileSync(
	root + 'siraj_research/public/js/siraj-map/siraj-leaflet-loader.js', 'utf8');

function makeLeaflet(version, withCluster) {
	const L = {
		version: version || '1.9.4',
		FeatureGroup: { extend: () => ({}) },
		Marker: { prototype: { options: {} } },
		map: () => ({}),
		divIcon: () => ({}),
		layerGroup: () => ({ addTo: () => ({}), clearLayers: () => {}, addLayer: () => {} }),
		Icon: {
			Default: {
				options: {},
				mergeOptions(opts) { Object.assign(this.options, opts); },
			},
		},
	};
	if (withCluster) L.markerClusterGroup = () => ({ addTo: () => ({}) });
	return L;
}

// A window whose <head> records script tags instead of fetching them. The test
// drains them in order, exactly like a browser executing classic scripts.
function harness() {
	const dom = new JSDOM('<!doctype html><html><head></head><body></body></html>', {
		url: 'http://site.test/app/siraj-explorer',
		runScripts: 'outside-only',
	});
	const w = dom.window;
	w.console = { log: () => {}, info: () => {}, warn: () => {}, error: () => {} };
	const tags = [];
	w.document.head.appendChild = (node) => { tags.push(node); return node; };
	w.eval(loaderSource);
	return {
		w,
		tags,
		urls: () => tags.map((t) => t.getAttribute('data-siraj-asset')),
		// Execute the oldest queued tag after letting `apply` mutate the window.
		async drain(apply) {
			const tag = tags.find((t) => !t.__done);
			if (!tag) throw new Error('nothing queued to execute');
			tag.__done = true;
			if (apply) apply(tag);
			tag.onload && tag.onload();
			// allow the promise chain to advance
			await new Promise((r) => setTimeout(r, 0));
			return tag;
		},
		async fail(apply) {
			const tag = tags.find((t) => !t.__done);
			if (!tag) throw new Error('nothing queued to fail');
			tag.__done = true;
			if (apply) apply(tag);
			tag.onerror && tag.onerror();
			await new Promise((r) => setTimeout(r, 0));
			return tag;
		},
	};
}

(async () => {
	// ---- 1. cold start: leaflet first, cluster only after it registered ----
	{
		const h = harness();
		const pending = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		assert.deepStrictEqual(h.urls(), ['/assets/siraj_research/vendor/leaflet/leaflet.js'],
			'only Leaflet is requested first; the plugin must not be fetched in parallel');
		await h.drain((tag) => { assert(tag.src.endsWith('leaflet.js')); h.w.L = makeLeaflet('1.9.4', false); });
		assert.deepStrictEqual(h.urls().slice(1),
			['/assets/siraj_research/vendor/leaflet-markercluster/leaflet.markercluster.js'],
			'the plugin is requested only after Leaflet is present');
		await h.drain(() => { h.w.L.markerClusterGroup = () => ({ addTo: () => ({}) }); });
		const lease = await pending;
		assert.strictEqual(lease.cluster, true, 'clustering reported as available');
		assert.strictEqual(lease.version, '1.9.4');
		assert.strictEqual(lease.leaflet, h.w.L, 'lease returns the global the plugin attached to');
	}

	// ---- 2. caching: a second caller reuses the lease and loads nothing ----
	{
		const h = harness();
		h.w.L = makeLeaflet('1.9.4', true);
		const a = await h.w.SirajLeaflet.ensure();
		const b = await h.w.SirajLeaflet.ensure();
		assert.strictEqual(a, b, 'ensure() returns the same lease');
		assert.deepStrictEqual(h.urls(), [], 'a live Leaflet + plugin needs no network');
	}

	// ---- 3. a stub in window.L is never handed to the plugin ----
	{
		const h = harness();
		h.w.L = {};                                   // e.g. a failed/partial load
		h.w.leaflet = makeLeaflet('1.9.4', false);    // the real exports live here
		const pending = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		assert.deepStrictEqual(h.urls(),
			['/assets/siraj_research/vendor/leaflet-markercluster/leaflet.markercluster.js'],
			'a real window.leaflet is adopted instead of reloading Leaflet');
		await h.drain(() => { h.w.L.markerClusterGroup = () => ({}); });
		const lease = await pending;
		assert.strictEqual(lease.cluster, true);
		assert.strictEqual(h.w.L, h.w.leaflet, 'window.L points at the repaired build');
	}

	// ---- 4. plugin that silently fails to register is reported, not thrown ----
	{
		const h = harness();
		h.w.L = makeLeaflet('1.9.4', false);
		const pending = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		await h.drain();                               // "loads" but defines nothing
		const lease = await pending;
		assert.strictEqual(lease.cluster, false, 'missing plugin degrades instead of rejecting');
		assert(lease.leaflet && lease.leaflet.FeatureGroup, 'Leaflet itself is still usable');
	}

	// ---- 5. a failed Leaflet load rejects, and the next call retries ----
	{
		const h = harness();
		const first = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		await h.fail();
		await assert.rejects(first, /failed to load/i, 'a failed load rejects with a clear message');
		assert.strictEqual(h.tags.length, 1, 'the failed tag is removed from the document');

		const second = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		await h.drain(() => { h.w.L = makeLeaflet('1.9.4', true); });
		const lease = await second;
		assert.strictEqual(lease.cluster, true, 'retry succeeds after a failed load');
		assert.strictEqual(h.tags.length, 2, 'the retry issues a second request');
	}

	// ---- 6. diagnostics stay useful for a bug report ----
	{
		const h = harness();
		h.w.L = makeLeaflet('1.2.0', false);
		const d = h.w.SirajLeaflet.diagnostics();
		assert.strictEqual(d.isLeaflet, true);
		assert.strictEqual(d.version, '1.2.0', 'version is reported (desk ships 1.2.0)');
		assert.strictEqual(d.cluster, false, 'a build without the plugin is reported as such');
	}

	// ---- 7. the desk's own Leaflet build is not good enough ----
	{
		const h = harness();
		h.w.L = makeLeaflet('1.2.0', true);          // frappe/public/js/leaflet.bundle.js
		const pending = h.w.SirajLeaflet.ensure();
		await new Promise((r) => setTimeout(r, 0));
		assert.deepStrictEqual(h.urls().slice(0, 1),
			['/assets/siraj_research/vendor/leaflet/leaflet.js'],
			'a foreign Leaflet version is replaced by the vendored build');
		await h.drain(() => { h.w.L = makeLeaflet('1.9.4', true); });
		const lease = await pending;
		assert.strictEqual(lease.version, '1.9.4', 'lease reports the vendored version');
		assert.strictEqual(lease.leaflet, h.w.L);
	}

	// ---- 8. default marker images always have URLs ----
	{
		const h = harness();
		h.w.L = makeLeaflet('1.9.4', true);
		await h.w.SirajLeaflet.ensure();
		const opts = h.w.L.Icon.Default.options;
		assert.strictEqual(opts.iconUrl,
			'/assets/siraj_research/vendor/leaflet/images/marker-icon.png',
			'default marker icon gets a vendored URL instead of an empty src');
		assert(opts.iconRetinaUrl && opts.shadowUrl, 'retina and shadow URLs are pinned too');
		const d = h.w.SirajLeaflet.diagnostics();
		assert.strictEqual(d.isVendorBuild, true);
		assert.strictEqual(d.expectedVersion, '1.9.4');
	}

	console.log('Leaflet lease: ordered loading, stub repair, graceful clustering fallback and retry passed');
})().catch((error) => {
	console.error(error);
	process.exitCode = 1;
});
