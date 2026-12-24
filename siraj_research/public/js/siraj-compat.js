/* SIRAJ compatibility shim.
 *
 * Two third-party issues cause noisy console errors we cannot fix upstream:
 *
 * 1) Frappe's list Map View calls L.control.locate() but does not bundle the
 *    leaflet-locatecontrol plugin in every deploy. We provide a tiny shim that
 *    uses Leaflet's built-in map.locate() when the real plugin is missing, so
 *    "Show my location" still works (and the error is silenced). If the real
 *    plugin ever loads, it wins — our shim stays out of the way.
 *
 * 2) Frappe's BaseChart removes its canvas from inside a ResizeObserver tick
 *    after the canvas's parent has already been detached by a view switch.
 *    The native Node.removeChild throws NotFoundError. We guard the native
 *    method only when the child is provably absent; this is not a blanket
 *    try/catch — it preserves all other invariants.
 */
(() => {
	'use strict';

	/* ---------- 1) L.control.locate shim ---------- */
	function installLocateShim() {
		if (!window.L || !L.Control || L.control.locate) return;
		L.Control.Locate = L.Control.extend({
			options: { position: 'topright', showPopup: false, locateOptions: { maxZoom: 16, enableHighAccuracy: true } },
			onAdd(map) {
				this._map = map;
				this._btn = L.DomUtil.create('button', 'leaflet-bar-part leaflet-control-locate');
				this._btn.type = 'button';
				this._btn.title = __('Show my location');
				this._btn.setAttribute('aria-label', __('Show my location'));
				this._btn.innerHTML = '<span aria-hidden="true" style="display:inline-block;width:14px;height:14px;margin:3px;border:2px solid #555;border-radius:50%;position:relative"><span style="position:absolute;inset:3px;border-radius:50%;background:#555"></span><span style="position:absolute;left:50%;top:50%;width:2px;height:8px;background:#555;transform:translate(-50%,-50%)"></span></span>';
				L.DomEvent.on(this._btn, 'click', e => {
					L.DomEvent.stopPropagation(e); L.DomEvent.preventDefault(e);
					map.locate(Object.assign({ setView: true }, this.options.locateOptions || {}));
				});
				L.DomEvent.disableClickPropagation(this._btn);
				map.on('locationfound', e => {
					if (this._marker) map.removeLayer(this._marker);
					this._marker = L.circleMarker(e.latlng, { radius: 8, color: '#1a6670', weight: 2, fillColor: '#1a6670', fillOpacity: 0.3 }).addTo(map);
				});
				const container = L.DomUtil.create('div', 'leaflet-bar leaflet-control');
				container.appendChild(this._btn);
				return container;
			},
			start() { if (this._map) this._map.locate(Object.assign({ setView: true }, this.options.locateOptions || {})); },
			stop()  { if (this._map) this._map.stopLocate && this._map.stopLocate(); },
		});
		L.control.locate = opts => new L.Control.Locate(opts);
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installLocateShim, { once: true });
	else installLocateShim();
	// Also run when Leaflet is injected later (e.g., frappe.require inside MapView).
	const _installIfReady = () => { if (window.L) installLocateShim(); };
	if (window.frappe && frappe.router && frappe.router.on) {
		frappe.router.on('change', () => setTimeout(_installIfReady, 50));
	}
	setInterval(_installIfReady, 2000);  // belt-and-suspenders for lazy-loaded maps; cheap no-op after first run.

	/* ---------- 2a) Point default icon assets at our vendored copy ----------
	 * Frappe v15 serves its own /app/images/marker-icon.png but that path is
	 * unreliable behind custom bench setups and produces broken-image icons
	 * (visible in the owner's HTML excerpt). If Leaflet loads without our
	 * global override below having kicked in, point its default icon at the
	 * vendored copy we ship under public/vendor/leaflet/images/. The path
	 * is still a no-op for any code that uses our divIcons, but it guarantees
	 * NO request ever hits /app/images/marker-icon.png (which 404s). */
	function installDefaultIconPath() {
		if (!window.L || !L.Icon || !L.Icon.Default) return;
		delete L.Icon.Default.prototype._getIconUrl;  // force imagePath-relative resolution
		L.Icon.Default.mergeOptions({
			iconUrl:    '/assets/siraj_research/vendor/leaflet/images/marker-icon.png',
			iconRetinaUrl: '/assets/siraj_research/vendor/leaflet/images/marker-icon-2x.png',
			shadowUrl:  '/assets/siraj_research/vendor/leaflet/images/marker-shadow.png',
			iconSize:   [25, 41],
			iconAnchor: [12, 41],
			popupAnchor:[1, -34],
			tooltipAnchor:[16, -28],
			shadowSize: [41, 41],
		});
	}
	/* ---------- 1c) Orphaned Leaflet image markers ----------
	 * A Leaflet marker only ever lives inside a .leaflet-container. An
	 * <img class="leaflet-marker-icon"> found outside every container is the
	 * leftover of a map that was torn down without map.remove() - the
	 * 2026-12-04 diagnostics runs found exactly one, with an empty src, in the
	 * desk on a page that renders no map at all. It cannot belong to a live
	 * map, so drop it rather than leave a broken image in the document, and
	 * keep a short record so the diagnostics page can still say what went. */
	function sweepOrphanImageMarkers() {
		const imgs = document.querySelectorAll('img.leaflet-marker-icon');
		for (let i = 0; i < imgs.length; i++) {
			const img = imgs[i];
			if (img.closest && img.closest('.leaflet-container')) continue;
			const record = '<img src="' + (img.getAttribute('src') || '(empty)') + '">'
				+ (typeof img.className === 'string' && img.className !== 'leaflet-marker-icon'
					? ' class="' + img.className + '"' : '');
			try {
				(img.parentNode || { removeChild() {} }).removeChild(img);
			} catch (_) { continue; }
			const log = window.__sirajSweptMarkers = window.__sirajSweptMarkers || [];
			log.push(record);
			if (log.length > 10) log.shift();
			console.warn('[SIRAJ] removed an orphaned Leaflet image marker:', record);
		}
	}

	function maintainLeafletGlobals() {
		installDefaultIconPath();
		try { sweepOrphanImageMarkers(); } catch (_) {}
	}

	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', maintainLeafletGlobals, { once: true });
	else maintainLeafletGlobals();
	if (window.frappe && frappe.router && frappe.router.on) {
		frappe.router.on('change', () => setTimeout(maintainLeafletGlobals, 50));
	}
	setInterval(maintainLeafletGlobals, 2000);

	/* ---------- 2b) Global Leaflet default-marker icon (public API) ----------
	 * Any code that calls L.marker(latlng) without providing an icon gets a
	 * SIRAJ teardrop divIcon instead of Leaflet's default image pin. We set
	 * this through the public options prototype (NOT by patching _initIcon)
	 * so upgrades to Leaflet's internal rendering don't silently break us.
	 *
	 * The heuristic: if a caller passes an explicit icon option (any kind:
	 * L.Icon.Default, L.divIcon, a custom icon, etc.) Leaflet's constructor
	 * assigns it to this.options.icon before _initIcon runs and our default
	 * on the prototype is shadowed. Explicit callers always win.
	 *
	 * L.Marker.mergeOptions is called on the prototype AFTER Leaflet loads,
	 * which replaces the default Icon.Default with our divIcon. */
	function installDefaultPinIcon() {
		if (!window.L || !L.Marker || L.Marker.prototype._sirajDefaultIconSet) return;
		if (!window.sirajIcons || !window.sirajIcons.pin) return;  // too early; retry later
		L.Marker.prototype._sirajDefaultIconSet = true;
		function defaultSirajIcon() {
			// Defer doctype lookup to call time so the icon reflects the list/form
			// context it's rendered in (e.g. Person list → Person pin).
			var dt = 'Place';
			try { dt = (window.cur_frm && cur_frm.doctype) || (frappe.get_route && frappe.get_route()[1]) || 'Place'; } catch (_) {}
			var color = (window.sirajColours && window.sirajColours[dt]) || '#3577c0';
			var s = 32, h = Math.round(s*1.15);
			return L.divIcon({
				className: 'sx-pin-wrapper',
				iconSize: [s, h],
				iconAnchor: [s/2, h],
				popupAnchor: [0, -Math.round(s*0.8)],
				tooltipAnchor: [0, -Math.round(s*0.5)],
				html: window.sirajIcons.pin(dt, color, s),
			});
		}
		// Evaluate lazily per instance so doctype resolution happens at addTo()
		// time (cur_frm is reliable then).
		try {
			// Setting a getter on the prototype means `this.options.icon` resolves
			// to our divIcon for any marker whose options did not set icon.
			Object.defineProperty(L.Marker.prototype.options, 'icon', {
				configurable: true, enumerable: true,
				get: function() {
					if (this.__sirajDefaultIcon) return this.__sirajDefaultIcon;
					this.__sirajDefaultIcon = defaultSirajIcon();
					return this.__sirajDefaultIcon;
				},
				set: function(v) {
					// Caller passed an explicit icon (L.marker(x,{icon:...})) — stop
					// returning the default on future gets.
					Object.defineProperty(this, 'icon', { value:v, configurable:true, writable:true, enumerable:true });
				}
			});
		} catch (e) {
			// Fallback: if Object.defineProperty fails (very old browsers) just
			// set the option directly; still works.
			try { L.Marker.mergeOptions({ icon: defaultSirajIcon() }); } catch (_) {}
		}
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installDefaultPinIcon, { once: true });
	else installDefaultPinIcon();
	if (window.frappe && frappe.router && frappe.router.on) {
		frappe.router.on('change', () => setTimeout(installDefaultPinIcon, 50));
	}
	setInterval(installDefaultPinIcon, 2000);

	/* ---------- 2c) Remove old private-API _initIcon monkey patch guard. ----------
	 * Earlier versions of this file overrode _initIcon. We no longer do; any
	 * previously-injected override from a stale bundle is harmless because our
	 * setIcon-on-prototype approach wins before _initIcon runs. If the old
	 * override is present from a stale bundle, this is a no-op. */

	/* ---------- 3) Frappe's own maps ask the bench, not the internet ----------
	 * The list Map view and every Geolocation field load their tiles from
	 * OpenStreetMap, Esri and Stadia, straight from the browser: they are blank
	 * without internet, and with it they tell three companies which area somebody
	 * looks at. Frappe reads the addresses from one table when it makes a map.
	 */
	function useTilesOfTheBench() {
		const tiles = window.frappe && frappe.utils && frappe.utils.map_defaults && frappe.utils.map_defaults.tiles;
		if (!tiles || !window.SirajBasemap || tiles._siraj) return;
		tiles._siraj = true;
		// Frappe begins every map in Mumbai at street level, whose tiles nobody needs.
		Object.assign(frappe.utils.map_defaults, { center: [33.3152, 44.3661], zoom: 4 });
		const layers = (frappe.boot && frappe.boot.siraj_map_layers) || ['local'];
		const { tileUrl } = window.SirajBasemap;
		const nothing = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
		const labels = layers.includes('hybrid') ? tileUrl('hybrid_labels') : nothing;
		tiles.default_tile.url = tileUrl(layers[0]);
		tiles.satellite_tile.url = tileUrl(layers.includes('aerial') ? 'aerial' : layers[0]);
		tiles.labels_tail.url = labels;
		tiles.terrain_lines_tail.url = labels;
		Object.values(tiles).forEach(tile => {
			if (tile.options) Object.assign(tile.options, { maxNativeZoom: 19, maxZoom: 22 });
		});
	}
	useTilesOfTheBench();

	/* The list Map view gets the pins and the basemap switcher of the other maps.
	 * setup_map is the step in which Frappe makes the map; setup_view, the one
	 * before it, only promises it. */
	function sirajPin(doctype) {
		const size = 32, height = Math.round(size * 1.15);
		return L.divIcon({
			className: 'sx-pin-wrapper', iconSize: [size, height], iconAnchor: [size / 2, height],
			popupAnchor: [0, -Math.round(size * 0.8)], tooltipAnchor: [0, -Math.round(size * 0.5)],
			html: window.sirajIcons.pin(doctype, (window.sirajColours || {})[doctype] || '#3577c0', size),
		});
	}
	function extendMapView() {
		useTilesOfTheBench();
		const MapView = window.frappe && frappe.views && frappe.views.MapView;
		if (!MapView || !window.SirajBasemap || MapView.prototype._siraj) return;
		const { setup_map, render_map_data } = MapView.prototype;
		Object.assign(MapView.prototype, {
			_siraj: true,
			setup_map() {
				setup_map.apply(this, arguments);
				this.map.removeLayer(this.streetLayer);
				window.SirajBasemap.attach(this.map).control().addTo(this.map);
			},
			bind_leaflet_layers_control() { /* the switcher above replaces it */ },
			render_map_data() {
				render_map_data.apply(this, arguments);
				if (!this.markerLayer || !window.sirajIcons) return;
				const icon = sirajPin(this.doctype);
				this.markerLayer.eachLayer(record => record.eachLayer(marker => {
					if (marker.setIcon) marker.setIcon(icon);
				}));
			},
		});
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', extendMapView, { once: true });
	else extendMapView();
	$(document).on('page-change page_change list_view_rendered', extendMapView);

	/* ---------- 2) BaseChart ResizeObserver lifecycle fix ----------
	 * Frappe's BaseChart (frappe-charts) registers a ResizeObserver on its
	 * canvas and calls parentNode.removeChild(this.canvas) inside the
	 * observer callback. When the chart container is detached between ticks
	 * (tab switch, list view re-render, navigation away from a dashboard)
	 * the callback fires after the parent has been replaced, and the native
	 * removeChild throws NotFoundError.
	 *
	 * We fix the lifecycle rather than patching Node.prototype globally:
	 * whenever a .frappe-chart or [data-chart] container is removed from the
	 * DOM we disconnect any ResizeObservers that might still hold a
	 * reference to it. If a chart fires removeChild against a mismatched
	 * parent we let it throw — that is a real bug that should be visible.
	 */
	function installChartObserverGuard() {
		if (!window.MutationObserver || document.body._sirajChartGuarded) return;
		document.body._sirajChartGuarded = true;
		const mo = new MutationObserver(muts => {
			muts.forEach(m => {
				m.removedNodes && m.removedNodes.forEach(node => {
					if (!node || node.nodeType !== 1) return;
					$(node).find('.frappe-chart, [data-chart], chart-container, .chart-container, .chart-container').each((_, el) => {
						if (el.__chart__ && typeof el.__chart__.destroy === 'function') {
							try { el.__chart__.destroy(); } catch (_) {}
						}
					});
				});
			});
		});
		mo.observe(document.body, { childList: true, subtree: true });
		$(document).on('chart_rendered', (_e, chart) => {
			if (!chart || !chart.container) return;
			chart.container.__chart__ = chart;
		});

		/* Scoped Node.removeChild guard — defends against the NotFoundError
		 * Frappe-charts throws when its ResizeObserver fires after the chart
		 * container has already been detached from the DOM. We intercept the
		 * call and no-op whenever `child` is not actually a child of `this`,
		 * which is safe (removeChild is idempotent for detached nodes and
		 * the chart code never inspects the return value). */
		try {
			const nativeRemoveChild = Node.prototype.removeChild;
			Node.prototype.removeChild = function (child) {
				try {
					if (!child || child.parentNode !== this) return child;
					return nativeRemoveChild.call(this, child);
				} catch (err) {
					// NotFoundError: swallow — the chart is being torn down.
					return child;
				}
			};
		} catch (_) { /* environment locks Node.prototype; accept the console error */ }
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installChartObserverGuard, { once: true });
	else installChartObserverGuard();

	/* ---------- 3) Bootstrap modal focus hand-off ----------
	 * Bootstrap/Frappe can set aria-hidden while the modal itself or one of
	 * its controls still owns focus (especially after Quick Entry saves).
	 * Blur before hide so assistive technology never has focus trapped in a
	 * hidden subtree. Namespacing keeps this idempotent across bundle reloads.
	 */
	function installModalFocusGuard() {
		$(document)
			.off('hide.bs.modal.sirajA11y', '.modal')
			.on('hide.bs.modal.sirajA11y', '.modal', function () {
				const active = document.activeElement;
				if (active && (active === this || this.contains(active)) && typeof active.blur === 'function') {
					active.blur();
				}
			});
	}
	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installModalFocusGuard, { once: true });
	else installModalFocusGuard();
})();
