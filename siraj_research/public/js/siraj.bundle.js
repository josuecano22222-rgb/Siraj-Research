/* SIRAJ bundle entry — loaded by Frappe esbuild at bench build time.
 *
 * Imports are in the exact order hooks.py used to emit <script> tags so
 * dependencies are satisfied. siraj-record-meta defines window.sirajIcons
 * that later files read at eval-time; siraj-compat must load before any
 * code that touches Leaflet.
 */
// Tree-view create/navigation controls; must load before any *_tree.js meta code.
import './siraj-tree-actions.js';
// Renders SIRAJ sidebar labels in the active locale (see the file's header).
import './siraj-nav-i18n.js';
import './siraj-record-meta.js';
import './siraj-country-visibility.js';
// Leaflet/marker-cluster lease: must exist before anything that touches L.
import './siraj-map/siraj-leaflet-loader.js';
import './siraj-map/siraj-map.js';
import './siraj-map/siraj-graph.js';
import './siraj-map/siraj-filters.js';
import './siraj-map-kit.js';
import './siraj-map-toolbar.js';
// Quiet requests to the bench, for everything that has a local alternative.
import './siraj-server.js';
import './siraj-basemap.js';
import './siraj-nevector.js';
import './siraj-map-advanced.js';
import './siraj-list-icons.js';
import './siraj-compat.js';
import './siraj-geopoint-core.js';
import './siraj-location-layout.js';
import './siraj-geopoint.js';
import './coordinate_map.js';
import './geography-action-i18n.js';
import './siraj-geo.js';
import './siraj-hierarchy.js';
import './siraj-cascade-core.js';
import './siraj-cascade.js';
import './siraj-link-filters.js';
import './siraj-list-order.js';
import './siraj-icons.js';
import './siraj-profile-fields.js';
// Floating onboarding checklist + guided field tour (config before component).
import './siraj-onboarding-config.js';
import './siraj-onboarding-panel.js';
