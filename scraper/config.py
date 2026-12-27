"""Centralized configuration for the anime-news-hub scraper pipeline."""

import base64
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "public" / "data"
NEWS_JSON_PATH = DATA_DIR / "news.json"
LATEST_JSON_PATH = DATA_DIR / "latest.json"
FEED_JSON_PATH = DATA_DIR / "feed.json"
ARCHIVE_DIR = DATA_DIR / "archive"
ARCHIVE_INDEX_PATH = DATA_DIR / "archive-index.json"
POSTER_CACHE_PATH = DATA_DIR / "poster_cache.json"
TRANSLATION_CACHE_PATH = DATA_DIR / "translation_cache.json"
TRANSLATION_CACHE_MAX_ENTRIES = 2000

REQUEST_TIMEOUT = 12
MAX_WORKERS = 8
MAX_ARTICLES = 300
LATEST_LIMIT = 30
FEED_LIMIT = 250
MAX_TRANSLATIONS_PER_RUN = 48
MAX_DELTA_TRANSLATIONS = 40
BATCH_SIZE = 8
TITLE_SIMILARITY_THRESHOLD = 0.65
MAX_ANILIST_LOOKUPS = 40
MAX_ARTICLE_AGE_SECONDS = 72 * 3600

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
GROQ_MODEL_PRIORITY = ("gpt-oss", "llama")
GROQ_TEMPERATURE = 0.3
GROQ_MAX_RETRIES = 3
GROQ_BATCH_DELAY = 2.5
GROQ_BATCH_TIMEOUT = 30
CIRCUIT_BREAKER_THRESHOLD = 3

CATEGORIES: tuple[str, ...] = (
    "anime",
    "manga",
    "manhwa",
    "donghua",
    "novel",
    "general",
)

CANONICAL_GENRES: tuple[str, ...] = (
    "Action",
    "Romance",
    "Fantasy",
    "Mystery",
    "Drama",
    "Adventure",
    "Sci-Fi",
    "Comedy",
    "Horror",
    "Slice of Life",
    "Supernatural",
    "Psychological",
    "Sports",
    "Isekai",
    "Mahou Shoujo",
    "Mecha",
    "Music",
    "Thriller",
)

CANONICAL_DEMOGRAPHICS: tuple[str, ...] = (
    "Shounen",
    "Shoujo",
    "Seinen",
    "Josei",
)

DEMOGRAPHIC_MAP: dict[str, str] = {
    "shounen": "Shounen",
    "shonen": "Shounen",
    "shoujo": "Shoujo",
    "shojo": "Shoujo",
    "seinen": "Seinen",
    "josei": "Josei",
}

DEMOGRAPHIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Shounen": (
        "shounen", "shonen", "shonen jump", "weekly shonen", "black clover",
        "blue box", "kagurabachi", "sakamoto days", "dandadan", "jujutsu kaisen",
        "demon slayer", "my hero academia", "chainsaw man", "one piece",
        "bleach", "naruto", "dragon ball", "hunter x hunter", "dr. stone",
        "شونين",
    ),
    "Shoujo": (
        "shoujo", "shojo", "fruits basket", "kimi ni todoke", "skip beat",
        "cardcaptor sakura", "sailor moon", "ouran high school",
        "شوجو",
    ),
    "Seinen": (
        "seinen", "berserk", "vinland saga", "vagabond", "kingdom",
        "dorohedoro", "golden kamuy", "made in abyss", "kaguya-sama",
        "oshi no ko", "tokyo ghoul", "bocchi the rock", "frieren",
        "سينين",
    ),
    "Josei": (
        "josei", "chihayafuru", "nodame cantabile", "paradise kiss",
        "honey and clover", "kuragehime", "princess jellyfish",
        "جوسي",
    ),
}

ANILIST_GENRE_MAP: dict[str, str] = {
    "action": "Action",
    "romance": "Romance",
    "fantasy": "Fantasy",
    "mystery": "Mystery",
    "drama": "Drama",
    "adventure": "Adventure",
    "sci-fi": "Sci-Fi",
    "mecha": "Mecha",
    "comedy": "Comedy",
    "horror": "Horror",
    "slice of life": "Slice of Life",
    "supernatural": "Supernatural",
    "psychological": "Psychological",
    "thriller": "Thriller",
    "sports": "Sports",
    "isekai": "Isekai",
    "mahou shoujo": "Mahou Shoujo",
    "magical girl": "Mahou Shoujo",
    "music": "Music",
}

