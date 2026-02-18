"""House music subgenre definitions, search keywords, and seed artists."""

SUBGENRES = {
    "deep": {
        "name": "Deep House",
        "search_keywords": ["deep house"],
        "seed_artists": [
            "Larry Heard",
            "Kerri Chandler",
            "Maya Jane Coles",
            "Disclosure",
        ],
        "playlist_keywords": ["deep house", "deep house mix"],
    },
    "tech": {
        "name": "Tech House",
        "search_keywords": ["tech house"],
        "seed_artists": [
            "Fisher",
            "Chris Lake",
            "Green Velvet",
            "Patrick Topping",
        ],
        "playlist_keywords": ["tech house", "tech house 2026"],
    },
    "progressive": {
        "name": "Progressive House",
        "search_keywords": ["progressive house"],
        "seed_artists": [
            "Sasha",
            "John Digweed",
            "Hernan Cattaneo",
            "Guy J",
        ],
        "playlist_keywords": ["progressive house", "prog house"],
    },
    "acid": {
        "name": "Acid House",
        "search_keywords": ["acid house"],
        "seed_artists": [
            "Phuture",
            "DJ Pierre",
            "Hardfloor",
            "Josh Wink",
        ],
        "playlist_keywords": ["acid house", "acid house classics"],
    },
    "afro": {
        "name": "Afro House",
        "search_keywords": ["afro house"],
        "seed_artists": [
            "Black Coffee",
            "Culoe De Song",
            "Enoo Napa",
            "Da Capo",
        ],
        "playlist_keywords": ["afro house", "afro house 2026"],
    },
    "electro": {
        "name": "Electro House",
        "search_keywords": ["electro house"],
        "seed_artists": [
            "Justice",
            "Boys Noize",
            "Gesaffelstein",
            "Knife Party",
        ],
        "playlist_keywords": ["electro house", "electro house bangers"],
    },
    "future": {
        "name": "Future House",
        "search_keywords": ["future house"],
        "seed_artists": [
            "Tchami",
            "Oliver Heldens",
            "Don Diablo",
            "Curbi",
        ],
        "playlist_keywords": ["future house", "future house 2026"],
    },
    "chicago": {
        "name": "Chicago House",
        "search_keywords": ["chicago house"],
        "seed_artists": [
            "Frankie Knuckles",
            "Marshall Jefferson",
            "Ron Hardy",
            "Mr. Fingers",
        ],
        "playlist_keywords": ["chicago house", "chicago house classics"],
    },
}

ALL_GENRE = {
    "name": "House Music",
    "search_keywords": ["house music", "house"],
    "seed_artists": [],
    "playlist_keywords": ["house music", "house mix"],
}

# Terms used to identify house/electronic artists from Spotify genre tags
HOUSE_GENRE_TERMS = [
    "house",
    "techno",
    "electronic",
    "dance",
    "edm",
    "club",
    "deep",
    "tech house",
    "electronica",
    "disco",
]


def get_genre_config(genre_key):
    """Return the config dict for a genre key, or ALL_GENRE for 'all'."""
    if genre_key == "all":
        return ALL_GENRE
    return SUBGENRES.get(genre_key, ALL_GENRE)


def get_search_queries(genre_key, user_query=""):
    """Build a list of Spotify search query strings for a given genre.

    If user_query is provided, combines it with genre keywords.
    Otherwise, returns genre keywords and seed artist names as queries.
    """
    config = get_genre_config(genre_key)

    if user_query:
        return [f"{user_query} {kw}" for kw in config["search_keywords"]]

    queries = list(config["search_keywords"])
    queries.extend(config["seed_artists"])
    return queries


def get_all_genre_keys():
    """Return sorted list of valid genre keys."""
    return sorted(SUBGENRES.keys())


def filter_house_artists(artists):
    """Filter a list of artist dicts to those with house/electronic genre tags.

    Each artist dict should have a 'genres' field (list of strings from Spotify).
    """
    filtered = []
    for artist in artists:
        artist_genres = " ".join(artist.get("genres", [])).lower()
        if any(term in artist_genres for term in HOUSE_GENRE_TERMS):
            filtered.append(artist)
    return filtered
