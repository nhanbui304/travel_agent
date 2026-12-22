"use client";

import { byCity, loadFavourites, useFavourites } from "@/lib/favourites";
import { isKind, KINDS } from "@/lib/spots";
import { formatRating, photoUrl } from "@/lib/trip";
import Heart from "./Heart";
import { Star } from "./icons";
import Photo from "./Photo";

/** The places a person saved, on the page with their trips. */
export default function Favourites() {
  const { me, places, failed } = useFavourites();
  if (!me) return null;
  if (failed) {
    return (
      <section className="loved">
        <h2>Địa điểm yêu thích</h2>
        <p>Chưa tải được các chỗ bạn đã lưu.</p>
        <button type="button" className="quiet" onClick={loadFavourites}>
          Thử lại
        </button>
      </section>
    );
  }
  if (!places) return null;
  return (
    <section className="loved">
      <h2>Địa điểm yêu thích</h2>
      {places.length === 0 && (
        <p>Bấm trái tim ở một chỗ bạn thích trong lịch, nó sẽ nằm ở đây và tự hiện ra khi bạn lập chuyến tới đó.</p>
      )}
      {byCity(places).map(([city, saved]) => (
        <div key={city}>
          <h3>{city}</h3>
          <ul>
            {saved.map((place) => (
              <li key={place.place_id}>
                <Photo className="photo-option" src={photoUrl(place.thumbnail, 160, 160)} />
                <div>
                  <strong>{place.name}</strong>
                  <p className="option-facts">
                    {isKind(place.category) && <span>{KINDS[place.category]}</span>}
                    {place.rating !== undefined && (
                      <span>
                        <Star /> {formatRating(place.rating, place.reviews)}
                      </span>
                    )}
                  </p>
                </div>
                <Heart place={place} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