GENRE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Action": (
        "action", "battle", "fight", "combat", "war", "sword", "martial arts",
        "shonen", "shounen", "assassin", "ninja", "samurai", "hero", "villain",
        "demon slayer", "jujutsu", "chainsaw", "bleach", "naruto", "one piece",
        "أكشن", "قتال", "معركة", "حرب", "سيف", "فنون قتالية", "بطل", "نينجا",
    ),
    "Romance": (
        "romance", "romantic", "love", "dating", "couple", "wedding", "marriage",
        "shojo", "shoujo", "romcom", "rom-com", "heartbreak", "confession",
        "girlfriend", "boyfriend", "bride", "في الحب", "رومانسي", "رومانسية",
        "حب", "زواج", "علاقة", "شوجو",
    ),
    "Fantasy": (
        "fantasy", "magic", "magical", "wizard", "mage", "witch", "dragon",
        "elf", "dungeon", "kingdom", "demon lord", "guild", "alchemy", "spell",
        "frieren", "re:zero", "فانتازيا", "خيال", "سحر", "تنين", "مملكة", "زنزانة",
    ),
    "Mystery": (
        "mystery", "detective", "investigation", "crime", "murder", "clue",
        "conan", "case", "secret", "conspiracy", "enigma", "suspense",
        "غموض", "تحقيق", "محقق", "جريمة", "لغز", "أسرار",
    ),
    "Drama": (
        "drama", "dramatic", "tragedy", "emotional", "family", "coming of age",
        "struggle", "loss", "grief", "music", "idol", "band", "stage",
        "دراما", "مأساة", "عاطفي", "عائلة", "موسيقى", "آيدول",
    ),
    "Adventure": (
        "adventure", "journey", "quest", "explore", "exploration", "voyage",
        "travel", "expedition", "treasure", "pirate", "world", "frontier",
        "مغامرة", "مغامرات", "رحلة", "استكشاف", "كنز",
    ),
    "Sci-Fi": (
        "sci-fi", "science fiction", "mecha", "robot", "gundam", "cyberpunk",
        "space", "alien", "futuristic", "ai", "virtual reality", "vr", "android",
        "time travel", "dystopia", "خيال علمي", "ميكا", "روبوت", "فضاء", "مستقبل",
    ),
    "Comedy": (
        "comedy", "comedic", "funny", "humor", "humour", "parody", "gag",
        "sitcom", "hilarious", "romcom", "rom-com", "slapstick",
        "كوميديا", "كوميدي", "مضحك", "فكاهة", "ساخر",
    ),
    "Horror": (
        "horror", "scary", "zombie", "vampire", "ghost", "haunted", "curse",
        "cursed", "gore", "macabre", "nightmare", "junji ito", "monster",
        "رعب", "مخيف", "زومبي", "مصاص دماء", "شبح", "لعنة", "كابوس",
    ),
    "Slice of Life": (
        "slice of life", "daily life", "everyday", "school life", "high school",
        "club", "cooking", "food", "cafe", "iyashikei", "relaxing", "cozy",
        "شريحة من الحياة", "حياة يومية", "مدرسة", "نادي", "طبخ", "مقهى",
    ),
    "Supernatural": (
        "supernatural", "spirit", "spirits", "yokai", "youkai", "exorcist",
        "demon", "angel", "shinigami", "occult", "paranormal", "psychic",
        "خارق للطبيعة", "أرواح", "يوكاي", "طارد أرواح", "شيطان", "شينيغامي",
    ),
    "Psychological": (
        "psychological", "mind game", "thriller", "mental", "trauma", "insanity",
        "death note", "manipulation", "survival game", "dark", "dystopian",
        "نفسي", "إثارة", "تشويق", "تلاعب", "لعبة بقاء", "مظلم",
    ),
    "Sports": (
        "sports", "sport", "soccer", "football", "basketball", "baseball",
        "volleyball", "tennis", "boxing", "swimming", "cycling", "haikyuu",
        "blue lock", "slump", "tournament", "championship", "athlete",
        "رياضة", "رياضي", "كرة قدم", "كرة سلة", "كرة طائرة", "ملاكمة", "بطولة",
    ),
    "Isekai": (
        "isekai", "reincarnated", "reincarnation", "another world",
        "transported to another world", "villainess", "overpowered", "cheat skill",
        "slime", "mushoku", "konosuba", "overlord", "solo leveling",
        "إيسيكاي", "عالم آخر", "تجسيد", "تناسخ",
    ),
    "Mahou Shoujo": (
        "mahou shoujo", "magical girl", "magical girls", "precure", "pretty cure",
        "sailor moon", "madoka magica", "cardcaptor sakura",
        "فتيات سحريات", "فتاة سحرية",
    ),
    "Mecha": (
        "mecha", "gundam", "mobile suit", "evangelion", "code geass",
        "macross", "gurren lagann", "giant robot",
        "ميكا",
    ),
    "Music": (
        "music video", "music project", "anime music", "theme song",
        "opening theme", "ending theme", "soundtrack", "original soundtrack",
        "ost", "tribute album", "concert", "idol group",
        "موسيقى", "أغنية الشارة", "مقطع موسيقي",
    ),
    "Thriller": (
        "thriller", "psychological thriller", "survival game", "mind game",
        "suspense", "cat-and-mouse",
        "إثارة", "تشويق",
    ),
}

