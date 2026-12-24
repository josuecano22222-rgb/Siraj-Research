/* The map package in the browser: hierarchy lookups without the bench.
 *
 * The bench builds a package with the boundaries and places of the site
 * (geo_package.current). The browser keeps it in IndexedDB, loads it into a Web
 * Worker (siraj-geo-worker.js) and asks the bench for a newer one at every visit
 * and whenever the network returns.
 *
 * window.SirajGeo.resolve(lat, lon) answers from the package alone. The bench knows
 * more, so siraj-hierarchy.js asks it first and comes here if it does not answer.
 *
 * IndexedDB schema (database: 'siraj-geo', version 1):
 *   store 'package': key = 'current', value = { version, etag, payload }
 *   store 'tiles':   not used
 */
(function () {
	'use strict';
	const DB_NAME = 'siraj-geo';
	const DB_VERSION = 1;
	const WORKER_URL = '/assets/siraj_research/js/siraj-geo-worker.js';
	const PACKAGE_WAIT_MS = 1500;

	let db = null;
	let worker = null;
	let workerReady = false;
	let pending = {};     // pending query promises by id
	let nextId = 1;
	let currentPackage = null;
	let status_ = { offline_ready: false, version: 0, polyCount: 0, placeCount: 0, index_reason: '' };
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

	function fetchPackage(etag) {
		const query = etag ? '?version=' + encodeURIComponent(etag) : '';
		return fetch('/api/method/siraj_research.api.geo_package.current' + query,
			{ headers: { 'Accept': 'application/json' }, credentials: 'same-origin' })
			.then(res => {
				if (res.status === 304) return null;
				if (!res.ok) throw new Error('HTTP ' + res.status);
				return res.json();
			})
			// Frappe wraps plain results in "message"; the saved package has no wrapper.
			.then(body => (body && body.message !== undefined ? body.message : body));
	}

	// Ask the server for a newer package, then keep and load it.
	async function refresh(etag) {
		try {
			const pkg = await fetchPackage(etag);
			if (packageHasIndex(pkg)) {
				await dbPut('package', 'current',
					{ version: pkg.version | 0, etag: pkg.etag || '', payload: pkg, savedAt: Date.now() });
				loadIntoWorker(pkg);
			} else if (pkg && !currentPackage) {
				explainEmptyIndex('empty_package');
			}
		} catch (e) {
			console.warn('[SIRAJ] geo package fetch failed, using cache:', e && e.message);
		}
	}

	async function sync() {
		spawnWorker();
		try {
			const cached = await dbGet('package', 'current');
			// An empty cached payload is residue from an earlier empty export;
			// ignore it rather than letting it mask a good package forever.
			const usable = packageHasIndex(cached && cached.payload);
			if (usable) loadIntoWorker(cached.payload);
			// resolve() waits for this function. Do not hold it up during a slow
			// download, which finishes in the background. A browser without a network
			// (navigator.onLine) can still reach a bench on the same computer.
			await Promise.race([refresh(usable ? cached.etag : ''),
				new Promise(done => setTimeout(done, PACKAGE_WAIT_MS))]);
			if (!currentPackage) explainEmptyIndex(status_.index_reason || 'no_package');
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

	/** What the package knows about a point; null without a package. */
	async function resolve(lat, lon) {
		await initPromise;
		return queryWorker(lat, lon);
	}

	function status() {
		return Object.assign({}, status_);
	}

	// Expose the loaded package for pure client-side helpers (hierarchy
	// cascading, option lists) without a second fetch. Resolves after the
	// package sync has completed.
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
