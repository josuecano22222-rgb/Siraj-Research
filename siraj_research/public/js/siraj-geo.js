/* SIRAJ offline reverse-geocoding client.
 *
 * Responsibilities
 *   1. On page load, check the server's current spatial-package version
 *      (via geo_package.current, honouring ETag). If the cached version in
 *      IndexedDB matches the server ETag, use the cached copy; otherwise
 *      fetch the package, store it in IndexedDB, and load it into the
 *      Web Worker.
 *   2. Maintain one long-lived Web Worker (siraj-geo-worker.js) that
 *      holds the polygon R-tree and gazetteer points.
 *   3. Expose window.SirajGeo.resolve(lat, lon) → Promise<result>, which:
 *        - tries the SERVER first (fast network, authoritative, has full
 *          STRtree on shapely);
 *        - on any error / timeout (150 ms) / offline, falls back to the
 *          WORKER (returns the offline result immediately);
 *        - marks result.source = 'server' | 'offline-worker' so callers
 *          can show a subtle "offline" indicator if needed.
 *   4. Expose window.SirajGeo.status() → { online, offline_ready, version,
 *      polyCount, placeCount } for diagnostics in the map status bar.
 *
 * IndexedDB schema (database: 'siraj-geo', version 1):
 *   store 'package': key = 'current', value = { version, etag, payload }
 *   store 'tiles':   key = '<layer>/<z>/<x>/<y>', value = { data, ctype, savedAt }
 *     (reserved for future offline tile caching; not used yet)
 */