NSFW_KEYWORDS: tuple[str, ...] = (
    "nsfw",
    "18+",
    "r-18",
    "r18",
    "sexual",
    "nudity",
    "explicit",
    "hentai",
    "ecchi",
    "lewd",
    "erotic",
    "erotica",
    "uncensored",
    "doujinshi",
    "إباحي",
    "للكبار",
)

DONGHUA_KEYWORDS: tuple[str, ...] = (
    "donghua",
    "chinese anime",
    "chinese animation",
    "chinese animated",
    "guoman",
    "manhua",
    "bilibili",
    "tencent video",
    "tencent",
    "iqiyi",
    "youku",
    "link click",
    "heaven official's blessing",
    "tianguan cifu",
    "mdzs",
    "mo dao zu shi",
    "lord of mysteries",
    "battle through the heavens",
    "soul land",
    "swallowed star",
    "renegade immortal",
    "spare me, great lord",
    "daily life of the immortal king",
    "دونغهوا",
    "أنمي صيني",
    "رسوم متحركة صينية",
    "مانهوا صينية",
    "بيليبيلي",
)

NOVEL_KEYWORDS: tuple[str, ...] = (
    "light novel",
    "light novels",
    "web novel",
    "web novels",
    "webnovel",
    "ranobe",
    "syosetsu",
    "shousetsu",
    "j-novel club",
    "j-novel",
    "yen press",
    "yen on",
    "seven seas",
    "novel adaptation",
    "novel series",
    "novel volume",
    "novel release",
    "رواية خفيفة",
    "روايات خفيفة",
    "رواية ويب",
    "روايات ويب",
    "لايت نوفل",
    "ويب نوفل",
    "نوفل",
)

MANHWA_KEYWORDS: tuple[str, ...] = (
    "manhwa",
    "webtoon",
    "korean",
    "solo leveling",
    "tower of god",
    "omniscient reader",
    "kakao",
    "naver",
    "tapas",
    "tappytoon",
    "lezhin",
    "مانهوا",
    "ويب تون",
)

MANGA_KEYWORDS: tuple[str, ...] = (
    "manga",
    "chapter",
    "volume",
    "viz media",
    "kodansha",
    "shonen jump",
    "mangaplus",
    "seinen",
    "shojo",
    "tankobon",
    "مانغا",
    "مانجا",
)

ANIME_KEYWORDS: tuple[str, ...] = (
    "anime",
    "episode",
    "season",
    "cour",
    "ova",
    "ona",
    "crunchyroll",
    "mappa",
    "ufotable",
    "toei",
    "kyoto animation",
    "madhouse",
    "a-1 pictures",
    "cloverworks",
    "wit studio",
    "أنمي",
    "انمي",
    "حلقة",
    "موسم",
)

OTAKU_KEYWORDS: tuple[str, ...] = (
    "anime", "manga", "manhwa", "manhua", "donghua", "webtoon",
    "light novel", "web novel", "isekai", "shonen", "seinen", "shojo",
    "ova", "cour", "episodic", "episode",
    "crunchyroll", "anilist", "myanimelist", "mal", "bilibili", "j-novel",
    "shueisha", "kodansha", "kadokawa", "mappa", "ufotable", "toei",
    "yen press", "seven seas", "viz media",
    "أنمي", "انمي", "مانغا", "مانجا", "مانهوا", "دونغهوا", "رواية خفيفة", "ويب تون",
    "نوفل", "لايت نوفل", "رواية", "موسم", "حلقة",
)

