"""Behavioural coordinate probe: run the same scenarios on a checkout.

Usage: python tools/coordinate_fix_probe.py <repo-root>
Run it on the pre-fix commit and on the fixed commit to show which behaviour changed.
"""
import json
import sys
import types

root = sys.argv[1]
sys.path.insert(0, root)

import siraj_research.api.governorate_geo as gg
import siraj_research.geo_hierarchy as gh
import siraj_research.world_pack as wp

results = {}

class Doc:
    doctype = "Governorate"
    def __init__(self, lat, lon, origin=0):
        self.latitude, self.longitude, self.coordinate_origin_confirmed = lat, lon, origin
        self.pcode = self.bbox = self.source_dataset = self.boundary = None
        self.saved = 0
    def get(self, f): return getattr(self, f, None)
    def set(self, f, v): setattr(self, f, v)
    def save(self): self.saved += 1

fake = types.SimpleNamespace(has_permission=lambda *a, **k: True)
gh.frappe = fake

def fill(name, lat, lon, origin, incoming):
    d = Doc(lat, lon, origin)
    before = (d.latitude, d.longitude)
    gh._write_spatial_fields(d, {"bbox": "1,2,3,4"}, incoming[0], incoming[1], None)
    results[name] = {"before": before, "after": (d.latitude, d.longitude), "bbox": d.bbox}

fill("gh_confirmed_origin_not_overwritten", 0, 0, 1, (33.0, 44.0))
fill("gh_unconfirmed_zero_not_written", 0, 0, 0, (0, 0))
fill("gh_usable_pair_not_overwritten", 10.5, 33.0, 0, (33.0, 44.0))
fill("gh_unset_filled_as_pair", 0, 0, 0, (33.0, 44.0))
fill("gh_single_zero_incoming_is_location", 0, 0, 0, (0.0, 12.5))

# governorate_geo fill predicate for a real single zero (0.0, 12.5)
rec = {"latitude": 0.0, "longitude": 12.5, "coordinate_origin_confirmed": 0}
results["gg_single_zero_is_not_empty"] = {"latitude_empty": gg.geo_field_empty(rec, "latitude")}

# world_pack._correct_copies: copied centre, new polygon has no centre -> origin must be cleared
store = {}
wp.frappe = types.SimpleNamespace(
    get_all=lambda *a, **k: [{"name": "G1", "latitude": 33.5, "longitude": 44.5,
                              "coordinate_origin_confirmed": 1}],
    db=types.SimpleNamespace(set_value=lambda dt, name, values, **k: store.update(values)),
)
wp._correct_copies({"pcode": "P", "bbox": "0,0,1,1", "centroid_lat": 33.5, "centroid_lon": 44.5},
                   {"pcode": "P", "bbox": "2,2,3,3", "centroid_lat": 0, "centroid_lon": 0})
results["correct_copies_clears_origin_flag"] = {"origin_written": store.get("coordinate_origin_confirmed", "<absent>"),
                                               "lat": store.get("latitude"), "lon": store.get("longitude")}
print(json.dumps(results, indent=1, sort_keys=True))
