/* The map below the records: Explorer, coordinate maps of the forms, list Map view.
 *
 * The browser asks only the bench, never a map provider. It shows, from the bottom up:
 *   1. the outlines of the countries, which come with the page. The map is never
 *      empty, not even while the bench cannot be reached;
 *   2. tiles from tile_cache.tile. Where the bench has none and cannot get one, it
 *      sends a substitute, which has a width that no provider uses. The layer asks
 *      again for those as soon as the provider answers;
 *   3. names on the tiles that the bench has drawn itself. Only the browser can
 *      write them: the bench has no fonts for Arabic.
 * A notice says when, and why, the map is not the one that was asked for.
 *
 * SirajBasemap.attach(map) returns a controller with .mode, .set(mode),
 * .toolbarGroup(toolbar) and, for maps without a toolbar, .control().
 */
(() => {
	'use strict';

	const STORAGE_KEY = 'siraj.basemap.mode';
	const API = '/api/method/siraj_research.';
	const OUTLINES = '/assets/siraj_research/vendor/world-atlas/countries-110m.json';
	const TOPOJSON = '/assets/siraj_research/vendor/topojson/topojson-client.min.js';
	// Widths of the substitutes: local_map.SIZE, tile_cache.ENLARGED, transparent image.
	const DRAWN = 510;
	const SUBSTITUTES = [DRAWN, 508, 1];
	const LOCAL = 'local';
	// Seconds until the tries for a tile that the bench may have received meanwhile.
	const TRIES = [2, 6];

	// "Standard" is the layer that Geo Settings choose.
	const MODES = {
		standard: { label: () => __('Standard'), layer: layers => layers[0] },
		satellite: { label: () => __('Satellite'), layer: layers => layers.find(row => row.key === 'aerial') },
		hybrid: { label: () => __('Hybrid'), layer: layers => layers.find(row => row.key === 'hybrid') },
		offline: { label: () => __('Local map'), layer: layers => layers.find(row => row.key === LOCAL) },
		nevector: { label: () => __('Natural Earth Vector') },
	};

	const tileUrl = name => `${API}tile_cache.tile?layer=${name}&z={z}&x={x}&y={y}`;

	/** A layer of the bench. It fires "sirajtiles" when the kind of its tiles changes. */
	function tileLayer(name, options) {
		const layer = L.tileLayer(tileUrl(name), options);
		const substitutes = new Map(); // image -> { key, drawn, tries, url }
		let provider = { state: 'ready' }, timer = null;

		const plan = seconds => {
			clearTimeout(timer);
			timer = setTimeout(round, seconds * 1000);
		};
		const reload = (image, entry) => { image.src = `${entry.url}&try=${Date.now()}`; };
		/** Ask how the provider is, and for the missing tiles if there is hope. */
		async function round() {
			timer = null;
			const open = [...substitutes].filter(([, entry]) => entry.tries < TRIES.length);
			if (!open.length) return;
			try {
				provider = await window.SirajServer.ask('siraj_research.tile_cache.provider', { layer: name });
			} catch (_) {
				provider = {
					state: 'trying',
					text: __('This server does not answer. The map shows what the browser still has.'),
				};
			}
			if (!layer._map) return;
			layer.fire('sirajtiles');
			if (provider.state === 'ready') {
				const tries = Math.max(...open.map(([, entry]) => entry.tries)) + 1;
				open.forEach(([image, entry]) => { entry.tries += 1; reload(image, entry); });
				if (tries < TRIES.length) plan(TRIES[tries]);
			} else if (provider.state === 'trying') {
				reload(...open[0]); // one request is enough to find out
				plan(5);
			} else if (provider.state === 'paused') {
				substitutes.forEach(entry => { entry.tries = 0; });
				plan(Math.min(300, provider.retry_in) + Math.random());
			}
		}
		function note(image, coords, drawn) {
			const entry = substitutes.get(image) || { tries: 0, url: layer.getTileUrl(coords) };
			substitutes.set(image, { ...entry, drawn, key: `${coords.z}/${coords.x}/${coords.y}` });
			if (!timer && name !== LOCAL) plan(TRIES[0]);
			layer.fire('sirajtiles');
		}
		const reconnected = () => { if (substitutes.size && name !== LOCAL) plan(0); };
		layer.on('tileload', event => {
			if (SUBSTITUTES.includes(event.tile.naturalWidth)) {
				note(event.tile, event.coords, event.tile.naturalWidth === DRAWN);
			} else if (substitutes.delete(event.tile)) {
				layer.fire('sirajtiles');
			}
		});
		layer.on('tileerror', event => note(event.tile, event.coords, false));
		layer.on('tileunload', event => substitutes.delete(event.tile));
		layer.on('add', () => window.addEventListener('online', reconnected));
		layer.on('remove', () => {
			window.removeEventListener('online', reconnected);
			clearTimeout(timer);
			timer = null;
			substitutes.clear();
		});
		layer.sirajName = name;
		/** Why the map is not the one that was asked for. Empty if it is. */
		layer.sirajReason = () => (substitutes.size && provider.text) || '';
		layer.sirajDrawn = () => new Set([...substitutes.values()].filter(e => e.drawn).map(e => e.key));
		return layer;
	}

	let outlines = null;
	/** The countries as GeoJSON, loaded once for all maps of the page. */
	function countries() {
		outlines = outlines || (async () => {
			if (!window.topojson) await new Promise(done => frappe.require(TOPOJSON, done));
			const response = await fetch(OUTLINES);
			if (!response.ok) throw new Error(`HTTP ${response.status}`);
			const world = await response.json();
			return topojson.feature(world, world.objects.countries);
		})();
		outlines.catch(() => { outlines = null; });
		return outlines;
	}

	function addOutlines(map) {
		const pane = map.getPane('sirajLand') || map.createPane('sirajLand');
		pane.style.zIndex = 150; // below the tiles
		pane.style.pointerEvents = 'none';
		countries().then(land => {
			if (!map.getPane('sirajLand')) return; // the map was closed meanwhile
			L.geoJSON(land, {
				pane: 'sirajLand', interactive: false,
				style: { color: '#7d6b4f', weight: 1, fillColor: '#f4efe2', fillOpacity: 1 },
			}).addTo(map);
		}).catch(error => console.warn('[SIRAJ] outlines of the countries:', error.message));
	}

	/** Returns update(layer): write the names on the drawn tiles of the layer. */
	function createNames(map) {
		const pane = map.createPane('sirajNames');
		pane.style.zIndex = 450; // above areas and lines, below the markers
		pane.style.pointerEvents = 'none';
		const group = L.layerGroup().addTo(map);
		let timer = null, latest = 0;

		function write(rows, drawn, zoom) {
			const size = map.getSize(), taken = [];
			const arabic = (frappe.boot && frappe.boot.lang) === 'ar';
			group.clearLayers();
			for (const row of rows) {
				const name = (arabic && row.name_ar) || row.name_en || row.name_ar;
				if (!name) continue;
				const tile = map.project([row.lat, row.lon], zoom).divideBy(256).floor();
				const point = map.latLngToContainerPoint([row.lat, row.lon]);
				const half = name.length * 3.6 + 4;
				const box = [point.x - half, point.y - 9, point.x + half, point.y + 9];
				if (!drawn.has(`${zoom}/${tile.x}/${tile.y}`) || box[2] < 0 || box[3] < 0
					|| box[0] > size.x || box[1] > size.y
					|| taken.some(b => b[0] < box[2] && box[0] < b[2] && b[1] < box[3] && box[1] < b[3])) continue;
				taken.push(box);
				L.marker([row.lat, row.lon], {
					pane: 'sirajNames', interactive: false, keyboard: false,
					icon: L.divIcon({
						className: 'siraj-map-name', iconSize: [0, 0],
						html: `<span class="${row.level === undefined ? 'is-place' : `is-level-${Number(row.level)}`}">`
							+ `${frappe.utils.escape_html(name)}</span>`,
					}),
				}).addTo(group);
			}
		}
		return layer => {
			clearTimeout(timer);
			const number = ++latest;
			timer = setTimeout(async () => {
				const drawn = layer && layer._map ? layer.sirajDrawn() : new Set();
				if (!drawn.size) { group.clearLayers(); return; }
				const view = map.getBounds(), zoom = layer._tileZoom;
				try {
					const rows = await window.SirajServer.ask('siraj_research.local_map.labels', {
						west: view.getWest(), south: view.getSouth(), east: view.getEast(), north: view.getNorth(), zoom,
					});
					if (number === latest && layer._map) write(rows || [], drawn, zoom);
				} catch (_) { /* a map without names is still a map */ }
			}, 300);
		};
	}

	function loadMode() {
		try {
			const mode = localStorage.getItem(STORAGE_KEY);
			return Object.hasOwn(MODES, mode) ? mode : 'standard';
		} catch (_) { return 'standard'; }
	}

	function attach(map, opts) {
		const { onChange = () => {} } = opts || {};
		const notice = L.DomUtil.create('div', 'siraj-map-notice', map.getContainer());
		notice.setAttribute('role', 'status');
		notice.hidden = true;
		const updateNames = createNames(map);
		const buttons = new Map();
		let mode = loadMode(), layers = [], shown = [], neVector = null, timer = null, closed = false;
		let credit = '';

		const say = text => { notice.textContent = notice.title = text; notice.hidden = !text; };
		const available = key => key === 'nevector' || !!MODES[key].layer(layers);
		const current = () => (!layers.length || available(mode) ? mode : 'standard');

		function describe() {
			const [main] = shown;
			const reason = main ? main.sirajReason() : '';
			const drawn = main && main.sirajName !== LOCAL && main.sirajDrawn().size;
			say(reason && `${__('Local map')}. ${reason}`);
			// The drawn tiles come from other sources than the layer they stand in for.
			const source = drawn ? MODES.offline.layer(layers).attribution : '';
			if (source !== credit && map.attributionControl) {
				if (credit) map.attributionControl.removeAttribution(credit);
				if (source) map.attributionControl.addAttribution(source);
				credit = source;
			}
			updateNames(main);
		}
		function markButtons() {
			buttons.forEach((button, key) => {
				const layer = MODES[key].layer && MODES[key].layer(layers);
				button.title = (layer && layer.label) || MODES[key].label();
				button.hidden = layers.length > 0 && !available(key);
				button.classList.toggle('is-active', key === current());
				button.setAttribute('aria-pressed', key === current() ? 'true' : 'false');
			});
		}
		function show() {
			shown.forEach(layer => map.removeLayer(layer));
			shown = [];
			if (current() === 'nevector') {
				if (neVector) neVector.setVisible(true);
				else if (window.SirajNeVector) {
					window.SirajNeVector.attach(map, { engine: 'leaflet' }).then(built => {
						neVector = built;
						neVector.setVisible(current() === 'nevector');
					}).catch(error => console.warn('[SIRAJ] Natural Earth Vector:', error.message));
				}
			} else {
				if (neVector) neVector.setVisible(false);
				const choice = layers.length && MODES[current()].layer(layers);
				if (choice) {
					const options = {
						minZoom: choice.minZoom, maxNativeZoom: choice.maxZoom, maxZoom: 22,
						attribution: choice.attribution,
					};
					shown = [tileLayer(choice.key, options)];
					if (choice.overlay) shown.push(tileLayer(`${choice.key}_labels`, { ...options, pane: 'overlayPane' }));
					shown[0].on('sirajtiles', describe);
					shown.forEach(layer => layer.addTo(map));
				}
			}
			markButtons();
			describe();
		}
		async function load() {
			try {
				({ layers } = await window.SirajServer.ask('siraj_research.tile_cache.active_layer'));
			} catch (_) {
				if (closed) return;
				say(__('This server does not answer. Only the outlines of the countries are shown.'));
				timer = setTimeout(load, 15000);
				return;
			}
			if (!closed) show();
		}

		const controller = {
			get mode() { return mode; },
			set(next) {
				if (!Object.hasOwn(MODES, next)) return;
				mode = next;
				try { localStorage.setItem(STORAGE_KEY, next); } catch (_) { /* private window */ }
				show();
				onChange(next, MODES[next]);
			},
			/** Add the choice to a toolbar of siraj-map-toolbar.js. */
			toolbarGroup(toolbar) {
				const group = toolbar.group(__('Basemap'));
				Object.entries(MODES).forEach(([key, spec]) => {
					group.add({
						icon: `basemap_${key}`, label: spec.label(), key: `basemap_${key}`,
						mode: 'toggle', active: key === mode, action: () => controller.set(key),
					});
					const button = toolbar._buttons && toolbar._buttons.get(`basemap_${key}`);
					if (button) buttons.set(key, button);
				});
				markButtons();
			},
			/** The choice as a Leaflet control. */
			control() {
				const control = L.control({ position: 'topright' });
				control.onAdd = () => {
					const box = L.DomUtil.create('div', 'leaflet-bar sx-listview-basemap');
					L.DomEvent.disableClickPropagation(box);
					Object.entries(MODES).forEach(([key, spec]) => {
						const button = L.DomUtil.create('button', '', box);
						button.type = 'button';
						button.textContent = spec.label();
						button.setAttribute('data-basemap', key);
						button.addEventListener('click', event => { event.preventDefault(); controller.set(key); });
						buttons.set(key, button);
					});
					markButtons();
					return box;
				};
				return control;
			},
		};
		map.on('moveend', () => updateNames(shown[0]));
		map.on('unload', () => { closed = true; clearTimeout(timer); });
		addOutlines(map);
		load();
		return controller;
	}

	window.SirajBasemap = { attach, tileLayer, tileUrl, MODES };
})();
