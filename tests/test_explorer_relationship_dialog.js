// A-33 regression: the Explorer "Add relationship" dialog must open with
// Data Group already filled. FieldGroup applies df.default ASYNCHRONOUSLY
// (set_values(defaults).then(...) resolves in a microtask after the Dialog
// constructor returns) and the prefilled subject is read-only, so its
// 'change' event never fires — a synchronous subject check right after
// construction always sees '' and the sync never ran (reported live:
// blank required Data Group, "Missing Values Required" on save).
const { JSDOM } = require('jsdom');
const fs = require('fs');
const assert = require('assert');
const root = require('path').resolve(__dirname, '..') + '/';
const dom = new JSDOM('<div id="host"></div>', { runScripts: 'dangerously', url: 'http://site.test/app/siraj-explorer' });
const w = dom.window;
const $ = require('jquery')(w);
w.$ = $;
w.__ = (s, args) => (args ? s.replace(/\{(\d+)\}/g, (_, i) => args[i]) : s);

let lastDialog = null;
const subjectGroups = { 'PER-0027': 'GH', 'PER-0099': 'OTHER' };

class FakeControl {
  constructor(df) { this.df = df; this._v = ''; this.$input = $('<input>'); }
  get_value() { return this._v; }
  set_value(v) { this._v = v == null ? '' : String(v); return Promise.resolve(); }
  refresh() {}
}

// Mimic frappe.ui.Dialog extends FieldGroup exactly where it matters:
// df.default is applied asynchronously AFTER the constructor returns.
class FakeDialog {
  constructor(opts) {
    this.opts = opts;
    this.fields_dict = {};
    for (const f of opts.fields) this.fields_dict[f.fieldname] = new FakeControl(f);
    const defaults = {};
    for (const f of opts.fields) {
      if (f.default !== undefined && f.default !== null) defaults[f.fieldname] = f.default;
    }
    // FieldGroup.make(): this.set_values(defaults).then(...) — microtask.
    Promise.resolve().then(() => {
      for (const k in defaults) {
        if (this.fields_dict[k]) this.fields_dict[k]._v = String(defaults[k]);
      }
    });
    lastDialog = this;
  }
  get_value(k) { const f = this.fields_dict[k]; return f ? f.get_value() : null; }
  set_value(k, v) { const f = this.fields_dict[k]; return f ? f.set_value(v) : Promise.resolve(); }
  get_field(k) { return this.fields_dict[k] || null; }
  show() { this.shown = true; }
  hide() {}
}

w.frappe = {
  pages: { 'siraj-explorer': {} },
  ui: { Dialog: FakeDialog, make_app_page: ({ parent }) => ({ main: $(parent) }) },
  boot: { siraj_default_data_group: 'GH' },
  db: { get_value: async (dt, nm) => ({ message: { data_group: subjectGroups[nm] || '' } }) },
  call: async () => ({}),
  model: { get_new_doc: (dt) => ({ doctype: dt }) },
  msgprint: () => {},
  show_alert: () => {},
};

const src = fs.readFileSync(root + 'siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.js', 'utf8');
w.eval(src + '\nwindow.__SirajExplorer = SirajExplorer;');
const openDialog = w.__SirajExplorer.prototype.openAddRelationshipDialog;
const wait = (ms = 20) => new Promise((r) => setTimeout(r, ms));

(async () => {
  // Case 1 — the reported bug: prefilled (read-only) subject, group GH.
  openDialog({ doctype: 'Person', name: 'PER-0027' }, null, {});
  await wait();
  assert(lastDialog, 'dialog was built');
  assert.strictEqual(lastDialog.shown, true, 'dialog shown');
  assert.strictEqual(
    lastDialog.get_value('data_group'), 'GH',
    'Data Group prefilled for a subject that has a group'
  );

  // Case 2 — HD-4: the subject's OWN group must win over the boot default.
  openDialog({ doctype: 'Person', name: 'PER-0099' }, null, {});
  await wait();
  assert.strictEqual(
    lastDialog.get_value('data_group'), 'OTHER',
    "subject's own Data Group wins over the boot default"
  );

  // Case 3 — group-less subject falls back to the fixed default (A-30/A-32).
  openDialog({ doctype: 'Person', name: 'PER-4044' }, null, {});
  await wait();
  assert.strictEqual(
    lastDialog.get_value('data_group'), 'GH',
    'boot default fills a group-less subject'
  );

  // Case 4 — FieldGroup.get_values() must include the read-only value so
  // the required-field validation and the insert payload both see it.
  const vals = {};
  for (const k in lastDialog.fields_dict) {
    const v = lastDialog.fields_dict[k].get_value();
    if (v) vals[k] = v;
  }
  assert.strictEqual(vals.data_group, 'GH', 'read-only Data Group included in dialog values');

  console.log('Explorer relationship dialog: all assertions passed');
})().catch((e) => { console.error(e); process.exit(1); });
