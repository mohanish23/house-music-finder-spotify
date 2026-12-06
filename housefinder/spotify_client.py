"""Spotipy wrapper for authentication, search, and playlist operations."""

import os
import random

import requests as _requests
from dotenv import load_dotenv
import spotipy
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

from housefinder import snapshots
from housefinder.genres import (
    filter_house_artists,
    get_genre_config,
    get_search_queries,
    SUBGENRES,
)

# Ordered section names — must match playlist names in the user's Spotify library
SET_SECTIONS = ["Openers", "Risers", "Bangers", "Fillers", "Closer"]

# Proportion of total set time allocated to each section
_SECTION_PROPORTIONS = {
    "Openers": 0.15,
    "Risers":  0.20,
    "Bangers": 0.35,
    "Fillers": 0.15,
    "Closer":  0.15,
}

SCOPES = " ".join([
    "user-library-read",
    "playlist-read-private",
    "playlist-read-collaborative",
    "user-top-read",
    "user-read-private",      # required for market resolution on playlist track endpoints
    "playlist-modify-public",
    "playlist-modify-private",
])


class HouseFinderError(Exception):
    """Custom exception for HouseFinder errors."""


class HouseFinderClient:
    """Wrapper around spotipy.Spotify with house-music-specific methods."""

    def __init__(self):
        load_dotenv()

        client_id = os.getenv("SPOTIPY_CLIENT_ID")
        client_secret = os.getenv("SPOTIPY_CLIENT_SECRET")
        redirect_uri = os.getenv("SPOTIPY_REDIRECT_URI", "http://localhost:8888/callback")

        if not client_id or not client_secret:
            raise HouseFinderError(
                "Missing Spotify credentials. Set SPOTIPY_CLIENT_ID and "
                "SPOTIPY_CLIENT_SECRET in your .env file or environment."
            )

        auth_manager = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=SCOPES,
            open_browser=False,
            cache_path=".cache",
        )

        # Check if we have a cached token; if not, run the manual auth flow.
        if not auth_manager.cache_handler.get_cached_token():
            self._manual_auth(auth_manager)

        self.sp = spotipy.Spotify(auth_manager=auth_manager)
        try:
            self.sp.me()
        except SpotifyOauthError:
            # Refresh token expired (Spotify's 6-month cap) or otherwise
            # invalid_grant: discard the stale token and re-authenticate.
            # See https://developer.spotify.com/blog/2026-06-18-refresh-token-expiration
            if os.path.exists(".cache"):
                os.remove(".cache")
            self._manual_auth(auth_manager)
            self.sp.me()
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Spotify authentication failed: {e}")

    @staticmethod
    def _manual_auth(auth_manager):
        """Manual auth flow: user opens the URL and pastes the redirect back."""
        auth_url = auth_manager.get_authorize_url()
        print(f"\nOpen this URL in your browser:\n{auth_url}\n")
        print("After clicking Agree, your browser will show an error page.")
        print("Copy the ENTIRE URL from the address bar and paste it below.\n")
        response_url = input("Paste URL here: ").strip()
        code = auth_manager.parse_response_code(response_url)
        auth_manager.get_access_token(code)

    # --- Search ---

    def search_tracks(self, query, limit=10, offset=0):
        """Search for tracks. Returns normalized list of track dicts."""
        try:
            results = self.sp.search(
                q=query, type="track", limit=min(limit, 10), offset=offset
            )
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Search failed: {e}")

        return [
            {
                "id": t["id"],
                "name": t["name"],
                "artists": ", ".join(a["name"] for a in t["artists"]),
                "album": t["album"]["name"],
                "uri": t["uri"],
                "url": t["external_urls"].get("spotify", ""),
            }
            for t in results["tracks"]["items"]
        ]

    def search_artists(self, query, limit=10):
        """Search for artists. Returns normalized list of artist dicts."""
        try:
            results = self.sp.search(q=query, type="artist", limit=min(limit, 10))
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Search failed: {e}")

        # Note: artist search results no longer include followers/genres/popularity
        # under Spotify's current API policy; default them so callers keep working.
        return [
            {
                "id": a["id"],
                "name": a["name"],
                "genres": a.get("genres", []),
                "followers": (a.get("followers") or {}).get("total", 0),
                "uri": a["uri"],
                "url": a["external_urls"].get("spotify", ""),
            }
            for a in results["artists"]["items"]
            if a
        ]

    def search_playlists(self, query, limit=10):
        """Search for playlists. Returns normalized list of playlist dicts."""
        try:
            results = self.sp.search(q=query, type="playlist", limit=min(limit, 10))
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Search failed: {e}")

        # Note: playlist search results may contain null entries, and the track
        # count moved from 'tracks.total' to 'items.total' in the current API.
        return [
            {
                "id": p["id"],
                "name": p["name"],
                "owner": (p.get("owner") or {}).get("display_name", "?"),
                "tracks": (p.get("tracks") or p.get("items") or {}).get("total", 0),
                "uri": p["uri"],
                "url": p["external_urls"].get("spotify", ""),
            }
            for p in results["playlists"]["items"]
            if p
        ]

    # --- User data ---

    def get_user_top_artists(self, time_range="medium_term", limit=20):
        """Fetch user's top artists."""
        try:
            results = self.sp.current_user_top_artists(
                time_range=time_range, limit=limit
            )
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to fetch top artists: {e}")

        return [
            {
                "id": a["id"],
                "name": a["name"],
                "genres": a.get("genres", []),
                "uri": a["uri"],
            }
            for a in results["items"]
        ]

    def get_current_user_id(self):
        """Return the current user's Spotify ID."""
        try:
            return self.sp.me()["id"]
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to fetch user profile: {e}")

    def get_user_playlists(self):
        """Fetch all playlists from the current user's library (paginated)."""
        playlists = []
        try:
            results = self.sp.current_user_playlists(limit=50)
            while results:
                playlists.extend(results["items"])
                results = self.sp.next(results) if results["next"] else None
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to fetch playlists: {e}")
        return playlists

    def _get_playlist_tracks_recent(self, playlist_id, n=20):
        """Return the n most recently added tracks from a playlist, with duration.

        Uses direct HTTP calls to /playlists/{id} because spotipy's playlist_tracks()
        hits /playlists/{id}/tracks which returns 403 under Spotify's current API policy.
        The /playlists/{id} response embeds items under the 'items' key using the new
        format where each item's track data is in item['item'] (not item['track']).
        """
        token = self.sp.auth_manager.get_cached_token()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        tracks = []

        # Fetch first page via /playlists/{id}
        url = f"https://api.spotify.com/v1/playlists/{playlist_id}"
        try:
            resp = _requests.get(url, headers=headers, timeout=10)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            raise HouseFinderError(f"Failed to fetch playlist: {e}")

        items_container = data.get("items", {})
        page_items = items_container.get("items", [])
        next_url = items_container.get("next")

        def _parse_item(item):
            track = item.get("item") or item.get("track")  # new format uses 'item'
            if not track or not track.get("id") or item.get("is_local"):
                return None
            return {
                "id": track["id"],
                "name": track["name"],
                "artists": ", ".join(a["name"] for a in track.get("artists", [])),
                "album": track.get("album", {}).get("name", ""),
                "uri": track["uri"],
                "url": track.get("external_urls", {}).get("spotify", ""),
                "duration_ms": track.get("duration_ms", 0),
                "added_at": item.get("added_at", ""),
            }

        for item in page_items:
            parsed = _parse_item(item)
            if parsed:
                tracks.append(parsed)

        # Follow pagination if needed (unlikely for small playlists but correct)
        try:
            while next_url:
                resp = _requests.get(next_url, headers=headers, timeout=10)
                resp.raise_for_status()
                page = resp.json()
                for item in page.get("items", []):
                    parsed = _parse_item(item)
                    if parsed:
                        tracks.append(parsed)
                next_url = page.get("next")
        except Exception as e:
            raise HouseFinderError(f"Failed to fetch playlist page: {e}")

        tracks.sort(key=lambda t: t["added_at"], reverse=True)
        return tracks[:n]

    def build_weekly_set(self, target_minutes=60):
        """Build a structured set from the latest tracks across the 5 section playlists.

        Finds playlists named Openers, Risers, Bangers, Fillers, Closers in the
        user's library, pulls the most recently added tracks from each, and
        selects enough to fill each section's time budget within target_minutes.

        Returns a dict mapping section name -> ordered list of track dicts.
        """
        target_ms = target_minutes * 60 * 1000

        # Locate the 5 playlists by name (case-insensitive fallback)
        all_playlists = self.get_user_playlists()
        playlist_map = {p["name"]: p["id"] for p in all_playlists}
        lower_map = {p["name"].lower(): p["id"] for p in all_playlists}
        for section in SET_SECTIONS:
            if section not in playlist_map and section.lower() in lower_map:
                playlist_map[section] = lower_map[section.lower()]

        missing = [s for s in SET_SECTIONS if s not in playlist_map]
        if missing:
            raise HouseFinderError(
                f"Could not find playlist(s): {', '.join(missing)}. "
                "Make sure you have playlists named Openers, Risers, Bangers, Fillers, and Closer."
            )

        set_tracks = {}
        for section in SET_SECTIONS:
            budget_ms = int(_SECTION_PROPORTIONS[section] * target_ms)
            recent = self._get_playlist_tracks_recent(playlist_map[section], n=20)
            selected = []
            total = 0
            for track in recent:
                selected.append(track)
                total += track["duration_ms"]
                if total >= budget_ms:
                    break
            set_tracks[section] = selected

        return set_tracks

    # --- Playlist operations ---

    def create_playlist(self, name, description="", public=True):
        """Create a new playlist for the current user via POST /me/playlists."""
        try:
            result = self.sp._post(
                "me/playlists",
                payload={
                    "name": name,
                    "description": description,
                    "public": public,
                },
            )
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to create playlist: {e}")

        return {
            "id": result["id"],
            "name": result["name"],
            "url": result["external_urls"].get("spotify", ""),
        }

    def add_tracks_to_playlist(self, playlist_id, track_uris, snapshot=True):
        """Add tracks to a playlist via POST /playlists/{id}/items.

        Auto-snapshots the playlist first so the change can be rolled back
        with `housefinder restore`.
        """
        if snapshot:
            self.snapshot_playlist(playlist_id, reason="before add")
        try:
            for i in range(0, len(track_uris), 100):
                batch = track_uris[i : i + 100]
                self.sp._post(
                    f"playlists/{playlist_id}/items",
                    payload={"uris": batch},
                )
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to add tracks to playlist: {e}")

    # --- Playlist snapshots & safe writes ---

    def get_playlist_tracks(self, playlist_id):
        """Return ALL tracks of a playlist in playlist order (not recency)."""
        tracks = []
        try:
            results = self.sp.playlist_items(
                playlist_id, additional_types=("track",), limit=100
            )
            while results:
                for item in results.get("items", []):
                    t = item.get("item") or item.get("track")
                    if not t or not t.get("id") or item.get("is_local"):
                        continue
                    tracks.append(
                        {
                            "id": t["id"],
                            "name": t["name"],
                            "artists": ", ".join(
                                a["name"] for a in t.get("artists", [])
                            ),
                            "uri": t["uri"],
                            "duration_ms": t.get("duration_ms", 0),
                            "added_at": item.get("added_at", ""),
                        }
                    )
                results = self.sp.next(results) if results.get("next") else None
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to fetch playlist tracks: {e}")
        return tracks

    def find_playlist(self, name):
        """Find a playlist in the user's library by name (case-insensitive).

        Returns {'id', 'name'} or raises HouseFinderError if not found.
        """
        for p in self.get_user_playlists():
            if p and p.get("name", "").strip().lower() == name.strip().lower():
                return {"id": p["id"], "name": p["name"]}
        raise HouseFinderError(f"No playlist named {name!r} in your library.")

    def snapshot_playlist(self, playlist_id, reason="manual"):
        """Save the playlist's current state to .snapshots/. Returns the path."""
        try:
            meta = self.sp.playlist(playlist_id)
            pl_name = meta.get("name", playlist_id)
        except spotipy.SpotifyException:
            pl_name = playlist_id
        tracks = self.get_playlist_tracks(playlist_id)
        return snapshots.save_snapshot(playlist_id, pl_name, tracks, reason=reason)

    def playlist_item_count(self, playlist_id):
        """Total items in a playlist as Spotify counts them (incl. local files)."""
        try:
            return self.sp.playlist_items(playlist_id, fields="total", limit=1).get("total", 0)
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to read playlist: {e}")

    def replace_playlist_items(self, playlist_id, track_uris, snapshot=True):
        """Replace a playlist's contents (destructive). Auto-snapshots first."""
        if snapshot:
            self.snapshot_playlist(playlist_id, reason="before replace")
        try:
            self.sp.playlist_replace_items(playlist_id, track_uris[:100])
            for i in range(100, len(track_uris), 100):
                self.sp.playlist_add_items(playlist_id, track_uris[i : i + 100])
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to replace playlist items: {e}")

    def restore_snapshot(self, snapshot_path):
        """Restore a playlist to a snapshot's track list.

        Saves a fresh safety snapshot of the current state first, so a
        restore can itself be undone.
        """
        data = snapshots.load_snapshot(snapshot_path)
        playlist_id = data["playlist_id"]
        uris = [t["uri"] for t in data["tracks"]]
        self.snapshot_playlist(playlist_id, reason="before restore")
        self.replace_playlist_items(playlist_id, uris, snapshot=False)
        return data

    # --- Discovery (replaces deprecated recommendations endpoint) ---

    def get_taste_profile(self):
        """Artists ranked by how often they appear in your taste playlists.

        Playlists come from HOUSEFINDER_TASTE_PLAYLISTS (comma-separated),
        default "Chiller,Next Set". Returns (artist_names, track_ids_you_have).
        """
        if getattr(self, "_taste", None) is not None:
            return self._taste
        names = os.getenv("HOUSEFINDER_TASTE_PLAYLISTS", "Chiller,Next Set").split(",")
        counts, have = {}, set()
        for pl_name in (n.strip() for n in names if n.strip()):
            try:
                pl = self.find_playlist(pl_name)
            except HouseFinderError:
                continue
            for t in self.get_playlist_tracks(pl["id"]):
                have.add(t["id"])
                for a in t["artists"].split(", "):
                    counts[a] = counts.get(a, 0) + 1
        ranked = sorted(counts, key=counts.get, reverse=True)
        self._taste = (ranked, have)
        return self._taste

    def discover_tracks(self, genre_key="all", limit=10, time_range="medium_term",
                        seed_artists=None, personalize=True):
        """Discover house music tracks using search-based strategies.

        Combines user listening history with genre-targeted searches
        to simulate the deprecated recommendations endpoint.
        """
        all_tracks = []
        already_have = set()

        # Strategy 1: Personalized — seed from the artists you actually save
        # in your taste playlists. (The old approach filtered top artists by
        # genre tags, which Spotify no longer returns, so it matched nothing.)
        if personalize and not seed_artists:
            try:
                artists, already_have = self.get_taste_profile()
            except HouseFinderError:
                artists = []
            if artists:
                # artist:"..." restricts results to tracks BY that artist; a
                # free-text "Enamour house" also matched e.g. "Enamorá" (pop).
                for name in random.sample(artists[:15], min(5, len(artists))):
                    safe = name.replace('"', "")
                    all_tracks.extend(self.search_tracks(f'artist:"{safe}"', limit=10))
            else:
                try:
                    top = self.get_user_top_artists(time_range=time_range, limit=20)
                    for artist in filter_house_artists(top)[:5]:
                        kw = get_genre_config(genre_key)["search_keywords"][0]
                        all_tracks.extend(self.search_tracks(f"{artist['name']} {kw}", limit=10))
                except HouseFinderError:
                    pass  # Fall through to genre-only search

        # Strategy 2: Seed-artist-based search
        if seed_artists:
            config = get_genre_config(genre_key)
            for artist_name in seed_artists[:3]:
                for kw in config["search_keywords"][:1]:
                    query = f"{artist_name} {kw}"
                    tracks = self.search_tracks(query, limit=10)
                    all_tracks.extend(tracks)

        # Strategy 3: Generic genre keyword searches — only as a top-up, since
        # they pull in mainstream pop that happens to match "house" keywords.
        fresh = [t for t in _deduplicate_tracks(all_tracks) if t["id"] not in already_have]
        if len(fresh) < limit:
            for query in get_search_queries(genre_key)[:6]:
                all_tracks.extend(self.search_tracks(query, limit=10))

        # Deduplicate, and drop tracks already in your taste playlists
        all_tracks = [t for t in _deduplicate_tracks(all_tracks) if t["id"] not in already_have]

        # Shuffle for variety
        random.shuffle(all_tracks)

        return all_tracks[:limit]


def _deduplicate_tracks(tracks):
    """Remove duplicate tracks by Spotify track ID, preserving order."""
    seen = set()
    unique = []
    for track in tracks:
        if track["id"] not in seen:
            seen.add(track["id"])
            unique.append(track)
    return unique
