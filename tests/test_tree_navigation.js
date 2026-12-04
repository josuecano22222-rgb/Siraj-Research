// Verify every tree DocType's standard Frappe *_tree.js configuration, and that
// each one that suppresses the framework's add-node action supplies its own.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const root = path.resolve(__dirname, '..');

const HELPER = path.join(root, 'siraj_research/public/js/siraj-tree-actions.js');
const DOCTYPE_DIR = path.join(root, 'siraj_research/siraj_research/doctype');

const escape_html = value =>
    String(value).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

function make_context() {
    const route = [];
    const shortcuts = [];
    const context = {
        route,
        shortcuts,
        __: value => value,
    };
    context.frappe = {
        treeview_settings: {},
        utils: { escape_html },
        model: { can_read: () => true, can_create: () => true },
        set_route: (...args) => route.push(args),
        ui: { keys: { add_shortcut: spec => shortcuts.push(spec) } },
        provide(name) {
            let scope = context;
            for (const part of name.split('.')) {
                scope[part] = scope[part] || {};
                scope = scope[part];
            }
        },
    };
    context.window = context;
    return context;
}

function load(file, context) {
    vm.runInNewContext(fs.readFileSync(file, 'utf8'), context, { filename: file });
}

/** Load the shared helper plus one DocType's tree settings into a fresh sandbox. */
function load_tree(slug, type, { with_helper = true } = {}) {
    const context = make_context();
    if (with_helper) load(HELPER, context);
    load(path.join(DOCTYPE_DIR, slug, `${slug}_tree.js`), context);
    const settings = context.frappe.treeview_settings[type];
    assert(settings, `missing settings for ${type}`);
    return { context, settings };
}

function make_view({ can_create = true } = {}) {
    return {
        can_create,
        tree: null,
        page: {
            set_primary_action(label, action, icon) {
                this.label = label;
                this.action = action;
                this.icon = icon;
            },
        },
        make_tree() {
            this.made = true;
        },
    };
}

const TREES = [['place', 'Place', 'parent_place', 'New Place'], ['military_unit', 'Military Unit', 'parent_unit', 'New Military Unit']];

for (const [slug, type, parent_field, primary_label] of TREES) {
    const { context, settings } = load_tree(slug, type);

    assert.strictEqual(settings.get_tree_root, false);
    assert.strictEqual(settings.get_tree_nodes, 'siraj_research.treeview.get_children');
    // The framework dialog is suppressed, and the shared helper is what must
    // replace it. Losing the helper must not lose Add as well.
    assert.strictEqual(settings.disable_add_node, true, `${type}: framework add-node must stay off`);
    assert.strictEqual(context.siraj.tree.new_route(type), `new-${slug.replace(/_/g, '-')}`);
    assert.strictEqual(context.siraj.tree.new_route('Military Unit'), 'new-military-unit');

    const view = make_view();
    settings.onload(view);
    assert.strictEqual(view.root_value, '');
    assert.strictEqual(view.root_label, type);
    assert.strictEqual(view.made, true);

    // (1) The primary action that was missing from Place.
    assert.strictEqual(view.page.label, primary_label);
    assert.strictEqual(view.page.icon, 'add');
    context.frappe.route_options = { stale: true };
    view.page.action();
    assert.deepStrictEqual(context.route.pop(), ['Form', type, `new-${slug.replace(/_/g, '-')}`]);
    assert.strictEqual(context.frappe.route_options, null, 'a fresh create must not reuse stale route options');

    // (2) ctrl+b mirrors the framework's own primary-action shortcut.
    assert.strictEqual(context.shortcuts.length, 1);
    assert.strictEqual(context.shortcuts[0].shortcut, 'ctrl+b');
    assert.strictEqual(context.shortcuts[0].page, view.page);
    assert.strictEqual(context.shortcuts[0].action(), true);
    assert.deepStrictEqual(context.route.pop(), ['Form', type, `new-${slug.replace(/_/g, '-')}`]);

    // (3) Row actions: open, and add a child that is pre-filled and a leaf.
    assert.strictEqual(settings.toolbar.length, 2);
    const [open, child] = settings.toolbar;
    assert.strictEqual(open.label, 'Open record');
    assert.strictEqual(open.condition({ is_root: true }), false);
    assert.strictEqual(open.condition({ is_root: false }), true);
    open.click({ data: { value: 'record-id' } });
    assert.deepStrictEqual(context.route.pop(), ['Form', type, 'record-id']);

    assert.strictEqual(child.label, 'Add child');
    assert.strictEqual(child.condition({ is_root: true }), false);
    // A leaf parent is allowed: the server promotes it to a group on save.
    assert.strictEqual(child.condition({ is_root: false, expandable: false }), true);
    assert.strictEqual(child.condition({ is_root: false, expandable: true }), true);
    child.click({ data: { value: 'parent-id' } });
    assert.strictEqual(context.frappe.route_options.is_group, 0);
    assert.strictEqual(context.frappe.route_options[parent_field], 'parent-id');
    assert.deepStrictEqual(context.route.pop(), ['Form', type, `new-${slug.replace(/_/g, '-')}`]);

    // (4) No create permission: no primary action, no shortcut, no child action.
    const denied = make_view({ can_create: false });
    settings.onload(denied);
    assert.strictEqual(denied.page.label, undefined, `${type}: create must not be offered without can_create`);
    assert.strictEqual(context.shortcuts.length, 1, `${type}: no shortcut for a user who cannot create`);
    context.frappe.model.can_create = () => false;
    assert.strictEqual(child.condition({ is_root: false, expandable: true }), false);
    context.frappe.model.can_create = () => true;

    // (5) Missing helper: fall back to the framework action rather than losing Add.
    const fallback = load_tree(slug, type, { with_helper: false });
    assert.strictEqual(fallback.settings.disable_add_node, false, `${type}: framework action must survive a missing bundle`);
    assert.strictEqual(fallback.settings.toolbar.length, 0);
}

