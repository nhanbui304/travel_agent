/**
 * Anybody can add a place to OpenStreetMap, and some are filed under the wrong kind: a restaurant as a museum,
 * a grocery as a shopping centre, an animal of a zoo as a sight. The map has nothing but the name to tell by.
 */

/** Whole words in any case, with their accents: "quán" is a place to eat, "Quan Âm" a statue. */
const words = (list: string) => new RegExp(`(?<![\\p{L}\\p{N}])(${list})(?![\\p{L}\\p{N}])`, "iu");

const EATERY = words(
  "(?<!hội |đạo )quán|nhà hàng|cà phê|cafe|café|coffee|cà fê|lẩu|phở|bún|cơm|bánh mì|bánh|trà sữa|căn tin|ăn vặt|restaurant|kitchen|bistro|pizza|bbq|bia hơi|beer|pub|bar|club",
);
/** Abroad only what is beyond doubt: "Tour Eiffel" sells no tours and "Hotel de Ville" has no rooms. */
const EATERY_ABROAD = words("quán|nhà hàng|cà phê|cafe|café|coffee|restaurant|pizza|pizzeria|ristorante");
const SERVICE = words(
  "spa|massage|yoga|karaoke|tailor|tattoo|showroom|motobikes?|motorbikes?|go ?kart|travel|tours?|bus|du lịch marina|công ty|cty|tnhh|văn phòng|bến xe|chung cư|apartments?|cooking class(es)?|workshop|công an|gas|điện thoại|thời trang|studio|trường học|đại lý",
);
const SHOP = words("tạp h[oó]á?a?|bách h[oó]á?a?|cửa hàng|siêu thị|shop|mart|minimart|store|tiệm");
const LODGING = words("hotels?|romanhotel|khách sạn|ks|hostel|homestay|home stay|resort|motel|nhà nghỉ|nhà nghĩ|nhà trọ|guest ?house|villas?|marina");
const STAYS = words(
  "hotels?|khách sạn|ks|hostel|homestay|home ?stay|homes?|ress?ort|studios?|motel|nhà nghỉ|nhà nghĩ|nhà trọ|phòng|guest ?house|houses?|villas?|lodge|inn|bungalows?|retreat|apartments?|suites?|stay|rooms?|maison|backpackers?|dorm|farmstay|riverside|beach",
);

/** A museum says so. Old houses, prisons and exhibitions count too. */
const MUSEUM = words(
  "bảo tàng|bao tang|bào tàng|museums?|musée|gallery|galerie|trưng bày|triển lãm|nhà cổ|nhà tù|nhà lao|lưu niệm|di tích|truyền thống|hoàng thành|hội quán|đạo quán|historical|heritage|nghệ thuật|mỹ thuật|3d|sa huynh|sa huỳnh|điềm phùng|viện cơ mật|tấn ký|tan ky|diep dong nguyen|hàng ngang|nhà cụ|crazy house|ngôi nhà quái dị",
);
const ART = words(
  "gallery|galerie|galleria|art|arts|artist|tranh|triển lãm|trưng bày|nghệ thuật|mỹ thuật|nhà hát|photo|exhibition|theatre|theater|culture|cultural|văn hóa",
);
const STATUE = words(
  "tượng|đài|bia|christ|chúa|guanyin|statues?|sculptures?|monument|memorial|buddha|phật|bồ tát|quan âm|quan thế âm|đức mẹ|maria|tranh|bích họa|bích hoạ|phù điêu|mural|mosaic|art|trống đồng|vạc đồng|cao đỉnh|rồng|dragon|tháp bút|nghi môn",
);
const MARKET = words("chợ|cho|market|markt|food street|phiên");
const SUPERMARKET = words(
  "siêu thị|sieu thi|supermarket|market|mart|\\p{L}*mart\\+?|co\\.?op\\S*|winmart\\S*|bách h[oó]á?a?|bach h[oó]a|go!?|big ?c|lotte|aeon|mega|intimex|annam gourmet|tops|fresh|hapro|k\\+ ?mark|tự chọn|organica|metro|7[- ]eleven|circle k|mini ?stop",
);
/** "Siêu thị" is also said of shops for one thing. */
const ONE_THING = words("điện máy|media ?mart|pet|pet mart|thú cưng|phượt|mỹ nghệ|nội thất|vật liệu|điện thoại|mẹ và bé|sách");
const MALL = words(
  "trung tâm|tttm|\\p{L}*mart|mall|plaza|vincom|parkson|lotte|aeon|go!?|center|centre|square|takashimaya|diamond|department store|market|complex|chợ|garden|galleria|the loop|the box",
);
const DEPARTMENT_STORE = words("trung tâm thương mại|department store|plaza|mall|square|vincom|parkson|takashimaya|lotte|aeon|muji|bách hóa tổng hợp");