(function () {
	'use strict';
	const DB_NAME = 'siraj-geo';
	const DB_VERSION = 1;
	const WORKER_URL = '/assets/siraj_research/js/siraj-geo-worker.js';
	const SERVER_TIMEOUT_MS = 150;

	let db = null;
	let worker = null;
	let workerReady = false;
	let pending = {};     // pending query promises by id
	let nextId = 1;
	let currentPackage = null;
	let status_ = { online: true, offline_ready: false, version: 0, polyCount: 0,
		placeCount: 0, index_reason: '' };
	let initPromise = null;

	function openDB() {
		if (db) return Promise.resolve(db);
		return new Promise((resolve, reject) => {
			const req = indexedDB.open(DB_NAME, DB_VERSION);
			req.onupgradeneeded = () => {
				const d = req.result;
				if (!d.objectStoreNames.contains('package')) d.createObjectStore('package');
				if (!d.objectStoreNames.contains('tiles')) d.createObjectStore('tiles');
			};
			req.onsuccess = () => { db = req.result; resolve(db); };
			req.onerror = () => reject(req.error);
		});
	}
	function dbGet(store, key) {
		return openDB().then(d => new Promise((resolve, reject) => {
			const tx = d.transaction(store, 'readonly');
			const r = tx.objectStore(store).get(key);
			r.onsuccess = () => resolve(r.result);
			r.onerror = () => reject(r.error);
		}));
	}
	function dbPut(store, key, value) {
		return openDB().then(d => new Promise((resolve, reject) => {
			const tx = d.transaction(store, 'readwrite');
			tx.objectStore(store).put(value, key);
			tx.oncomplete = () => resolve();
			tx.onerror = () => reject(tx.error);
		}));
	}

	// A package with no polygons and no places is not an index: it is what the
	// server builds when no boundary dataset is active. Loading it made the
	// worker answer `no_index` to every query while the console said "index
	// ready" — the fields then stayed blank with nothing to show for it.
	function packageHasIndex(pkg) {
		if (!pkg) return false;
		const polys = pkg.polygons || pkg.rows || [];
		const places = pkg.places || [];
		return (polys.length + places.length) > 0;
	}

	let emptyWarned = false;
	function explainEmptyIndex(why) {
		status_.offline_ready = false;
		status_.index_reason = why;
		if (emptyWarned) return;
		emptyWarned = true;
		if (why === 'empty_package') {
			console.warn('[SIRAJ] offline geo index unavailable: the site package is empty ' +
				'(no active boundary dataset on the server). The country still resolves on the ' +
				'server from the bundled 1:110m pack; deeper levels need an imported dataset.');
		} else {
			console.warn('[SIRAJ] offline geo index unavailable: no package in IndexedDB ' +
				'and none served. The country still resolves on the server.');
		}
	}

	function spawnWorker() {
		if (worker) return;
		try {
			worker = new Worker(WORKER_URL);
		} catch (e) {
			console.warn('[SIRAJ] geo worker spawn failed:', e);
			worker = null;
			return;
		}
		worker.onmessage = (ev) => {
			const m = ev.data || {};
			if (m.type === 'ready') {
				status_.polyCount = m.count|0;
				status_.placeCount = m.places|0;
				status_.version = m.version|0;
				// "Ready" with an empty index is not ready: every query would answer
				// no_index while the caller believes it can work offline.
				workerReady = status_.polyCount > 0 || status_.placeCount > 0;
				status_.offline_ready = workerReady;
				if (!workerReady) { explainEmptyIndex('empty_package'); return; }
				status_.index_reason = '';
				console.info('[SIRAJ] offline geo index ready:', m.count, 'polygons,', m.places, 'places, version', m.version);
			} else if (m.type === 'result') {
				const p = pending[m.id];
				if (p) { delete pending[m.id]; p.resolve(m.result); }
			} else if (m.type === 'error') {
				console.warn('[SIRAJ] geo worker error:', m.message);
			}
		};
		worker.onerror = (e) => console.warn('[SIRAJ] geo worker error event:', e.message);
	}

	function loadIntoWorker(pkg) {
		if (!worker) spawnWorker();
		if (!worker) return;
		workerReady = false;
		worker.postMessage({ type: 'clear' });
		worker.postMessage({ type: 'load', package: pkg });
		currentPackage = pkg;
	}

	// Fetch package from the local static asset first when the site is
	// configured for zero-internet operation; otherwise try the API and
	// fall back to the same-origin static file. No remote host is contacted.
	function unwrap(wrapped, etag) {
		const body = (wrapped && wrapped.message !== undefined) ? wrapped.message : wrapped;
		return { etag: (body && body.etag) || etag || '', body: body };
	}
	function fetchStaticPackage(etag) {
		return fetch('/assets/siraj_research/data/geo-package.json',
			{ headers: { 'Accept': 'application/json' }, credentials: 'same-origin', cache: 'no-store' })
			.then(res => {
				if (!res.ok) throw new Error('static package HTTP ' + res.status);
				return res.json();
			})
			.then(body => unwrap(body, etag));
	}
	function fetchApiPackage(etag) {
		const headers = { 'Accept': 'application/json' };
		if (etag) headers['If-None-Match'] = etag;
		const query = etag ? ('?version=' + encodeURIComponent(etag)) : '';
		const api = fetch('/api/method/siraj_research.api.geo_package.current' + query,
			{ headers, credentials: 'same-origin' })
			.then(res => {
				if (res.status === 304) return { __notModified: true, etag };
				if (!res.ok) throw new Error('HTTP ' + res.status);
				return res.json().then(w => unwrap(w, etag));
			});
		// A short timeout keeps startup responsive when the API is absent.
		const timed = new Promise((_, reject) => setTimeout(
			() => reject(new Error('geo package API timeout')), 1500));
		return Promise.race([api, timed]);
	}
	function fetchPackage(etag) {
		// Bootstrap mode means "serve the index from this origin", not "fail
		// when the static route is missing": a stale sites/assets symlink that
		// 404s must not leave the map without an index while the same-origin
		// API can still answer. Both branches end at the same-origin server.
		if (window.SIRAJ_OFFLINE_BOOTSTRAP) {
			return fetchStaticPackage(etag).catch(() => fetchApiPackage(etag));
		}
		return fetchApiPackage(etag).catch(() => fetchStaticPackage(etag));
	}

	async function sync() {
		spawnWorker();
		try {
			const cached = await dbGet('package', 'current');
			// An empty cached payload is residue from an earlier empty export;
			// ignore it rather than letting it mask a good package forever.
			let pkg = packageHasIndex(cached && cached.payload) ? cached.payload : null;
			let etag = pkg ? (cached && cached.etag) : null;
			if (navigator.onLine !== false) {
				try {
					const res = await fetchPackage(etag);
					if (res.__notModified) {
						// cached copy still fresh; ensure loaded in worker
					} else if (packageHasIndex(res.body)) {
						pkg = res.body;
						etag = res.etag;
						await dbPut('package', 'current', { version: pkg.version|0, etag, payload: pkg, savedAt: Date.now() });
					} else if (res.body) {
						// Served, but empty. Keep whatever good copy we had and say why
						// the index is not there.
						explainEmptyIndex('empty_package');
					}
				} catch (e) {
					console.warn('[SIRAJ] geo package fetch failed, using cache:', e && e.message);
					status_.online = false;
				}
			}
			if (pkg) loadIntoWorker(pkg);
			else explainEmptyIndex(status_.index_reason || 'no_package');
		} catch (e) {
			console.warn('[SIRAJ] geo sync failed:', e);
		}
	}

	function queryWorker(lat, lon) {
		return new Promise((resolve) => {
			if (!worker || !workerReady) return resolve(null);
			const id = nextId++;
			pending[id] = { resolve: resolve };
			worker.postMessage({ type: 'query', id: id, lat: lat, lon: lon });
			// Defensive timeout (worker should answer in <50 ms).
			setTimeout(() => { if (pending[id]) { delete pending[id]; resolve(null); } }, 500);
		});
	}

	function queryServer(lat, lon) {
		return new Promise((resolve) => {
			let done = false;
			const t = setTimeout(() => { if (!done) { done = true; resolve(null); } }, SERVER_TIMEOUT_MS);
			frappe.call({
				method: 'siraj_research.api.geo_resolve.resolve_point',
				args: { latitude: lat, longitude: lon },
				type: 'GET',
				callback: (r) => { if (done) return; done = true; clearTimeout(t); resolve(r && r.message); },
				error: () => { if (done) return; done = true; clearTimeout(t); resolve(null); },
			});
		});
	}

	async function resolve(lat, lon) {
		await initPromise;
		if (navigator.onLine === false) {
			status_.online = false;
			const r = await queryWorker(lat, lon);
			if (r) return r;
			return { lat, lon, on_land: false, admin_chain: {}, warnings: ['offline_no_index'], source: 'offline-fail' };
		}
		// Race: prefer server, fall back to worker.
		const serverPromise = queryServer(lat, lon);
		const timer = new Promise(r => setTimeout(() => r('__timeout__'), SERVER_TIMEOUT_MS));
		const first = await Promise.race([serverPromise, timer]);
		if (first && first !== '__timeout__') {
			status_.online = true;
			first.source = 'server';
			return first;
		}
		// Server timeout or error — try worker (and still wait for server
		// in the background for next call's LRU cache; but don't block).
		const workerRes = await queryWorker(lat, lon);
		if (workerRes) return workerRes;
		// Wait for server fully as a last resort.
		const serverRes = await serverPromise;
		if (serverRes) { serverRes.source = 'server'; return serverRes; }
		return { lat, lon, on_land: false, admin_chain: {}, warnings: ['unreachable'], source: 'none' };
	}

	function status() {
		return Object.assign({}, status_);
	}

	// Expose the loaded package for pure client-side helpers (hierarchy
	// cascading, option lists) without a second fetch. Resolves after the
	// IndexedDB/static-package sync has completed.
	async function ready() {
		await initPromise;
		return currentPackage;
	}
	function getPackage() {
		return currentPackage;
	}

	// Kick off initialization (lazy; resolve() waits on it).
	initPromise = sync();
	window.SirajGeo = { resolve, status, sync, ready, getPackage };
	// Re-sync when browser comes back online.
	if (typeof window.addEventListener === 'function') {
		window.addEventListener('online', () => { sync(); });
	}
})();