// Military Unit keeps its ID-first label.
{
    const { settings } = load_tree('military_unit', 'Military Unit');
    assert.strictEqual(settings.get_label({ is_root: true, label: 'Military Unit' }), 'Military Unit');
    const label = settings.get_label({
        is_root: false,
        label: 'MIL-001',
        data: {
            value: 'MIL-001',
            title: 'Alpha <unit>',
            echelon: 'Brigade',
            status: 'Active',
            unit_code: '<img src=x onerror=alert(1)>',
            direct_personnel: 0,
        },
    });
    assert(label.startsWith('<strong dir="auto">Alpha &lt;unit&gt;</strong>'));
    assert(label.includes('Echelon: Brigade'));
    assert(label.includes('Status: Active'));
    assert(label.includes('Business code: &lt;img src=x onerror=alert(1)&gt;'));
    assert(label.includes('Direct personnel: 0'));
    assert(label.includes('ID: MIL-001'));
    assert(!label.includes('<img'));
    const minimal = settings.get_label({ data: { value: 'MIL-002' } });
    assert(minimal.includes('MIL-002'));
    assert(!minimal.includes('undefined') && !minimal.includes('null'));
}

// The helper is reachable from the bundle, before any per-DocType meta code.
{
    const bundle = fs.readFileSync(path.join(root, 'siraj_research/public/js/siraj.bundle.js'), 'utf8');
    const helper_import = bundle.indexOf("import './siraj-tree-actions.js';");
    assert(helper_import !== -1, 'siraj-tree-actions.js must be imported by the bundle');
    const first_other = bundle.indexOf('import ', bundle.indexOf('\n') + 1);
    assert.strictEqual(helper_import, first_other, 'the tree helper must be the first import so meta code can use it');
}

// Repo invariant: every shipped *_tree.js belongs to an is_tree DocType, and a
// file that turns the framework add-node action off must install its own action.
for (const entry of fs.readdirSync(DOCTYPE_DIR, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const file = path.join(DOCTYPE_DIR, entry.name, `${entry.name}_tree.js`);
    if (!fs.existsSync(file)) continue;
    const source = fs.readFileSync(file, 'utf8');
    const meta = JSON.parse(fs.readFileSync(path.join(DOCTYPE_DIR, entry.name, `${entry.name}.json`), 'utf8'));
    assert.strictEqual(meta.is_tree, 1, `${entry.name}: a _tree.js without is_tree would never load`);
    if (/disable_add_node\s*:/.test(source)) {
        assert(
            /add_primary_action\s*\(|set_primary_action\s*\(/.test(source),
            `${entry.name}: suppress the framework add-node action only together with a replacement`
        );
    }
}

console.log('Per-DocType tree settings, create affordances and navigation passed.');
