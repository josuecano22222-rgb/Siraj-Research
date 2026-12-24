"""The site without a connection: every answer of the endpoints that could need one.

A server on this machine takes the place of the map provider and of the geocoder.
"""

import io
import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image

from siraj_research import (
	connectivity,
	geo_hierarchy_ui,
	geo_online,
	offline_bootstrap,
	offline_resources,
	tile_cache,
)
from siraj_research.api import geo_resolve
from siraj_research.world_pack import DATASET_CODE, import_world_pack

NOMINATIM = "Nominatim (OpenStreetMap)"
AMMAN = (31.95, 35.93)


class Internet:
	"""``answer`` is what the internet does: a document, a status, or silence."""

	def __init__(self):
		self.paths, self.answer, outer = [], (200, b"{}"), self

		class Handler(BaseHTTPRequestHandler):
			def do_GET(self):
				outer.paths.append(self.path)
				if outer.answer is None:
					time.sleep(6)
					return
				status, body = outer.answer
				self.send_response(status)
				self.send_header("Content-Length", str(len(body)))
				self.end_headers()
				self.wfile.write(body)

			def log_message(self, *_args):
				pass

		self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
		self.server.daemon_threads = True
		self.server.handle_error = lambda *_args: None
		threading.Thread(target=self.server.serve_forever, daemon=True).start()
		self.url = f"http://127.0.0.1:{self.server.server_port}"

	def close(self):
		self.server.shutdown()
		self.server.server_close()


