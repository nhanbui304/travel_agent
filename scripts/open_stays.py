"""Makes the *.stays.json.gz files of src/travel_agent/data/open_places: hotels, homestays and the like in the same towns.

From the places of Overture Maps, free and without a key. Needs pyarrow and takes about a minute:
	python scripts/open_stays.py
"""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import re
import unicodedata

from open_places import BUCKET, SAME_SPOT, SURE, TOWNS, around, dataset, side, wanted_towns, write
import pyarrow.compute as pc
import pyarrow.fs as fs

from travel_agent.models.place import normalize_name
from travel_agent.services.maps_search_service import haversine_km

# What a place to stay calls itself, the first that fits. Overture calls most of them hotels.
KINDS = {
	"homestay": r"homestay|home stay|farmstay|farm stay",
	"camping": r"glamping|camping|campsite|camp|cam trai",
	"resort": r"resorts?|khu nghi duong|retreat",
	"villa": r"villas?|biet thu",
	"hostel": r"hostel|dorm|backpackers?",
	"guesthouse": r"nha nghi|nha khach|motel|guest ?house",
	"hotel": r"hotels?|khach san|ks|inn|oyo",
	"apartment": r"can ho|apartments?|aparthotel|condotel|residences?",
	"home": r"house|home|stay|lodge|ecolodge|bungalows?|cabin|bnb|boutique|suites?",
}
KIND_OF = {kind: re.compile(rf"\b({words})\b") for kind, words in KINDS.items()}
CHAINS = re.compile(
	r"\b(muong thanh|vinpearl|novotel|pullman|sheraton|hilton|marriott|intercontinental|wyndham|a la carte|m village|melia|fusion"
	r"|flc|avani|anantara|movenpick|ibis|mercure|sofitel|radisson|hyatt|le meridien|renaissance|flamingo|six senses|angsana)\b"
)
STAY_SITE = re.compile(r"hotel|resort|villa|homestay|hostel|khachsan|booking\.com/hotel|agoda|oyorooms|airbnb|marriott|ihg|accor|fourseasons", re.I)
# Flats for sale, rooms by the month, suppliers of hotels and other businesses in the same class.
NOT_A_STAY = re.compile(
	r"\b(cong ty|tnhh|khoa quan tri|thiet bi|amenities|tuyen dung|bat dong san|bds|real estate|mua ban|ban nha|ban can ho|can ban|nha dat"
	r"|sang nhuong|chung cu|vinhomes|thue xe|xe may|motorbike rental|truong|school|benh vien|hospital|nha tro|phong tro|van phong|office"
	r"|tiec cuoi|wedding|dai ly|noi that|dieu hoa|giat la|laundry|group|academy|supply|supplies)\b"
)
ROOM = re.compile(r"\b(rooms?|studio|suite|apartment|villa|bungalow|house|chalet|tent|dormitory|bed|phong)\b")
# These say what it is and not which one, so "Khách sạn Tâm An" is "Tâm An Hotel".
PLAIN = re.compile(rf"\b({'|'.join(KINDS.values())}|the|and|spa|by|cafe|coffee|restaurant|nha hang|du lich|travel)\b")
SAME_KM = 0.2
# Mobile numbers lost a digit in 2018: 0168 is 038 now.
OLD_MOBILE = {
	"120": "70", "121": "79", "122": "77", "126": "76", "128": "78", "123": "83", "124": "84", "125": "85", "127": "81",
	"129": "82", "186": "56", "188": "58", "199": "59", **{f"16{digit}": f"3{digit}" for digit in range(2, 10)},
}  # fmt: skip
# Landlines from before 2017 that look like mobile numbers: "08 3827 2309" of TP HCM is 028 3827 2309 now.
OLD_AREA = {
	"TP HCM": ("8", "28"), "Hạ Long": ("33", "203"), "Phú Quốc": ("77", "297"), "Hà Tiên": ("77", "297"), "Châu Đốc": ("76", "296"),
	"Hải Phòng": ("31", "225"), "Cát Bà": ("31", "225"), "Ninh Bình": ("30", "229"),
}  # fmt: skip
LAO_CAI_YEN_BAI = {"Sa Pa", "Lào Cai", "Y Tý", "Bắc Hà", "Mù Cang Chải", "Yên Bái"}


def clean(name: str) -> str:
	"""Without what listings add: "Caro Hotel - Family Room", "An Hotel | Khách sạn giá rẻ"."""
	name = " ".join(unicodedata.normalize("NFKC", name).split())
	first, bar, _ = name.partition("|")
	if bar and kind_named(first):
		name = first.strip()
	first, dash, rest = name.rpartition(" - ")
	if dash and kind_named(first) and ROOM.search(normalize_name(rest)):
		name = first.strip()
	# "NhÀ KhÁCh HẢI QuÂN"
	if sum(any(a.islower() and b.isupper() for a, b in zip(word, word[1:])) for word in name.split()) > 1:
		name = " ".join(word.capitalize() for word in name.split())
	return name[:120]


