"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const handlers = {};
const buttons = new Map();
const messages = [];
const calls = [];
const confirms = [];
const timers = [];
const frappe = {
	user_roles: ["SIRAJ Administrator"],
	utils: {
		escape_html(value) {
			return String(value)
				.replaceAll("&", "&amp;")
				.replaceAll("<", "&lt;")
				.replaceAll(">", "&gt;")
				.replaceAll('"', "&quot;")
				.replaceAll("'", "&#39;");
		},
	},
	ui: { form: { on(_doctype, methods) { Object.assign(handlers, methods); } } },
	call(options) {
		calls.push(options);
		if (options.method.endsWith("refresh_status")) {
			options.callback({
				message: {
					status: '<img src=x onerror="alert(1)">',
					file_count: '<script>alert(2)</script>',
					available_scales: ['<svg onload="alert(3)">'],
					zip_ready: true,
				},
			});
		} else if (options.method.endsWith("run_provision")) {
			options.callback({ message: { queued: true, status: "Provisioning" } });
		} else if (options.method.endsWith("get_provision_status")) {
			options.callback({ message: { status: "Provisioning" } });
		}
	},
	msgprint(...args) { messages.push(args); },
	confirm(message, callback) {
		confirms.push(message);
		callback();
	},
};

const context = {
	frappe,
	__: value => value,
	window: { setTimeout(callback, delay) { timers.push({ callback, delay }); } },
};
vm.runInNewContext(
	fs.readFileSync("siraj_research/public/js/natural_earth_vector_pack.js", "utf8"),
	context,
);

const frm = {
	doc: { name: "PACK-1", source: '<img src=x onerror="alert(4)">', scale_110m: 1 },
	is_new: () => false,
	add_custom_button(label, callback) { buttons.set(label, callback); },
	reload_doc() {},
	set_value() {},
};
handlers.refresh(frm);

buttons.get("Refresh status")();
const statusHtml = messages.at(-1)[0];
assert(!statusHtml.includes("<img"));
assert(!statusHtml.includes("<script"));
assert(!statusHtml.includes("<svg"));
assert(statusHtml.includes("&lt;img"));
assert(statusHtml.includes("&lt;script"));
assert(statusHtml.includes("&lt;svg"));

buttons.get("Provision pack")();
assert.equal(confirms.length, 1);
assert(!confirms[0].includes("<img"));
assert(confirms[0].includes("&lt;img"));
assert(calls.some(call => call.method.endsWith("run_provision")));
assert(calls.some(call => call.method.endsWith("get_provision_status")));
assert.equal(timers.length, 1);
assert.equal(timers[0].delay, 60000);

let scheduled = timers.splice(0);
let scheduledPolls = 0;
while (scheduled.length) {
	const timer = scheduled.shift();
	assert.equal(timer.delay, 60000);
	timer.callback();
	scheduledPolls += 1;
	scheduled.push(...timers.splice(0));
}
assert.equal(scheduledPolls, 360);
assert.equal(
	calls.filter(call => call.method.endsWith("get_provision_status")).length,
	361,
);
assert.equal(messages.at(-1)[0], "Provisioning is still running. Use Refresh status to check it later.");

console.log("Natural Earth Vector Pack form: escaped HTML and polls through the six-hour worker limit");
