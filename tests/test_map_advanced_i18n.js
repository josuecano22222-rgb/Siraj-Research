#!/usr/bin/env node
// Pins A-29: the Explorer map overlays (siraj-map-advanced.js) and the
// Explorer palette/chart labels were English-only on an otherwise
// translated Desk — the same locale class as A-21..A-23.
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

const ma = fs.readFileSync(
	path.join(root, "siraj_research", "public", "js", "siraj-map-advanced.js"),
	"utf8");
const explorer = fs.readFileSync(
	path.join(root, "siraj_research", "siraj_research", "page", "siraj_explorer", "siraj_explorer.js"),
	"utf8");

// Translator shim: Desk exposes __ globally; pure node tests must not crash.
check(ma.includes("window.__ : (s => s)"),
	"map-advanced has a translator shim with an identity fallback");

// Stats dock chips
check(ma.includes("stat(__('Records')") && ma.includes("stat(__('Links')"),
	"stats chips are translated");
check(ma.includes("stat(__(lbl).split(' ')[0]"),
	"type labels are translated before being shortened");

// Multi-select bar
check(ma.includes("__('{0} selected', [c])"),
	"multi-select count uses the translated {0} selected msgid");
check(ma.includes("__('Zoom to selection')") && ma.includes("__('Export selection')"),
	"multi-select button titles are translated");

// Command palette chrome
check(ma.includes("__('Type a command or search…')"),
	"palette placeholder is translated");
check(ma.includes("__('No matching commands')"),
	"palette empty state is translated");
check(ma.includes("__('navigate')") && ma.includes("__('run')"),
	"palette footer segments are translated");

// Command lists
check(ma.includes("label:__('Toggle basemaps')"),
	"global palette commands are translated");
check(explorer.includes("label:__('Toggle clusters')")
	&& explorer.includes("label:__('Open records panel')"),
	"explorer palette commands are translated");
check(explorer.includes("label:__('Zoom in')"),
	"explorer palette no longer ships raw English labels");

// Chart legends
check(explorer.includes("label: __(k)") && explorer.includes("label: __(k).split(' ')[0]"),
	"donut/bar chart type labels are translated");

if (failures) {
	console.error(failures + " failure(s)");
	process.exit(1);
}
console.log("All map-advanced i18n pins passed.");
