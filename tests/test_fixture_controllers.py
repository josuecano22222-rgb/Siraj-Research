"""Exercise fixture order against bundled controllers with a fake database.

This is not Frappe integration testing: framework lifecycle, SQL, hooks,
permissions and integrations are only represented by small stubs.
"""

import datetime
import importlib.util
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from test_test_data import ROOT, SCHEMAS, FakeChild, FakeDoc, FakeFrappe, load


class ControllerDocument:
	def __init__(self, doc):
		object.__setattr__(self, "_doc", doc)
		object.__setattr__(self, "name", doc.name)
		object.__setattr__(self, "doctype", doc.doctype)

	def __getattr__(self, name):
		value = self._doc.values.get(name)
		if value is None:
			field = next((f for f in SCHEMAS[self.doctype]["fields"] if f.get("fieldname") == name), {})
			value = field.get("default")
			if field.get("fieldtype") in ("Check", "Int", "Float") and value is not None:
				value = float(value) if field["fieldtype"] == "Float" else int(value)
		return value

	def __setattr__(self, name, value):
		self._doc.values[name] = value

	def get(self, field):
		return getattr(self, field, None)

	def is_new(self):
		return True

	def get_doc_before_save(self):
		return None

	def validate_from_to_dates(self, from_field, to_field):
		start, end = self.get(from_field), self.get(to_field)
		if start and end and str(end) < str(start):
			raise ValueError(f"{to_field} must be after {from_field}")


class Row(dict):
	"""Like ``frappe._dict``: values by key or by attribute."""

	__getattr__ = dict.get