NON_OTAKU_KEYWORDS: tuple[str, ...] = (
    "witcher", "star wars", "marvel", "dc comics", "x-men", "doctor doom", "thanos", "ultron",
    "sony", "ps5", "playstation", "xbox", "steam", "pc game", "sonic", "cyberpunk",
    "avengers", "doomsday", "robert downey", "keanu reeves", "capcom", "resident evil",
    "sanrio", "hello kitty", "wolverine", "polygon", "kenner", "gta", "naughty dog",
    "fantastic four", "spider-man", "batman", "superman", "justice league", "mcu",
    "game awards", "tga", "game of the year", "nintendo", "switch", "zelda",
    "persona", "final fantasy", "dragon quest", "elden ring", "fromsoftware",
    "armored core", "silksong", "hollow knight", "metroid", "pokemon", "pokémon",
    "digimon", "yugioh", "yu-gi-oh", "magic the gathering", "mtg", "dungeons & dragons",
    "critical role", "baldur's gate", "skyrim", "fallout", "elder scrolls",
    "call of duty", "battlefield", "apex legends", "fortnite", "valorant",
    "league of legends", "dota", "counter-strike", "cs2", "cs:go",
    "overwatch", "rocket league", "minecraft", "roblox", "among us",
    "god of war", "horizon", "last of us", "uncharted", "ghost of tsushima",
    "spiderman", "miles morales", "ratchet", "clank", "demon's souls",
    "returnal", "deathloop", "prey", "dishonored", "dishonored 2",
    "hitman", "assassin's creed", "far cry", "watch dogs", "division",
    "rainbow six", "siege", "destiny", "destiny 2", "halo", "gears of war",
    "forza", "gran turismo", "need for speed", "burnout", "f1", "fia",
    "madden", "fifa", "ea sports", "2k", "nba 2k", "mlb the show",
    "street fighter", "tekken", "guilty gear", "blazblue", "king of fighters",
    "smash bros", "super smash", "pikmin", "kirby", "donkey kong",
    "metroid prime", "metroid dread", "pokemon scarlet", "pokemon violet",
    "pokemon legends", "pokemon arceus", "pokémon scarlet", "pokémon violet",
)

GOOGLE_IMAGE_DOMAINS: tuple[str, ...] = (
    "googleusercontent.com",
    "gstatic.com",
    "google.com",
    "lh3.googleusercontent.com",
)

HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
}

