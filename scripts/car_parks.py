"""Reads the car parks of Vietnam from OpenStreetMap, by way of Overture Maps, into src/travel_agent/data/car_parks.json.

Free, without a key; Overture publishes a new release every month. Needs pyarrow: python scripts/car_parks.py
"""

import json
from pathlib import Path
import re

import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs

OUT = Path(__file__).parents[1] / "src/travel_agent/data/car_parks.json"
BUCKET = "overturemaps-us-west-2/release"
SOUTH, NORTH, WEST, EAST = 8.3, 23.4, 102.1, 109.6
# Not for everybody.
CLOSED = {"private", "no", "permit", "customers", "customers;employees", "employees", "residents", "delivery", "military"}
# At the kerb: whether it is allowed changes by street and by hour, and a wrong answer means a fine.
KERB = {"street_side", "lane", "on_kerb", "half_on_kerb", "shoulder"}

# Mapped as car parks all the same: emergency lanes of motorways, coach companies and stations, and those for motorbikes,
# pupils or the army.
OTHER = re.compile(
	r"(?i)khẩn cấp|xe khách|^nhà xe\b|bến xe|\bbus\b|xe máy|xe đạp|motorbike|motorcycle|học sinh|sinh viên|\bktx\b"
	r"|military|quân đội|máy bay|xe qua sử dụng"
)


def main() -> None:
	s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", connect_timeout=10, request_timeout=60)
	release = max(i.base_name for i in s3.get_file_info(fs.FileSelector(BUCKET)) if i.type == fs.FileType.Directory)
	things = ds.dataset(f"{BUCKET}/{release}/theme=base/type=infrastructure/", filesystem=s3, format="parquet")
	side = lambda name: pc.field("bbox", name)  # noqa: E731
	wanted = (
		(side("xmin") > WEST) & (side("xmin") < EAST) & (side("ymin") > SOUTH) & (side("ymin") < NORTH)
		& (pc.field("class") == "parking")
	)
	rows = things.to_table(columns=["names", "source_tags", "bbox"], filter=wanted).to_pylist()
	parks = []
	for row in rows:
		tags, box = dict(row["source_tags"] or []), row["bbox"]
		if tags.get("access") in CLOSED or tags.get("parking") in KERB or "no" in (tags.get("motorcar"), tags.get("motor_vehicle")):
			continue
		lat, lon = (box["ymin"] + box["ymax"]) / 2, (box["xmin"] + box["xmax"]) / 2
		name = ((row["names"] or {}).get("primary") or "").strip()
		if OTHER.search(name):
			continue
		parks.append([round(lat, 5), round(lon, 5), name, tags.get("parking", ""), tags.get("fee", "")])
	parks.sort()
	lines = ",\n".join(json.dumps(park, ensure_ascii=False, separators=(",", ":")) for park in parks)
	OUT.parent.mkdir(parents=True, exist_ok=True)
	OUT.write_text(f'{{"release":"{release}","parks":[\n{lines}\n]}}\n', encoding="utf-8", newline="\n")
	print("release", release, "read", len(rows), "kept", len(parks))


if __name__ == "__main__":
	main()
