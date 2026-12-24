# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Re-import the world pack after Liguria's code changed from IT-GE to IT-42.

IT-GE is now the Genoa metropolitan city in the Governorate reference data, so a
pack that still files Liguria under IT-GE would place Ligurian points in Genoa.
The shared correction re-imports the pack only when its manifest changed, and
corrects only records whose province came from the wrong polygon.
"""

from siraj_research.patches.v2_13.correct_world_pack_provinces import execute as correct_world_pack


def execute():
	correct_world_pack()
