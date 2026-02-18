"""Spotipy wrapper for authentication, search, and playlist operations."""

import os
import random

from dotenv import load_dotenv
import spotipy
from spotipy.oauth2 import SpotifyOAuth

from housefinder.genres import (
    filter_house_artists,
    get_genre_config,
    get_search_queries,
    SUBGENRES,
)

SCOPES = " ".join([
    "user-library-read",
    "playlist-read-private",
    "user-top-read",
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

        # Check if we have a cached token
        token_info = auth_manager.cache_handler.get_cached_token()
        if not token_info:
            # Manual auth flow: user pastes the redirect URL
            auth_url = auth_manager.get_authorize_url()
            print(f"\nOpen this URL in your browser:\n{auth_url}\n")
            print("After clicking Agree, your browser will show an error page.")
            print("Copy the ENTIRE URL from the address bar and paste it below.\n")
            response_url = input("Paste URL here: ").strip()
            code = auth_manager.parse_response_code(response_url)
            auth_manager.get_access_token(code)

        try:
            self.sp = spotipy.Spotify(auth_manager=auth_manager)
            self.sp.me()
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Spotify authentication failed: {e}")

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

        return [
            {
                "id": a["id"],
                "name": a["name"],
                "genres": a.get("genres", []),
                "followers": a["followers"]["total"],
                "uri": a["uri"],
                "url": a["external_urls"].get("spotify", ""),
            }
            for a in results["artists"]["items"]
        ]

    def search_playlists(self, query, limit=10):
        """Search for playlists. Returns normalized list of playlist dicts."""
        try:
            results = self.sp.search(q=query, type="playlist", limit=min(limit, 10))
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Search failed: {e}")

        return [
            {
                "id": p["id"],
                "name": p["name"],
                "owner": p["owner"]["display_name"],
                "tracks": p["tracks"]["total"],
                "uri": p["uri"],
                "url": p["external_urls"].get("spotify", ""),
            }
            for p in results["playlists"]["items"]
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

    # --- Playlist operations ---

    def create_playlist(self, name, description="", public=True):
        """Create a new playlist for the current user."""
        user_id = self.get_current_user_id()
        try:
            result = self.sp.user_playlist_create(
                user=user_id, name=name, public=public, description=description
            )
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to create playlist: {e}")

        return {
            "id": result["id"],
            "name": result["name"],
            "url": result["external_urls"].get("spotify", ""),
        }

    def add_tracks_to_playlist(self, playlist_id, track_uris):
        """Add tracks to a playlist. Handles batching for >100 tracks."""
        try:
            for i in range(0, len(track_uris), 100):
                batch = track_uris[i : i + 100]
                self.sp.playlist_add_items(playlist_id, batch)
        except spotipy.SpotifyException as e:
            raise HouseFinderError(f"Failed to add tracks to playlist: {e}")

    # --- Discovery (replaces deprecated recommendations endpoint) ---

    def discover_tracks(self, genre_key="all", limit=10, time_range="medium_term",
                        seed_artists=None, personalize=True):
        """Discover house music tracks using search-based strategies.

        Combines user listening history with genre-targeted searches
        to simulate the deprecated recommendations endpoint.
        """
        all_tracks = []

        # Strategy 1: Personalized — use top artists filtered to house genres
        if personalize and not seed_artists:
            try:
                top_artists = self.get_user_top_artists(
                    time_range=time_range, limit=20
                )
                house_artists = filter_house_artists(top_artists)

                for artist in house_artists[:5]:
                    config = get_genre_config(genre_key)
                    for kw in config["search_keywords"][:1]:
                        query = f"{artist['name']} {kw}"
                        tracks = self.search_tracks(query, limit=10)
                        all_tracks.extend(tracks)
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

        # Strategy 3: Genre keyword + seed artist searches
        queries = get_search_queries(genre_key)
        for query in queries[:6]:
            tracks = self.search_tracks(query, limit=10)
            all_tracks.extend(tracks)

        # Deduplicate
        all_tracks = _deduplicate_tracks(all_tracks)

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
