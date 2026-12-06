import warnings

# macOS system Python is built against LibreSSL, so urllib3 v2 warns on every
# run. It's harmless for HTTPS to Spotify; silence it before anything imports
# urllib3 (spotipy -> requests -> urllib3).
warnings.filterwarnings("ignore", message=r"urllib3 v2 only supports OpenSSL")

__version__ = "0.1.0"
