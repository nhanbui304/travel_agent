"""What scripts/open_stays.py takes for a place to stay."""

from pathlib import Path
import sys

import pytest

pytest.importorskip("pyarrow")
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from open_stays import clean, keep_stays, kind_of, phone_of  # noqa: E402


def row(name, lat=11.94, lon=108.44, sure=0.9, phone="+84912345678", **more):
	return {
		"name": name, "kinds": ["lodging", "hotel"], "sure": sure, "lat": lat, "lon": lon, "addresses": [{"freeform": "1 Yersin"}],
		"status": None, "phones": [phone] if phone else None, "websites": None, **more,
	}  # fmt: skip


@pytest.mark.parametrize("name,kind", [
	("Khách sạn Tâm An", "hotel"), ("Quý Homestay Đà Lạt", "homestay"), ("Ly Son Pearl Hotel & Resort", "resort"),
	("Nhà Nghỉ Sao", "guesthouse"), ("High house", "homestay"), ("Mường Thanh Grand", "hotel"),
	("Phở Mạnh Cường Măng Đen", None), ("Công Ty TNHH Khách Sạn Trọng Phát", None), ("Chung cư Hoàng Kim", None),
	("Mua, bán, cho thuê căn hộ Panorama", None), ("Khách sạn 0986697469", None),
])  # fmt: skip
def test_what_is_a_stay(name, kind):
	assert kind_of(row(name), name) == kind


def test_a_page_can_say_it_is_a_hotel():
	assert kind_of(row("Memoires", websites=["https://www.booking.com/hotel/vn/memoires.html"]), "Memoires") == "hotel"


def test_names_without_what_listings_add():
	assert clean("Caro Hotel Vũng Tàu - Family Room") == "Caro Hotel Vũng Tàu"
	assert clean("Thiên Phong Hotel | Hotel giá rẻ") == "Thiên Phong Hotel"
	assert clean("NhÀ KhÁCh HẢI QuÂN") == "Nhà Khách Hải Quân"
	assert clean("OYO 108 Amanda Hotel - Đà Lạt") == "OYO 108 Amanda Hotel - Đà Lạt"


def test_phones_that_can_be_called():
	assert phone_of(["+84 168 439 2757"]) == "+84384392757"
	assert phone_of(["+842633822222"]) == "+842633822222"
	assert phone_of(["+84523822350", "0912 345 678"]) == "+84912345678"
	assert phone_of(["+15551234567"]) == phone_of(None) == ""
	assert phone_of(["+84838272309"], "TP HCM") == "+842838272309" and phone_of(["+84838272309"], "Đà Lạt") == "+84838272309"
	assert (phone_of(["+84313861600"], "Hải Phòng"), phone_of(["+84313861600"], "Đà Lạt")) == ("+842253861600", "")
	assert (phone_of(["+842145436301"], "Vũng Tàu"), phone_of(["+842143871239"], "Sa Pa")) == ("", "+842143871239")


def test_each_place_once_and_only_where_it_is_sure():
	names = lambda *rows: [stay[0] for stay in keep_stays(list(rows), "Đà Lạt")]  # noqa: E731
	assert names(row("Khách sạn Tâm An"), row("Tâm An Hotel Đà Lạt", lat=11.9405, sure=0.99)) == ["Tâm An Hotel Đà Lạt"]
	# The same phone somewhere else is the same place at a wrong spot, another phone another place.
	assert names(row("Tâm An Hotel"), row("Tâm An Hotel", lat=11.99, sure=0.85)) == ["Tâm An Hotel"]
	assert len(names(row("Tâm An Hotel"), row("Tâm An Hotel", lat=11.99, phone="+84987654321"))) == 2
	assert names(row("Tâm An Hotel", sure=0.5), row("Lá Hotel", status="closed"), row("Phở Tâm Hotel", kinds=["food_and_drink"])) == []
	# A hotel of Hải Phòng that was pinned in Đà Lạt.
	at = lambda address: names(row("Công Đoàn Hotel", lat=11.98, addresses=[{"freeform": address}]))  # noqa: E731
	assert at("Khu 1 | Do Son, Haiphong") == at("2 Lê Lợi, Hồ Chí Minh, Việt Nam 700000") == []
	for near in ("2 Hà Nội, Đà Lạt", "2 Yersin, Dalat, Vietnam", "Khu 1, 266 Thụy Khuê", "2 Nguyễn Huệ", "Khu 1, Đà Lạt, Hải Phòng", ""):
		assert at(near) == ["Công Đoàn Hotel"]
	# Many businesses on one spot are pinned to the town, not to where they are.
	assert names(*(row(f"{name} Hotel", phone=None) for name in ("Mai", "Lan", "Cúc", "Trúc"))) == []
