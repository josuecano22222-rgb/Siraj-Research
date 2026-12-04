// SIRAJ sidebar labels are localised at render time through the desk catalogue.
//
// The shipped `Sidebar` record is English (one language per source), the Arabic
// lives in `translations/ar.csv`, and `siraj-nav-i18n.js` translates the rows the
// sidebar is about to draw. These checks pin the three properties that matter:
// the rendered rows are translated, the boot payload (which the sidebar editor
// derives row identity from) is not touched, and repeating it is harmless.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = path.resolve(__dirname, '..');
const shim = path.join(root, 'siraj_research/public/js/siraj-nav-i18n.js');
const sidebar_json = JSON.parse(
    fs.readFileSync(path.join(root, 'siraj_research/siraj_research/sidebar/siraj_research/siraj_research.json'), 'utf8')
);
const ar_csv = fs.readFileSync(path.join(root, 'siraj_research/translations/ar.csv'), 'utf8');

const catalogue = {};
for (const line of ar_csv.split('\n')) {
    if (!line) continue;
    const comma = line.indexOf(',');
    if (comma > 0) catalogue[line.slice(0, comma)] = line.slice(comma + 1);
}

function make_context() {
    const context = {};
    // One translated row with a nested child, one untranslated label, and a
    // second shell that must never be touched.
    const items = [
        { type: 'Link', label: 'Home', link_type: 'Workspace', link_to: 'Siraj Research' },
        {
            type: 'Section Break',
            label: 'Registry',
            collapsible: 1,
            indent: 1,
            nested_items: [{ type: 'Link', label: 'Person', link_type: 'DocType', link_to: 'Person' }],
        },
        { type: 'Link', label: 'Siraj Own Language Only', link_type: 'DocType', link_to: 'Person' },
    ];
    context.frappe = {
        boot: {
            module_sidebars: {
                'Siraj Research': { name: 'Siraj Research', label: 'Siraj Research', items },
                Users: { name: 'Users', label: 'Users', items: [{ type: 'Link', label: 'Person' }] },
            },
        },
        provide(name) {
            let scope = context;
            for (const part of name.split('.')) {
                scope[part] = scope[part] || {};
                scope = scope[part];
            }
        },
        ui: {
            // Mirrors the one line of v16 that matters here:
            // `this.sidebar_items = frappe.boot.module_sidebars[module].items;`
            Sidebar: class Sidebar {
                constructor(module, shells) {
                    this.current_module = module;
                    this.shells = shells;
                }
                load_sidebar_data() {
                    this.sidebar_items = this.shells[this.current_module].items;
                }
            },
        },
    };
    context.__ = text => (typeof text === 'string' && catalogue[text]) || text;
    context.window = context;
    return context;
}

function load(context) {
    vm.runInNewContext(fs.readFileSync(shim, 'utf8'), context, { filename: shim });
}

// 1. The shim ships the record's own label set: every shipped label can be
//    translated from the catalogue (the Python suite enforces the same rule).
{
    const labels = sidebar_json.items.map(item => item.label);
    const missing = labels.filter(label => !(label in catalogue));
    assert.deepStrictEqual(missing, [], `labels with no ar.csv row: ${missing}`);
    assert(labels.every(label => !/[\u0600-\u06FF]/.test(label)), 'the shipped labels are English only');
}

// 2. Rendering is translated, including nested children.
{
    const context = make_context();
    load(context);
    const sidebar = new context.frappe.ui.Sidebar('Siraj Research', context.frappe.boot.module_sidebars);
    sidebar.load_sidebar_data();

    assert.strictEqual(sidebar.sidebar_items[0].label, catalogue['Home']);
    assert.strictEqual(sidebar.sidebar_items[1].label, catalogue['Registry']);
    assert.strictEqual(sidebar.sidebar_items[1].nested_items[0].label, catalogue['Person']);
    // A label with no catalogue entry is left exactly as shipped.
    assert.strictEqual(sidebar.sidebar_items[2].label, 'Siraj Own Language Only');
}

// 3. The boot payload — the sidebar editor's source of row identity — is intact.
{
    const context = make_context();
    load(context);
    const payload = context.frappe.boot.module_sidebars['Siraj Research'];
    const sidebar = new context.frappe.ui.Sidebar('Siraj Research', context.frappe.boot.module_sidebars);
    sidebar.load_sidebar_data();

    assert.strictEqual(payload.items[1].label, 'Registry', 'editing keys must stay English');
    assert.strictEqual(payload.items[1].nested_items[0].label, 'Person');
    assert.strictEqual(payload.items[2].link_to, 'Person');
    assert.notStrictEqual(sidebar.sidebar_items[1], payload.items[1], 'rendered rows are copies');
}

// 4. Other apps' shells are none of our business.
{
    const context = make_context();
    load(context);
    const users = new context.frappe.ui.Sidebar('Users', context.frappe.boot.module_sidebars);
    users.load_sidebar_data();
    assert.strictEqual(users.sidebar_items[0].label, 'Person');
}

// 5. Idempotent: a second render, or a second call, does not double-translate.
{
    const context = make_context();
    load(context);
    const sidebar = new context.frappe.ui.Sidebar('Siraj Research', context.frappe.boot.module_sidebars);
    sidebar.load_sidebar_data();
    sidebar.load_sidebar_data();
    assert.strictEqual(sidebar.sidebar_items[1].label, catalogue['Registry']);
    assert.strictEqual(sidebar.sidebar_items[1].nested_items[0].label, catalogue['Person']);
}

// 6. The shim is loaded by the bundle before the sidebar can be built.
{
    const bundle = fs.readFileSync(path.join(root, 'siraj_research/public/js/siraj.bundle.js'), 'utf8');
    assert(bundle.includes("import './siraj-nav-i18n.js';"), 'the shim must be part of the bundle');
}

console.log('Sidebar labels localise at render time without touching the boot payload.');