def import_file(name, path):
	spec = importlib.util.spec_from_file_location(name, ROOT / path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class ControllerFixtureTest(unittest.TestCase):
	def test_fixture_against_bundled_controller_validations(self):
		f = FakeFrappe()
		f._ = lambda text: text
		f.ValidationError = ValueError
		f.throw = lambda message, *args, **kwargs: (_ for _ in ()).throw(ValueError(message))
		f.msgprint = lambda *args, **kwargs: None
		f.whitelist = lambda *args, **kwargs: lambda fn: fn
		utils = types.ModuleType("frappe.utils")
		utils.getdate = lambda value=None: (
			datetime.date.fromisoformat(str(value)) if value else datetime.date.today()
		)
		utils.date_diff = lambda a, b: (
			(datetime.date.fromisoformat(str(a)) - datetime.date.fromisoformat(str(b))).days
		)
		f.utils = utils

		def get_value(doctype, name, field, as_dict=False, **kwargs):
			if isinstance(name, dict):  # a duplicate check
				return next(iter(get_all(doctype, name, pluck=field)), None)

			def resolve(fld):
				if isinstance(row, FakeDoc):
					value = row.values.get(fld)
					if value is None:
						definition = next(
							(f for f in SCHEMAS[doctype]["fields"] if f.get("fieldname") == fld), {}
						)
						value = definition.get("default")
						if definition.get("fieldtype") in ("Check", "Int") and value is not None:
							value = int(value)
					return value
				return row.get(fld) if isinstance(row, dict) else None

			row = f.records.get(doctype, {}).get(name)
			# A-20: Relationship.validate fetches both flags in one call
			# (list field + as_dict=True) and reads them as attributes.
			if as_dict or isinstance(field, list):
				if row is None:
					return None
				fields = field if isinstance(field, list) else [field]
				return Row({fld: resolve(fld) for fld in fields})
			return resolve(field)

		def set_value(doctype, name, field, value, **kwargs):
			f.records[doctype][name].values[field] = value

		def get_all(doctype, filters, pluck=None, fields=None, **kwargs):
			rows = []
			for name, doc in f.records.get(doctype, {}).items():
				if not isinstance(doc, FakeDoc):
					continue
				row = {"name": name, "docstatus": 0, **doc.values}

				def matches(field, value):
					if isinstance(value, list | tuple):
						op, operand = value
						if op == "in":
							return row.get(field) in operand
						if op == "!=":
							return row.get(field) != operand
						if op == "<":
							return row.get(field) < operand
						raise AssertionError(op)
					return row.get(field) == value

				if all(matches(field, value) for field, value in filters.items()):
					rows.append(row)
			if pluck:
				return [row[pluck] for row in rows]
			return [types.SimpleNamespace(**row) for row in rows]

		def qb_sum(doctype, fieldname, filters=None, **kwargs):
			name_filter = (filters or {}).get("name") or ("in", [])
			if not isinstance(name_filter, list | tuple) or len(name_filter) != 2 or name_filter[0] != "in":
				raise AssertionError("unexpected aggregate filter: " + repr(filters))
			names = set(name_filter[1])
			return sum(
				(doc.values.get(fieldname) or 0)
				for name, doc in f.records.get(doctype, {}).items()
				if name in names and isinstance(doc, FakeDoc)
			)

		f.db.get_value = get_value
		f.db.get_values = lambda doctype, filters, fields, **kwargs: get_all(doctype, filters)
		f.db.set_value = set_value
		f.get_all = get_all
		f.get_list = get_all
		f.qb = MagicMock(sum=qb_sum)
		modules = {
			"frappe": f,
			"frappe.model": types.ModuleType("frappe.model"),
			"frappe.model.document": types.SimpleNamespace(Document=ControllerDocument),
			"frappe.utils": utils,
			"siraj_research.report_access": types.SimpleNamespace(readable_rows=lambda *a, **k: []),
		}
		controllers = {}
		with patch.dict(sys.modules, modules):
			military = import_file("fixture_military_helpers", "siraj_research/utils/military.py")
			modules["siraj_research.utils.military"] = military
			modules["siraj_research.doc_validation"] = import_file(
				"fixture_doc_validation", "siraj_research/doc_validation.py"
			)
			with patch.dict(sys.modules, modules):
				for slug, cls in [
					("person", "Person"),
					("institution", "Institution"),
					("place", "Place"),
					("source", "Source"),
					("siraj_event", "SirajEvent"),
					("relationship", "Relationship"),
					("military_unit", "MilitaryUnit"),
					("operational_deployment", "OperationalDeployment"),
					("mission", "Mission"),
					("training_exercise", "TrainingExercise"),
					("command_appointment", "CommandAppointment"),
				]:
					module = import_file(
						"fixture_controller_" + slug,
						f"siraj_research/siraj_research/doctype/{slug}/{slug}.py",
					)
					doctype = next(name for name in SCHEMAS if name.lower().replace(" ", "_") == slug)
					controllers[doctype] = getattr(module, cls)
				fixture = load(f)

		# FakeChild supports the same attributes the controllers access.
		def child_attribute(child, name):
			return child.values.get(name)

		original_insert = FakeDoc.insert

		def insert_with_controllers(doc, ignore_permissions=False):
			# FakeDoc checks mandatory fields and requires linked records to
			# exist at this insertion point, including child and Dynamic Links.
			original_insert(doc, ignore_permissions=ignore_permissions)
			cls = controllers.get(doc.doctype)
			if cls:
				controller = cls(doc)
				for method in ("before_validate", "validate", "on_update"):
					fn = getattr(controller, method, None)
					if callable(fn):
						fn()
			return doc

		# The TEST Relationship Type gets every endpoint pair on a real site (test_data seeds it);
		# this fake has no child rows, so grant the same pairs at the controller's lookup.
		endpoints = import_file("relationship_pairs_fixture", "siraj_research/relationship_pairs.py")
		all_pairs = [(a, b) for a in endpoints.ENDPOINT_DOCTYPES for b in endpoints.ENDPOINT_DOCTYPES]
		# Writing pair child rows needs a child-table model this fake does not have; the grant
		# below stands in for the rows the real seed writes (covered on real sites).
		with (
			patch.object(FakeChild, "__getattr__", child_attribute, create=True),
			patch.object(FakeDoc, "insert", insert_with_controllers),
			patch.object(controllers["Relationship"], "_allowed_pairs", lambda self: all_pairs),
			patch.object(fixture, "_allow_all_test_pairs", lambda *names: None),
		):
			fixture._assert_event_safe = lambda: None  # simulation only
			result = fixture.seed_test_data()
		units = [f.records["Military Unit"][name] for name in result["created_names"]["Military Unit"]]
		parent = next(unit for unit in units if unit.values["unit_name"] == "TEST Parent Unit")
		self.assertEqual(parent.values["subtree_personnel"], 70)
		exercises = [
			f.records["Training Exercise"][name] for name in result["created_names"]["Training Exercise"]
		]
		self.assertEqual(sorted(doc.values["duration_days"] for doc in exercises), [1, 3])
		relationships = [f.records["Relationship"][name] for name in result["created_names"]["Relationship"]]
		self.assertEqual({doc.values["direction"] for doc in relationships}, {"Directed", "Symmetric"})

	def test_link_checks_reject_a_missing_prerequisite(self):
		f = FakeFrappe()
		doc = f.get_doc({"doctype": "Place", "name_ar": "اختبار مكان", "place_type": "MISSING"})
		with self.assertRaisesRegex(AssertionError, "missing link place_type"):
			doc.insert(ignore_permissions=True)
		self.assertFalse(f.records.get("Place"))


if __name__ == "__main__":
	unittest.main()