RSS_SOURCES: list[tuple[str, str, str | None, str]] = [
    # --- Anime (5 RSS + 1 AniList GraphQL = 6) ---
    ("https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us", "Anime News Network", None, "anime"),
    (
        "https://news.google.com/rss/search?q=site:crunchyroll.com/news&hl=en-US&gl=US&ceid=US:en",
        "Crunchyroll News",
        None,
        "anime",
    ),
    ("https://myanimelist.net/rss/news.xml", "MyAnimeList", None, "anime"),
    ("https://animecorner.me/feed/", "Anime Corner", None, "anime"),
    (
        "https://anitrendz.net/news/feed/",
        "Anime Trending",
        "https://news.google.com/rss/search?q=site:anitrendz.net&hl=en-US&gl=US&ceid=US:en",
        "anime",
    ),
    # --- Manga (5 RSS) ---
    ("https://mangabookshelf.com/feed/", "Manga Bookshelf", None, "manga"),
    (
        "https://news.google.com/rss/search?q=site:animenewsnetwork.com/news+manga&hl=en-US&gl=US&ceid=US:en",
        "ANN Manga",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=site:myanimelist.net/news+manga&hl=en-US&gl=US&ceid=US:en",
        "MAL Manga",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=site:viz.com/blog+OR+site:viz.com/news&hl=en-US&gl=US&ceid=US:en",
        "VIZ Media News",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=site:kodansha.us&hl=en-US&gl=US&ceid=US:en",
        "Kodansha News",
        None,
        "manga",
    ),
    # --- Manhwa (4 RSS + 1 AniList GraphQL = 5) ---
    (
        "https://news.google.com/rss/search?q=%22Naver+Webtoon%22+OR+%22Kakao+Webtoon%22+OR+%22manhwa%22&hl=en-US&gl=US&ceid=US:en",
        "Korean Webtoon News",
        None,
        "manhwa",
    ),
    (
        "https://news.google.com/rss/search?q=site:webtoons.com+OR+%22WEBTOON%22+manhwa+OR+adaptation&hl=en-US&gl=US&ceid=US:en",
        "WEBTOON News",
        None,
        "manhwa",
    ),
    (
        "https://news.google.com/rss/search?q=site:tapas.io+OR+%22Tapas%22+manhwa+OR+webtoon&hl=en-US&gl=US&ceid=US:en",
        "Tapas News",
        None,
        "manhwa",
    ),
    (
        "https://news.google.com/rss/search?q=site:reddit.com/r/manhwa+news+OR+announcement&hl=en-US&gl=US&ceid=US:en",
        "Manhwa Community Feed",
        None,
        "manhwa",
    ),
    # --- Donghua (3 RSS + 1 AniList GraphQL = 4) ---
    (
        "https://news.google.com/rss/search?q=donghua+anime+OR+chinese+anime&hl=en-US&gl=US&ceid=US:en",
        "Donghua News",
        None,
        "donghua",
    ),
    (
        "https://news.google.com/rss/search?q=donghua+review+OR+%22donghua+anime%22&hl=en-US&gl=US&ceid=US:en",
        "Donghua Reviews",
        None,
        "donghua",
    ),
    (
        "https://news.google.com/rss/search?q=site:reddit.com/r/Donghua+news+OR+trailer&hl=en-US&gl=US&ceid=US:en",
        "Donghua Community Feed",
        None,
        "donghua",
    ),
    # --- Novels (4 RSS + AniList Novel Releases merged into Light Novel Releases = 4) ---
    (
        "https://news.google.com/rss/search?q=site:j-novel.club+OR+%22J-Novel+Club%22&hl=en-US&gl=US&ceid=US:en",
        "J-Novel Club",
        None,
        "novel",
    ),
    (
        "https://news.google.com/rss/search?q=site:yenpress.com/news&hl=en-US&gl=US&ceid=US:en",
        "Yen Press",
        None,
        "novel",
    ),
    (
        "https://sevenseasentertainment.com/feed/",
        "Seven Seas Entertainment",
        "https://news.google.com/rss/search?q=site:sevenseasentertainment.com+OR+%22Seven+Seas%22+manga+OR+novel&hl=en-US&gl=US&ceid=US:en",
        "novel",
    ),
    (
        "https://news.google.com/rss/search?q=site:reddit.com/r/LightNovels+news+OR+license&hl=en-US&gl=US&ceid=US:en",
        "Light Novel Releases",
        None,
        "novel",
    ),
]


def build_placeholder_svg(label: str, accent: str, secondary: str) -> str:
    """Build a base64-encoded SVG placeholder image for a category."""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450">'
        f"<defs>"
        f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#0b1120"/>'
        f'<stop offset="55%" stop-color="#162032"/>'
        f'<stop offset="100%" stop-color="{secondary}"/>'
        f"</linearGradient>"
        f"</defs>"
        f'<rect width="800" height="450" fill="url(#g)"/>'
        f'<circle cx="680" cy="95" r="120" fill="{accent}" fill-opacity="0.12"/>'
        f'<circle cx="130" cy="370" r="150" fill="{accent}" fill-opacity="0.08"/>'
        f'<rect x="330" y="160" width="140" height="8" rx="4" fill="{accent}" fill-opacity="0.7"/>'
        f'<text x="400" y="235" text-anchor="middle" fill="#e2e8f0" '
        f'font-family="sans-serif" font-size="42" font-weight="700" letter-spacing="4">{label}</text>'
        f'<text x="400" y="278" text-anchor="middle" fill="#94a3b8" '
        f'font-family="sans-serif" font-size="18" letter-spacing="2">OTAKU NEWS HUB</text>'
        f"</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


CATEGORY_PLACEHOLDERS: dict[str, str] = {
    "anime": build_placeholder_svg("ANIME", "#38bdf8", "#0c4a6e"),
    "manga": build_placeholder_svg("MANGA", "#10b981", "#064e3b"),
    "manhwa": build_placeholder_svg("MANHWA", "#ec4899", "#4c1d95"),
    "donghua": build_placeholder_svg("DONGHUA", "#8b5cf6", "#4c1d95"),
    "novel": build_placeholder_svg("NOVEL", "#f59e0b", "#92400e"),
    "general": build_placeholder_svg("OTAKU NEWS", "#64748b", "#1e293b"),
    "light-novel": build_placeholder_svg("LIGHT NOVEL", "#14b8a6", "#166534"),
    "web-novel": build_placeholder_svg("WEB NOVEL", "#06b6d4", "#197462"),
}
