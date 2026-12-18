#!/usr/bin/env node
// Pins the three defects triaged from a live Bench console (build
// 2026-12-15.v2.12.1):
//   1. Explorer relationship save — the dialog omitted `data_group`, so the
//      server correctly rejected every insert (HD-4 blank-source rule) and
//      the catch printed "[object Object]" by stringifying the jqXHR.
//   2. geo_package.current rebuilt polygons/places BEFORE the etag 304
//      check, so every poll paid the full pack cost (observed as a 504).
//   3. The vendored markercluster factory resolved the *global* L at call
//      time; a later window.L swap threw "L.MarkerClusterGroup is not a
//      constructor".
"use strict";
const fs = require("fs");
const path = require("path");
const root = path.resolve(__dirname, "..");
let failures = 0;
function check(ok, label) {
	if (ok) {
		console.log("PASS " + label);
	} else {
		failures += 1;
		console.error("FAIL " + label);
	}
}

const explorer = fs.readFileSync(
	path.join(root, "siraj_research", "siraj_research", "page", "siraj_explorer", "siraj_explorer.js"),
	"utf8");
const loader = fs.readFileSync(
	path.join(root, "siraj_research", "public", "js", "siraj-map", "siraj-leaflet-loader.js"),
	"utf8");
const geo = fs.readFileSync(
	path.join(root, "siraj_research", "api", "geo_package.py"),
	"utf8");

// --- 1) relationship dialog carries the group the server requires ---
check(explorer.includes("{ fieldname:'data_group'"),
	"relationship dialog exposes a data_group field");
check(explorer.includes("doc.data_group = vals.data_group || '';"),
	"insert doc carries the dialog's data_group");
check(explorer.includes("syncDataGroup"),
	"the group is derived from the subject before save");
check(!explorer.includes("Could not save: {0}', [e.message || String(e)]"),
	"save catch no longer interpolates raw objects");
check(!explorer.includes("String(e)"),
	"explorer has no String(e) interpolation left");
check(explorer.includes("function sirajErrText(e)"),
	"safe error-text helper exists");
check(explorer.includes("if (em) frappe.msgprint(__('Could not save"),
	"save toast only fires when there is real text");

// --- 2) geo_package answers 304 from the cheap etag before packing ---
const currentIdx = geo.indexOf("def current():");
const cheapCallIdx = geo.indexOf("_cheap_etag(cfg[", currentIdx);
const buildIdx = geo.indexOf("payload = build_package(cfg[", currentIdx);
check(geo.includes("def _cheap_etag("),
	"cheap etag helper exists");
check(currentIdx !== -1 && cheapCallIdx !== -1 && buildIdx !== -1 && cheapCallIdx < buildIdx,
	"current() checks the cheap etag before build_package");
check(geo.includes('return f"{dataset}:{version}.{PACKAGE_FORMAT}"'),
	"cheap etag mirrors build_package's formula");
check(geo.indexOf("def _cheap_etag(") < geo.indexOf('@frappe.whitelist(methods=["GET"])'),
	"cheap etag helper sits above the whitelist decorator");

// --- 3) loader rebinds the factory over the leased build and re-pins ---
check(loader.includes("return new leaflet.MarkerClusterGroup(options);"),
	"factory rebound to close over the leased build");
check(loader.includes("global.L !== result.leaflet"),
	"repeat ensure() re-pins window.L");
check(loader.includes("if (global.L !== leaflet) global.L = leaflet;"),
	"lease chain re-pins after the plugin load");

if (failures) {
	console.error(failures + " failure(s)");
	process.exit(1);
}
console.log("All live-console fix pins passed.");

// --- 4) A-28: raw-object error text (geo_settings + explorer geography) ---
// Re-read the two files; the assertions above cover the relationship save.
const geoSettings = fs.readFileSync(
	path.join(root, "siraj_research", "public", "js", "geo_settings.js"),
	"utf8");
check(!geoSettings.includes("String(err)"),
	"geo_settings no longer stringifies raw error objects");
check(geoSettings.includes("typeof err.message === 'string'"),
	"geo_settings only surfaces real message strings");
check(!explorer.includes("|| String(err)"),
	"explorer geography catch uses the safe error-text helper");