/** The animals of a zoo, each with a name plate on the map. */
const ANIMAL =
  /^công( việt nam)?$|^(sư tử|khỉ|hổ(?! quyền)|báo|voi|hươu|nai|ngựa|hà mã|cá sấu|vẹt|quạ|ngỗng|đà điểu|sáo|bồ câu|cu li|yểng|khu chim|cu ngói|gà|vượn|nhím|cầy|gấu|rắn|trăn|dê|cừu|queen cobra|elephants?|\d+ animals)( \p{L}+){0,3}$/iu;
/** What a passer-by wrote down, not a name. */
const NOTE = /\b(blocked|closed|illegal|entrance|hard to|crowd|per person|happening|start of hike|for free|snorkeling)\b|rào chắn|đóng cửa|^[\d\s.,+-]+$|@|(\d[ .-]?){9,}/iu;
const LONGEST = 60;

/** Where the plans are for Việt Nam the names are ones we know, so a place has to say what it is. */
const SAYS_SO: Record<string, RegExp> = {
  museum: MUSEUM,
  gallery: ART,
  arts_centre: ART,
  artwork: STATUE,
  marketplace: MARKET,
  supermarket: SUPERMARKET,
  mall: MALL,
  department_store: DEPARTMENT_STORE,
};
const LODGINGS = new Set(["hotel", "hostel", "guest_house", "bed_and_breakfast", "motel", "chalet"]);

/** Whether the name shows that a place is not what the map calls it. `inVietnam`: the trip is there. */
export function isMisfiled(sort: string, called: string, inVietnam: boolean): boolean {
  const name = called.normalize("NFC").trim();
  if (!name) return false;
  if (!inVietnam) {
    const says = LODGINGS.has(sort) ? STAYS : sort === "convenience" ? SHOP : SAYS_SO[sort];
    return NOTE.test(name) || (sort !== "viewpoint" && EATERY_ABROAD.test(name) && !says?.test(name));
  }
  const other = EATERY.test(name) || SERVICE.test(name);
  if (LODGINGS.has(sort)) return other && !STAYS.test(name);
  if (name.length > LONGEST || NOTE.test(name)) return true;
  switch (sort) {
    case "convenience":
      return (other || LODGING.test(name)) && !SHOP.test(name) && !/24|mart|gs ?25/i.test(name);
    case "supermarket":
      return !SUPERMARKET.test(name) || ONE_THING.test(name);
    case "museum":
      // One of coffee is a museum all the same.
      return !MUSEUM.test(name);
    case "attraction":
      if (/^(chợ|làng|phố|nhà hát|vườn|cáp treo|bia)(?!\p{L})/iu.test(name)) return false;
      return ANIMAL.test(name) || other || LODGING.test(name) || SHOP.test(name);
    case "artwork":
      if (/^tượng(?!\p{L})/iu.test(name)) return false;
      return !STATUE.test(name) || other || LODGING.test(name) || SHOP.test(name);
    default:
      return Object.hasOwn(SAYS_SO, sort) && !SAYS_SO[sort].test(name);
  }
}