class TestOfflineUse(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		import_world_pack()

	def setUp(self):
		self.internet = Internet()
		self.addCleanup(self.internet.close)
		self.addCleanup(connectivity.forget, "127.0.0.1")
		connectivity.forget("127.0.0.1")
		self.enterContext(patch.dict(
			frappe.conf, siraj_work_offline=0, siraj_geocoder_url=self.internet.url + "/reverse",
			siraj_tile_servers={"standard": {"url": self.internet.url + "/{z}/{x}/{y}.png"}}))
		# No stored tile or answer of the site takes part in a test.
		folder = f"siraj-test-{frappe.generate_hash(length=8)}"
		path = frappe.get_site_path
		self.enterContext(patch.object(frappe, "get_site_path", lambda *parts: path(
			*[f"{part}/{folder}" if part == "private" else part for part in parts])))
		self.addCleanup(lambda: shutil.rmtree(path("private", folder), ignore_errors=True))
		self.settings(online_geocoder_enabled=1, online_provider=NOMINATIM, online_min_interval_s=0,
		              online_fallback_when="Missing any level", allow_tile_fetch=1, enable_standard_layer=1,
		              work_offline=0, active_boundary_dataset=None)
		geo_resolve._COORD_CACHE.clear()

	def settings(self, **values):
		frappe.db.set_single_value("Geo Settings", values)
		frappe.clear_document_cache("Geo Settings", "Geo Settings")

	def test_a_point_is_resolved_without_any_request(self):
		answer = geo_hierarchy_ui.hierarchy_for_point(*AMMAN, create_missing=0)
		self.assertEqual(answer["by_field"]["country"]["name"], "Jordan")
		self.assertTrue(answer["by_field"]["governorate"]["label_en"])
		self.assertEqual(answer["source"], "local")
		# Jordan declares districts and villages too, so the local answer is not
		# complete: the geocoder is offered, and it is still not asked.
		self.assertEqual(answer["online"], {"state": "possible", "provider": NOMINATIM})
		self.assertEqual(self.internet.paths, [])

	def test_the_geocoder_is_offered_and_asked_only_on_request(self):
		baghdad = (33.31, 44.36)
		first = geo_hierarchy_ui.hierarchy_for_point(*baghdad, create_missing=0)
		self.assertEqual(first["online"], {"state": "possible", "provider": NOMINATIM})
		self.assertEqual(self.internet.paths, [])
		self.internet.answer = (200, json.dumps({"address": {
			"country": "Iraq", "country_code": "iq", "state": "Baghdad", "county": "Karkh"}}).encode())
		more = geo_hierarchy_ui.hierarchy_for_point(*baghdad, create_missing=0, use_online=1)
		self.assertEqual((more["source"], more["online"]), ("online", None))
		self.assertEqual(more["by_field"]["district"]["label_en"], "Karkh")
		self.assertEqual(geo_hierarchy_ui.hierarchy_for_point(*baghdad, create_missing=0)["online"]["state"], "stored")
		self.assertEqual(len(self.internet.paths), 1)

	def test_an_outage_keeps_the_local_answer_and_ends_with_the_outage(self):
		baghdad = (33.32, 44.37)
		self.internet.answer = (500, b"")
		during = geo_hierarchy_ui.hierarchy_for_point(*baghdad, create_missing=0, use_online=1)
		self.assertEqual(during["by_field"]["country"]["name"], "Iraq")
		self.assertIn("online_fallback_failed", during["warnings"])
		self.assertEqual(during["online"]["state"], "unavailable")
		self.assertTrue(during["online"]["text"])
		self.internet.answer = (200, json.dumps({"address": {
			"country": "Iraq", "country_code": "iq", "state": "Baghdad", "county": "Karkh"}}).encode())
		connectivity.forget("127.0.0.1")
		self.assertEqual(
			geo_resolve.resolve_point(*baghdad, use_online=1)["admin_chain"]["district"]["name_en"], "Karkh")

	def test_a_silent_geocoder_does_not_hold_up_a_whole_import(self):
		self.internet.answer = None
		started = time.monotonic()
		with patch.object(geo_online, "_TIMEOUT", 1):
			answers = geo_resolve.resolve_batch([[33 + step / 100, 44] for step in range(40)], use_online=1)
		self.assertLess(time.monotonic() - started, 15)
		self.assertEqual({answer["admin_chain"]["country"]["name_en"] for answer in answers}, {"Iraq"})
		self.assertLessEqual(len(self.internet.paths), 2)

	def test_the_map_is_drawn_from_the_boundaries_in_the_database(self):
		self.settings(work_offline=1)
		response = tile_cache.tile("standard", "6", "38", "25")  # Lebanon and its neighbours
		image = Image.open(io.BytesIO(response.data))
		self.assertEqual(image.width, 510)
		self.assertEqual(len(image.getcolors()), 4, "sea, land, borders of countries and of governorates")
		self.assertEqual(self.internet.paths, [])

	def test_the_overview_tells_what_is_here_and_contacts_nobody(self):
		self.internet.answer = (500, b"")
		data = offline_resources.overview()
		self.assertEqual(self.internet.paths, [])
		states = {row["name"]: row["state"] for row in data["resources"]}
		self.assertEqual((states["World overview"], states["World boundaries"], states["Local map"]), ("local",) * 3)
		self.assertEqual(states["Standard (OpenStreetMap)"], "remote")
		self.assertEqual(data["servers"][0], {"host": "127.0.0.1", "state": "unknown", "text": "",
		                                      "answered_at": None, "retry_at": None})
		checked = offline_resources.check_connection()
		self.assertEqual({server["state"] for server in checked["servers"] if server["host"] == "127.0.0.1"}, {"paused"})
		self.settings(work_offline=1)
		self.internet.paths.clear()
		offline = offline_resources.check_connection()
		self.assertTrue(offline["works_offline"])
		self.assertEqual({server["state"] for server in offline["servers"]}, {"disabled"})
		self.assertEqual(self.internet.paths, [])

	def test_the_overview_notices_a_job_that_was_killed(self):
		self.settings(bootstrap_last_status="running", bootstrap_running=1)
		with patch("frappe.utils.background_jobs.get_job_status", return_value=None):
			self.assertEqual(offline_resources.overview()["preparation"]["status"], "interrupted")
		with patch("frappe.utils.background_jobs.get_job_status", return_value="started"):
			self.assertTrue(offline_resources.overview()["preparation"]["active"])

	def test_the_area_of_a_download_covers_the_whole_units(self):
		south, west, north, east = offline_bootstrap.dataset_bbox(DATASET_CODE)
		self.assertLess(south, -80)
		self.assertGreater(north, 80)
		self.assertLess(west, -170)
		self.assertGreater(east, 170)
		self.assertIsNone(offline_bootstrap.dataset_bbox("No such dataset"))

	def test_working_offline_is_one_switch(self):
		doc = frappe.get_doc("Geo Settings")
		doc.work_offline = 1
		doc.save()
		self.assertFalse(connectivity.enabled())
		self.assertFalse(offline_bootstrap.online_setup_allowed())
		self.assertEqual(tile_cache.provider("standard")["state"], "disabled")
		self.assertEqual(geo_online.lookup(1, 1)["error"], "disabled")
		self.assertEqual(self.internet.paths, [])
