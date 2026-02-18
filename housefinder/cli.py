"""Click CLI entry point for House Music Finder."""

from datetime import datetime

import click

from housefinder.genres import SUBGENRES, get_genre_config, get_search_queries
from housefinder.spotify_client import HouseFinderClient, HouseFinderError
from housefinder.display import (
    print_tracks,
    print_artists,
    print_playlists,
    print_json,
    print_success,
    print_error,
    print_info,
    confirm_action,
)

GENRE_CHOICES = sorted(SUBGENRES.keys()) + ["all"]
TIME_RANGE_MAP = {"short": "short_term", "medium": "medium_term", "long": "long_term"}


def _get_client(ctx):
    """Lazily initialize the Spotify client on first use."""
    if "client" not in ctx.obj:
        try:
            ctx.obj["client"] = HouseFinderClient()
        except HouseFinderError as e:
            print_error(str(e))
            raise SystemExit(1)
    return ctx.obj["client"]


@click.group()
@click.pass_context
def cli(ctx):
    """House Music Finder -- discover and collect house music on Spotify."""
    ctx.ensure_object(dict)


@cli.command()
@click.argument("query")
@click.option(
    "-t", "--type", "search_type",
    type=click.Choice(["track", "artist", "playlist"], case_sensitive=False),
    default="track",
    help="What to search for.",
)
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="House subgenre filter.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 10),
    default=10,
    help="Number of results (max 10).",
)
@click.option("--raw", is_flag=True, help="Output raw JSON.")
@click.pass_context
def search(ctx, query, search_type, genre, limit, raw):
    """Search for house music tracks, artists, or playlists."""
    client = _get_client(ctx)

    # Augment query with genre keywords
    if genre != "all":
        config = get_genre_config(genre)
        query = f"{query} {config['search_keywords'][0]}"

    try:
        if search_type == "track":
            results = client.search_tracks(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_tracks(results)
        elif search_type == "artist":
            results = client.search_artists(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_artists(results)
        elif search_type == "playlist":
            results = client.search_playlists(query, limit=limit)
            if raw:
                print_json(results)
            else:
                print_playlists(results)
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)


@cli.command()
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="House subgenre to explore.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 30),
    default=10,
    help="Number of suggestions.",
)
@click.option(
    "--time-range",
    type=click.Choice(["short", "medium", "long"], case_sensitive=False),
    default="medium",
    help="Listening history window.",
)
@click.option(
    "--seed-artist",
    multiple=True,
    help="Artist name to seed from (repeatable, max 3).",
)
@click.option(
    "--no-personalize",
    is_flag=True,
    help="Skip user listening history, use genre seeds only.",
)
@click.option("--raw", is_flag=True, help="Output raw JSON.")
@click.pass_context
def discover(ctx, genre, limit, time_range, seed_artist, no_personalize, raw):
    """Get personalized house music suggestions based on your listening."""
    client = _get_client(ctx)
    sp_time_range = TIME_RANGE_MAP[time_range]

    genre_name = get_genre_config(genre)["name"]
    print_info(f"Discovering {genre_name} tracks...")

    try:
        tracks = client.discover_tracks(
            genre_key=genre,
            limit=limit,
            time_range=sp_time_range,
            seed_artists=list(seed_artist) if seed_artist else None,
            personalize=not no_personalize,
        )
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    if not tracks:
        print_info("No tracks found. Try a different genre or use --no-personalize.")
        return

    print_info(f"Found {len(tracks)} {genre_name} tracks:\n")
    if raw:
        print_json(tracks)
    else:
        print_tracks(tracks)


@cli.command()
@click.option(
    "-g", "--genre",
    type=click.Choice(GENRE_CHOICES, case_sensitive=False),
    default="all",
    help="Subgenre for the playlist.",
)
@click.option(
    "-n", "--limit",
    type=click.IntRange(1, 50),
    default=20,
    help="Number of tracks to include.",
)
@click.option("--name", default=None, help="Playlist name.")
@click.option("--description", default="", help="Playlist description.")
@click.option("--private", "is_private", is_flag=True, help="Create as private.")
@click.option("--dry-run", is_flag=True, help="Preview without creating.")
@click.option(
    "--time-range",
    type=click.Choice(["short", "medium", "long"], case_sensitive=False),
    default="medium",
    help="Listening history window for discovery.",
)
@click.pass_context
def playlist(ctx, genre, limit, name, description, is_private, dry_run, time_range):
    """Build and save a house music playlist to your Spotify account."""
    client = _get_client(ctx)
    sp_time_range = TIME_RANGE_MAP[time_range]
    genre_config = get_genre_config(genre)

    print_info(f"Finding {genre_config['name']} tracks...")

    try:
        tracks = client.discover_tracks(
            genre_key=genre,
            limit=limit,
            time_range=sp_time_range,
            personalize=True,
        )
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    if not tracks:
        print_info("No tracks found. Cannot create an empty playlist.")
        return

    print_info(f"\nPlaylist preview ({len(tracks)} tracks):\n")
    print_tracks(tracks)
    click.echo()

    if dry_run:
        print_info("Dry run — no playlist created.")
        return

    # Generate name if not provided
    if not name:
        now = datetime.now()
        name = f"{genre_config['name']} Finds - {now.strftime('%b %Y')}"

    if not description:
        description = f"Auto-generated {genre_config['name']} playlist by House Music Finder"

    if not confirm_action(f"Create playlist '{name}' with {len(tracks)} tracks?"):
        print_info("Cancelled.")
        return

    try:
        pl = client.create_playlist(name, description=description, public=not is_private)
        track_uris = [t["uri"] for t in tracks]
        client.add_tracks_to_playlist(pl["id"], track_uris)
    except HouseFinderError as e:
        print_error(str(e))
        raise SystemExit(1)

    print_success(f"\nCreated playlist '{pl['name']}' with {len(tracks)} tracks!")
    print_success(f"Open in Spotify: {pl['url']}")


if __name__ == "__main__":
    cli()
