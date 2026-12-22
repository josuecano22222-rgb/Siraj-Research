// Frappe's own maps (list Map view, Geolocation fields) take their tiles from the bench.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const { JSDOM } = require('jsdom');

/** The parts of Frappe 16 that siraj-compat.js changes: utils.js and map_view.js. */
function page(layers) {
	const dom = new JSDOM('<!doctype html><body><div id="map"></div></body>', { runScripts: 'outside-only' });
	const w = dom.window;
	w.$ = w.jQuery = require('jquery')(w);
	w.setInterval = () => 0;
	w.console = { warn() {}, info() {}, error() {} };
	const outside = path => ({ url: `https://tile.example/${path}`, options: { attribution: 'x' } });
	w.frappe = {
		boot: { siraj_map_layers: layers }, router: { on() {} }, get_route: () => ['List', 'Place', 'Map'],
		utils: {
			map_defaults: {
				center: [19.08, 72.8961], zoom: 13,
				tiles: {
					default_tile: outside('osm'), satellite_tile: outside('esri'),
					labels_tail: outside('stadia'), terrain_lines_tail: outside('stadia'),
				},
			},
		},
		views: {
			MapView: class {
				doctype = 'Place';
				setup_view() { return Promise.resolve().then(() => this.setup_map()); }
				setup_map() {
					this.map = w.L.map('map').setView([0, 0], 1);
					this.streetLayer = w.L.tileLayer(w.frappe.utils.map_defaults.tiles.default_tile.url).addTo(this.map);
					this.bind_leaflet_layers_control();
				}
				bind_leaflet_layers_control() { this.stock = true; }
				render_map_data(points) {
					this.markerLayer = w.L.featureGroup();
					points.forEach(point => this.markerLayer.addLayer(w.L.geoJSON({ type: 'Point', coordinates: point })));
					this.markerLayer.addTo(this.map);
				}
			},
		},
	};
	w.sirajIcons = { pin: doctype => `<i>${doctype}</i>` };
	w.eval(fs.readFileSync('siraj_research/public/vendor/leaflet/leaflet.js', 'utf8'));
	const attached = [];
	w.SirajBasemap = {
		tileUrl: name => `/api/method/siraj_research.tile_cache.tile?layer=${name}`,
		attach: map => { attached.push(map); return { control: () => w.L.control() }; },
	};
	const control = w.L.Control.prototype;
	control.onAdd = () => w.document.createElement('div');
	w.eval(fs.readFileSync('siraj_research/public/js/siraj-compat.js', 'utf8'));
	return { w, attached };
}

test('no tile address leads out of the bench, whatever the site offers', () => {
	for (const layers of [['standard', 'aerial', 'hybrid', 'local'], ['local'], undefined]) {
		const { w } = page(layers);
		const { default_tile, ...others } = w.frappe.utils.map_defaults.tiles;
		const urls = [default_tile, others.satellite_tile, others.labels_tail, others.terrain_lines_tail].map(t => t.url);
		assert.ok(urls.every(url => /^(\/api\/method\/siraj_research\.|data:)/.test(url)), String(urls));
		assert.match(default_tile.url, new RegExp(`layer=${layers ? layers[0] : 'local'}$`));
	}
});

test('the list Map view shows the shared map and the pins of its DocType', async () => {
	const { w, attached } = page(['standard', 'local']);
	const view = new w.frappe.views.MapView();
	await view.setup_view();
	assert.deepEqual(attached, [view.map], 'patched where the map really exists: setup_view only promises it');
	assert.equal(view.map.hasLayer(view.streetLayer), false);
	assert.equal(view.stock, undefined, 'one switcher, not two');
	view.render_map_data([[44, 33], [45, 34]]);
	assert.equal(w.document.querySelectorAll('.sx-pin-wrapper i').length, 2);
	assert.equal(w.document.querySelectorAll('img.leaflet-marker-icon').length, 0);
});
