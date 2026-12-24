#!/usr/bin/env node
// Pins defects triaged from a live Bench console (build
// 2026-12-15.v2.12.1):
//   1. Explorer relationship save — the dialog omitted `data_group`, so the
//      server correctly rejected every insert (HD-4 blank-source rule) and
//      the catch printed "[object Object]" by stringifying the jqXHR.
//   2. The vendored markercluster factory resolved the *global* L at call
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

// --- 2) loader rebinds the factory over the leased build and re-pins ---
check(loader.includes("return new leaflet.MarkerClusterGroup(options);"),
	"factory rebound to close over the leased build");
check(loader.includes("global.L !== result.leaflet"),
	"repeat ensure() re-pins window.L");
check(loader.includes("if (global.L !== leaflet) global.L = leaflet;"),
	"lease chain re-pins after the plugin load");

// --- 3) A-28: raw-object error text (explorer geography) ---
check(!explorer.includes("|| String(err)"),
	"explorer geography catch uses the safe error-text helper");

if (failures) {
	console.error(failures + " failure(s)");
	process.exit(1);
}
console.log("All live-console fix pins passed.");
