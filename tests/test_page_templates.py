"""Desk pages must survive the v16 page-script serialiser.

Frappe v16 builds the script that the desk evals for a Page in
`Page.load_assets()` (frappe/core/doctype/page/page.py):

    fpath = os.path.join(path, page_name + ".js")
    if os.path.exists(fpath):
        self.script = render_include(f.read())
    for fname in os.listdir(path):
        if fname.endswith(".html"):
            template = f.read()
            self.script = html_to_js_template(fname, template) + self.script

and `frappe.bundler.html_to_js_template()` wraps that template in a
single-quoted literal:

    frappe.templates["{key}"] = '{content}';

`scrub_html_template()` collapses whitespace and strips comments, but its final
line is `content.replace("'", "'")` — a no-op, so nothing is escaped. A single
apostrophe anywhere in the template ends the literal early and the desk throws
`SyntaxError: Unexpected string` from `frappe.dom.eval(pagedoc.script)` when
the page is opened. That is exactly what happened to
`/app/siraj-diagnostics`: its template held 447 apostrophes and the page could
not load (KI-27, 2026-12-03).

The app therefore builds desk pages from a JS entry point and ships no page
`.html` at all. These tests keep it that way and fail with the framework detail,
so the next template does not silently reintroduce the crash.
"""

import json
import re
from pathlib import Path

PAGES_ROOT = Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research" / "page"

# Mirrors frappe/bundler.py (v16.62.2) exactly.
WHITESPACE_PATTERN = re.compile(r"\s+")
HTML_COMMENT_PATTERN = re.compile(r"(<!--.*?-->)", re.S)


def scrub_html_template(content: str) -> str:
    content = WHITESPACE_PATTERN.sub(" ", content)
    content = HTML_COMMENT_PATTERN.sub("", content)
    return content.replace("'", "'")


def html_to_js_template(name: str, content: str) -> str:
    key = name.rsplit("/", 1)[-1][:-5]
    return f"""frappe.templates["{key}"] = '{scrub_html_template(content)}';\n"""


def page_dirs():
    return sorted(p for p in PAGES_ROOT.iterdir() if p.is_dir())


def test_page_root_is_found():
    assert PAGES_ROOT.is_dir(), f"page root not found: {PAGES_ROOT}"
    assert page_dirs(), "no desk pages found"


def test_no_desk_page_ships_an_html_template_that_breaks_the_serialiser():
    problems = []
    for page in page_dirs():
        for html in sorted(page.glob("*.html")):
            body = scrub_html_template(html.read_text(encoding="utf-8"))
            if "'" in body:
                problems.append(
                    f"{html.relative_to(PAGES_ROOT)} contains {body.count(chr(39))} single quote(s); "
                    "v16 serialises a page template into a single-quoted literal "
                    "(frappe.bundler.html_to_js_template) without escaping, so the desk "
                    "raises SyntaxError on navigation — build the page from a .js entry "
                    "point instead (see KI-27)"
                )
            if body.endswith("\\"):
                problems.append(
                    f"{html.relative_to(PAGES_ROOT)} ends with a backslash; it would escape "
                    "the closing quote of the serialised literal"
                )
    assert not problems, "\n".join(problems)


def test_every_desk_page_has_an_entry_point():
    """A Page row with no script, no template and no content renders blank."""
    problems = []
    for page in page_dirs():
        page_json = page / (page.name + ".json")
        if not page_json.exists():
            problems.append(f"{page.name}: missing {page.name}.json")
            continue
        doc = json.loads(page_json.read_text(encoding="utf-8"))
        has_js = (page / (page.name + ".js")).exists()
        has_html = any(page.glob("*.html"))
        has_content = bool((doc.get("content") or "").strip())
        if doc.get("type") == "Frappe UI":
            continue
        if not (has_js or has_html or has_content):
            problems.append(
                f"{page.name}: no {page.name}.js, no .html template and content is empty — "
                "the page would eval an empty script and render nothing"
            )
    assert not problems, "\n".join(problems)


def test_siraj_diagnostics_is_a_js_page():
    """Regression for KI-27: this page used to ship a Jinja .html template."""
    folder = PAGES_ROOT / "siraj_diagnostics"
    assert (folder / "siraj_diagnostics.js").exists(), "diagnostics must build its body in JS"
    assert not list(folder.glob("*.html")), "diagnostics must not ship a page .html template"
    js = (folder / "siraj_diagnostics.js").read_text(encoding="utf-8")
    assert "frappe.pages['siraj-diagnostics'].on_page_load" in js
    assert "SIRAJ_DIAG_HTML" in js and "String.raw`" in js, (
        "markup stays in a template literal so nothing is serialised into a quoted literal"
    )
