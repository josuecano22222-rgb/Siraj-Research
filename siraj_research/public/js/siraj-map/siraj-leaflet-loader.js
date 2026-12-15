/* SIRAJ Leaflet lease — one serialised loader for the vendored Leaflet build
 * (public/vendor/leaflet/leaflet.js, 1.9.4) and its marker-cluster plugin.
 *
 * Why this file exists
 * -------------------
 * frappe.require(list) does not honour list order: AssetManager.execute()
 * (frappe/public/js/frappe/assets.js) maps the list through Promise.all, so
 * every script is fetched and executed as soon as it arrives. Listing
 * leaflet.js next to leaflet.markercluster.js therefore documented an order
 * the framework never guaranteed. The plugin resolves the *bare global* `L`
 * when it evaluates:
 *
 *     var t = L.MarkerClusterGroup = L.FeatureGroup.extend(...)
 *
 * so when it wins that race it fails inside itself — either `L is not defined`
 * or, when another Leaflet build already owns `window.L`, "Cannot read
 * properties of undefined (reading 'extend')" — and `L.markerClusterGroup`
 * never exists. The Explorer then died at `L.markerClusterGroup(...)` and the
 * whole geography view was lost.
 *
 * The collision is real on desk: Frappe v16 ships its own Leaflet 1.2.0
 * (frappe/public/js/leaflet.bundle.js) which also assigns `window.L`, and a
 * failed or partial load can leave a stub object behind. Desk pages therefore
 * need a loader that (a) runs the two scripts strictly in order, (b) proves
 * `window.L` is an actual Leaflet build before the plugin touches it and
 * repairs it when it is not, and (c) reports whether clustering is usable so
 * callers can degrade instead of throwing.
 *
 * Contract
 * --------
 *   SirajLeaflet.ensure() -> Promise<{ leaflet, cluster, version }>
 *       leaflet — a build with FeatureGroup/Marker/map/divIcon
 *       cluster — whether leaflet.markerClusterGroup is a function
 *       version — leaflet.version of the leased build
 *     The promise is cached; failures clear the cache so a retry is possible.
 *   SirajLeaflet.diagnostics() -> plain object for bug reports.
 *   SirajLeaflet.reset() -> drops the cache (tests only).
 *
 * Never call ensure() twice in parallel for ordering reasons — it is safe to,
 * because both callers receive the same promise.
 */