def elsewhere(address: str, spot: tuple[float, float], here: str) -> bool:
	"""Whether the address ends with another town, as "Do Son, Haiphong" does for a hotel pinned in Đà Lạt."""
	address = re.sub(r"[\s,\d]*(việt nam|vietnam)?[\s,\d]*$", "", address, flags=re.I)
	*before, end = re.split(r"[,|]", address)
	# "Cát Bà, Hải Phòng" is right for one in Cát Bà.
	if normalize_name(here).replace(" ", "") in normalize_name(address).replace(" ", ""):
		return False
	end = re.sub(r"^(thanh pho|tp|tinh|huyen|phuong) | city$", "", normalize_name(end)).replace(" ", "")
	for town, (lat, lon, reach) in TOWNS.items():
		called = "hochiminh" if town == "TP HCM" else normalize_name(town).replace(" ", "")
		if before and end == called:
			# The reach is in degrees.
			return haversine_km(spot, (lat, lon)) > 2 * 111 * reach
	return False


def phone_of(numbers: list[str] | None, town: str = "") -> str:
	"""The first that can still be called, as "+84..."."""
	for number in numbers or []:
		digits = re.sub(r"\D", "", number).removeprefix("84").removeprefix("0")
		if len(digits) == 10 and digits[:3] in OLD_MOBILE:
			digits = OLD_MOBILE[digits[:3]] + digits[3:]
		old, new = OLD_AREA.get(town, ("-", ""))
		if len(digits) == 9 and digits.startswith(f"{old}3"):
			digits = new + digits.removeprefix(old)
		# Many numbers of Vũng Tàu, Phan Thiết and Cần Thơ came with the codes of Lào Cai and Yên Bái.
		if digits.startswith(("214", "216")) and town not in LAO_CAI_YEN_BAI:
			continue
		# 052 and the like were area codes too, until 2017.
		if re.fullmatch(r"2\d{9}|(3[2-9]|7[06-9]|8[1-9]|9\d)\d{7}|5[2689][^3]\d{6}", digits):
			return f"+84{digits}"
	return ""


def kind_named(name: str) -> str | None:
	plain = normalize_name(name)
	return next((kind for kind, words in KIND_OF.items() if words.search(plain)), None)


def kind_of(row: dict, name: str) -> str | None:
	plain = normalize_name(name)
	if NOT_A_STAY.search(plain) or re.search(r"\d{8}", plain.replace(" ", "")):
		return None
	named = kind_named(name)
	if named or CHAINS.search(plain) or any(STAY_SITE.search(site) for site in row["websites"] or []):
		# "Memory House" is a small one, whatever it is called.
		return {"home": "homestay", None: "hotel"}.get(named, named)
	return None


def core(name: str, town: str) -> str:
	plain = f" {normalize_name(name)} ".replace(f" {normalize_name(town)} ", " ")
	return " ".join(PLAIN.sub(" ", plain).split()) or normalize_name(name)


def keep_stays(rows: list[dict], town: str) -> list[list]:
	"""Name, kind, latitude, longitude, address and phone of those that can be trusted."""
	spots = Counter((round(row["lat"], 4), round(row["lon"], 4)) for row in rows)
	named = defaultdict(list)
	for row in rows:
		if (row["kinds"] or [None])[0] != "lodging" or not row["name"] or row["status"] not in (None, "open"):
			continue
		if (row["sure"] or 0) < SURE or spots[round(row["lat"], 4), round(row["lon"], 4)] > SAME_SPOT:
			continue
		name = clean(row["name"])
		kind = kind_of(row, name)
		if kind and len(normalize_name(name)) > 3:
			address = next((item["freeform"] for item in row["addresses"] or [] if item.get("freeform")), "")
			address = " ".join(address.replace('"', " ").split())[:120]
			spot = round(row["lat"], 5), round(row["lon"], 5)
			if elsewhere(address, spot, town):
				continue
			named[core(name, town)].append((-row["sure"], [name, kind, *spot, address if " " in address else "", phone_of(row["phones"], town)]))
	kept = []
	for found in named.values():
		own: list[list] = []
		for _, stay in sorted(found):
			near = [other for other in own if haversine_km(stay[2:4], other[2:4]) <= SAME_KM]
			# One phone at two spots: one of them is wrong, and nothing says which.
			if not near and not any(stay[5] and stay[5] == other[5] for other in own):
				own.append(stay)
		kept += own
	return sorted(kept)


def read_stays(places, lat: float, lon: float, reach: float) -> list[dict]:
	# All businesses, to know which spots have too many of them.
	columns = {
		"name": pc.field("names", "primary"),
		"kinds": pc.field("taxonomy", "hierarchy"),
		"sure": pc.field("confidence"),
		"lat": side("ymin"),
		"lon": side("xmin"),
		"addresses": pc.field("addresses"),
		"status": pc.field("operating_status"),
		"phones": pc.field("phones"),
		"websites": pc.field("websites"),
	}
	return places.to_table(columns=columns, filter=around(lat, lon, reach)).to_pylist()


def main() -> None:
	towns = wanted_towns()
	s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", connect_timeout=10, request_timeout=60)
	folders = s3.get_file_info(fs.FileSelector(BUCKET))
	release = max(info.base_name for info in folders if info.type == fs.FileType.Directory)
	print("release", release, flush=True)
	places = dataset(s3, release, "places/type=place")
	with ThreadPoolExecutor(8) as pool:
		for town, stays in zip(towns, pool.map(lambda town: keep_stays(read_stays(places, *TOWNS[town]), town), towns)):
			write(town, "stays", stays)


if __name__ == "__main__":
	main()
