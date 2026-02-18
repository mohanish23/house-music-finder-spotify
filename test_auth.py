"""Minimal auth test to debug Spotify OAuth."""
import os
from dotenv import load_dotenv
import spotipy
from spotipy.oauth2 import SpotifyOAuth

load_dotenv()

# Print what we're using
redirect_uri = os.getenv("SPOTIPY_REDIRECT_URI")
client_id = os.getenv("SPOTIPY_CLIENT_ID")
print(f"Client ID: {client_id[:8]}...")
print(f"Redirect URI: {redirect_uri}")

auth = SpotifyOAuth(
    client_id=client_id,
    client_secret=os.getenv("SPOTIPY_CLIENT_SECRET"),
    redirect_uri=redirect_uri,
    scope="user-library-read",
    open_browser=False,
    cache_path=".cache-test",
)

# Step 1: Get the auth URL
url = auth.get_authorize_url()
print(f"\n1. Open this URL in your browser:\n{url}\n")
print("2. Click Agree")
print("3. Your browser will redirect to a URL that won't load — that's OK!")
print("4. Copy the ENTIRE URL from your browser's address bar")
print("   (It will look like: http://127.0.0.1:8000/callback?code=AQD...)\n")

response_url = input("Paste the URL here: ").strip()

# Step 2: Parse the code from the URL
code = auth.parse_response_code(response_url)
print(f"\nParsed code: {code[:20]}...")

# Step 3: Exchange code for token
try:
    token_info = auth.get_access_token(code, as_dict=True)
    print(f"\nAccess token obtained!")
    print(f"Token type: {token_info.get('token_type')}")
    print(f"Expires in: {token_info.get('expires_in')} seconds")

    # Step 4: Test the token
    sp = spotipy.Spotify(auth=token_info["access_token"])
    me = sp.me()
    print(f"\nSuccess! Logged in as: {me['display_name']} ({me['id']})")
except Exception as e:
    print(f"\nError: {e}")