(function (global) {
	'use strict';
	if (global.SirajLeaflet) return;

	var VENDOR = '/assets/siraj_research/vendor/';
	var LEAFLET_JS = VENDOR + 'leaflet/leaflet.js';
	var CLUSTER_JS = VENDOR + 'leaflet-markercluster/leaflet.markercluster.js';

	// The build this app is written and tested against. Desk ships Leaflet
	// 1.2.0 (frappe/public/js/leaflet.bundle.js); our map code uses 1.9 APIs
	// (map.panInside, the divIcon sizing contract), so "some Leaflet exists"
	// is not good enough — the lease has to be OUR build, and the vendor file
	// is the one whose behaviour the tests pin.
	var VENDOR_VERSION = '1.9.4';
	var ICON_IMAGES = VENDOR + 'leaflet/images/';

	var pending = null;      // in-flight or resolved lease
	var scripts = Object.create(null); // url -> resolved promise

	// A Leaflet build we can drive. Anything less (undefined, a stub left by a
	// failed load, another library that grabbed the name) must not reach the
	// plugin, which would throw halfway through and leave nothing behind.
	function isLeaflet(L) {
		return !!(L && typeof L === 'object'
			&& L.FeatureGroup && L.Marker && typeof L.map === 'function'
			&& typeof L.divIcon === 'function');
	}

	function loadScript(url) {
		if (scripts[url]) return scripts[url];
		scripts[url] = new Promise(function (resolve, reject) {
			var doc = global.document;
			if (!doc || !doc.createElement) {
				reject(new Error('SIRAJ: no document to load ' + url));
				return;
			}
			var tag = doc.createElement('script');
			tag.type = 'text/javascript';
			tag.src = url;
			tag.async = false;            // keep the document order we impose
			tag.setAttribute('data-siraj-asset', url);
			tag.onload = function () { resolve(url); };
			tag.onerror = function () {
				// Leave no half-loaded tag behind: the next ensure() retries.
				if (tag.parentNode) tag.parentNode.removeChild(tag);
				delete scripts[url];
				reject(new Error('SIRAJ: failed to load ' + url));
			};
			(doc.head || doc.body || doc.documentElement).appendChild(tag);
		});
		return scripts[url];
	}

	// A stub can occupy `window.L` (failed load, another library, `L = {}`).
	// Leaflet 1.9.4 keeps its exports on `window.leaflet`, so adopt that when
	// it is a real build; otherwise drop the stub so the vendor file wins.
	function repairGlobal() {
		var g = global;
		if (isLeaflet(g.L)) return g.L;
		if (isLeaflet(g.leaflet)) {
			g.L = g.leaflet;
			return g.L;
		}
		if (g.L && !isLeaflet(g.L)) {
			try { delete g.L; } catch (_) { g.L = undefined; }
		}
		return null;
	}

	function isVendorBuild(L) {
		return isLeaflet(L) && String(L.version || '') === VENDOR_VERSION;
	}

	// Leaflet's default marker is an <img>. If its URLs are not set, the image
	// gets an empty src (and desk's own build points at /app/images/... which
	// 404s). Any marker that does not pass an explicit icon therefore needs
	// real URLs — including markers created after we swapped window.L, which
	// is why this runs on the leased build, not on whatever was there before.
	function pinDefaultIconPaths(L) {
		try {
			if (!L || !L.Icon || !L.Icon.Default || !L.Icon.Default.mergeOptions) return;
			L.Icon.Default.mergeOptions({
				iconUrl: ICON_IMAGES + 'marker-icon.png',
				iconRetinaUrl: ICON_IMAGES + 'marker-icon-2x.png',
				shadowUrl: ICON_IMAGES + 'marker-shadow.png',
			});
		} catch (_) { /* icon defaults are an enhancement */ }
	}

	function lease() {
		if (pending) {
			// Re-pin on every ensure(): Frappe's own Leaflet (or another
			// page's build) may replace window.L after the first lease,
			// and the vendored plugin resolves the *global* L at call
			// time (live console: "L.MarkerClusterGroup is not a
			// constructor").
			return pending.then(function (result) {
				if (result && result.leaflet && global.L !== result.leaflet) {
					global.L = result.leaflet;
				}
				return result;
			});
		}
		pending = (function () {
			var L = repairGlobal();
			// Wrong build in the global (desk's 1.2.0): vendor ours instead.
			if (L && !isVendorBuild(L)) L = null;
			var chain = Promise.resolve();
			if (!L) {
				chain = chain.then(function () { return loadScript(LEAFLET_JS); })
					.then(function () {
						L = repairGlobal();
						if (!L) throw new Error('SIRAJ: Leaflet loaded but window.L is not a Leaflet build');
						if (!isVendorBuild(L)) {
							throw new Error('SIRAJ: Leaflet ' + VENDOR_VERSION + ' expected, got '
								+ (L.version || 'unknown'));
						}
					});
			}
			return chain.then(function () {
				// The plugin writes L.markerClusterGroup onto the *global* it
				// sees. Pin window.L to the leased build first so both agree.
				if (global.L !== L) global.L = L;
				if (typeof L.markerClusterGroup === 'function') return L;
				return loadScript(CLUSTER_JS).then(function () { return L; });
			}).then(function (leaflet) {
				// Keep the global pinned to this build even if something
				// swapped window.L while the plugin was loading.
				if (global.L !== leaflet) global.L = leaflet;
				pinDefaultIconPaths(leaflet);
				var cluster = typeof leaflet.markerClusterGroup === 'function';
				if (cluster) {
					// The vendored factory does `new L.MarkerClusterGroup`
					// against the *global* L at call time; rebind it over
					// this leased build so a later window.L swap cannot
					// make it throw.
					leaflet.markerClusterGroup = function (options) {
						return new leaflet.MarkerClusterGroup(options);
					};
				} else {
					// Not fatal: the caller renders unclustered pins.
					console.warn('[SIRAJ] marker clustering unavailable — '
						+ 'leaflet.markercluster did not register L.markerClusterGroup');
				}
				return { leaflet: leaflet, cluster: cluster, version: leaflet.version || '' };
			});
		})();
		// A failed lease must not poison the session: the next attempt retries.
		pending.catch(function () { pending = null; });
		return pending;
	}

	global.SirajLeaflet = {
		ensure: lease,
		isLeaflet: isLeaflet,
		diagnostics: function () {
			var L = global.L;
			return {
				hasGlobal: !!L,
				isLeaflet: isLeaflet(L),
				isVendorBuild: isVendorBuild(L),
				expectedVersion: VENDOR_VERSION,
				version: (L && L.version) || '',
				cluster: !!(L && typeof L.markerClusterGroup === 'function'),
				leafletGlobalAlso: isLeaflet(global.leaflet),
				vendor: { leaflet: LEAFLET_JS, cluster: CLUSTER_JS },
			};
		},
		reset: function () { pending = null; scripts = Object.create(null); },
	};
})(typeof window !== 'undefined' ? window : this);
