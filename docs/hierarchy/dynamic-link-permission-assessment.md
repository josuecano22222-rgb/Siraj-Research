# Dynamic Link permission assessment

Date: 2026-12-21. Status: **PASSED for the write path and the scoped read path, with one OPEN residual** (pre-guard legacy rows on real sites; see §5).

## 1. Affected fields

Frappe's User Permission check covers only static `Link` fields (framework behaviour in Frappe v16.67.1, `frappe/permissions.py`, L400–440). `Dynamic Link` fields are not covered by the framework's User Permission check. Only two DocTypes in this app have Dynamic Link fields:

| DocType | Field | Target | Group-scoped? |
|---|---|---|---|
| Relationship | `subject` (options `subject_type`) | any entity DocType | Yes (SCOPED_DOCTYPES) |
| Relationship | `object` (options `object_type`) | any entity DocType | Yes |
| Admin Boundary | `linked_hierarchy` (options `linked_hierarchy_doctype`) | reference hierarchy | No (reference data) |

## 2. Who owns the enforcement

The isolation is application-owned, not framework-owned. Data Group isolation does not rely on User Permission for these fields:

- `permissions.get_permission_query_conditions` (list, report, search, export, count) filters every scoped DocType by `data_group`.
- `permissions.has_permission` denies documents outside the user's Data Group (fail-closed).
- `permissions.validate_same_data_group_links` (on `validate`, every SCOPED_DOCTYPE) rejects any Link or Dynamic Link to a scoped record in another Data Group, including child rows, for every role. Blank target groups are rejected.
- `entity_profile` and `map_relations` check `frappe.has_permission(target, "read", doc=...)` before showing a linked record.

So the framework gap is not exploitable through the application's own write or read paths.

## 3. Tests

- `test_api_data_group_isolation.py::test_07_cross_group_links_rejected_even_for_official_and_dynamic_links_c03a`
- `test_api_data_group_isolation.py::test_21_relationship_cross_group_rejected_on_both_endpoints_hd4`
- `relationship/test_relationship_enforcement.py::test_cross_group_rejected_on_subject_and_object_hd4`
- `tests/test_same_data_group_links.py` (root suite)

These run in the CI server-tests job on `79294e4` (green).

## 4. Direct access and link queries

- Direct REST access to Relationship goes through `has_permission` and the list query condition. Denied rows are filtered, not returned as masked data.
- A link query that expands a Dynamic Link target uses `frappe.has_permission` before display (`entity_profile`).
- A cross-group link cannot be created through validation, so a row in group A cannot point to group B.

## 5. Residual (OPEN)

- The guard applies at write time. A row written before HD-4 could link across groups. No audit of real sites has checked for such rows. A read-only query per site is required: for each Relationship, compare `data_group` of subject and object targets.
- If a cross-group row is found, it needs an owner decision (repair or quarantine). No change is made by this assessment.

## 6. Exploit and disclosure

Exploitability through the application's routes: not found in code review and in the existing tests. Unauthorized disclosure is not possible through the Relationship routes checked. Pre-HD-4 data on real sites is not assessed (residual above).

## 7. Application-owned defect?

No defect found in the write or read paths. The framework gap is real and documented, but the app does not depend on the User Permission check for these fields. Recommended hardening: keep the explicit read checks on every new Dynamic Link surface, and add a regression test that a new Dynamic Link field on a scoped DocType is covered by `validate_same_data_group_links` (see §8).

## 8. Regression test to add

A test that enumerates Dynamic Link fields on SCOPED_DOCTYPES and asserts that each one is in the cross-group validator's scope. (Test plan recorded; the enumeration test is not yet written.) Status for this item: OPEN until the test is added.
