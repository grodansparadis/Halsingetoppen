# https://spotipy.readthedocs.io/en/master/
# https://stackoverflow.com/questions/60958514/spotify-api-authorization-to-create-a-playlist
# https://medium.com/@ethanj129/building-a-cli-spotify-playlist-generator-using-python-spotipy-3b32b63a25da

# usage: python tracks.py userid

import datetime
import sys
import time
import sqlite3
import spotipy
import spotipy.util as util
import logging
from spotipy.oauth2 import SpotifyClientCredentials

# Import our Spotify utilities
from spotify_utils import (
    safe_spotify_artist,
    safe_spotify_artist_top_tracks,
    spotify_request_with_retry,
    rate_limit_delay
)

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TBL_ID = 0
TBL_LINK_AREA = 1
TBL_NAME = 2
TBL_POPULARITY = 3
TBL_FOLLOWERS = 4
TBL_LINK = 5
TBL_PICTURE_SMALL = 6
TBL_PICTURE_LARGE = 7
TBL_BINACTIVATE = 8
TBL_NOTE = 9

TOPPEN_ID = '7zXnbJOPoNFnQmp8JfiwZ4'

track_add_lst = []

if len(sys.argv) > 1:
  username = sys.argv[1]
else:
  print("Usage: %s username" % (sys.argv[0],))
  sys.exit()

token = util.prompt_for_user_token(
    username=username,
    scope='playlist-modify-public playlist-modify-private',  # same as the web admin, shared cache
    redirect_uri="http://localhost:8888/callback"
)
# No retries inside spotipy: on a 429 it would sleep for the whole
# Retry-After time (can be hours) without a word, which looks like a hang.
# spotify_utils retries instead, logs the wait and gives up on long waits.
sp = spotipy.Spotify(auth=token, retries=0, status_retries=0, requests_timeout=10)


def progress(msg):
  print(msg, flush=True)

# Remove all tracks from playlist
progress("Clearing the playlist...")
try:
  spotify_request_with_retry(sp.playlist_replace_items, TOPPEN_ID, track_add_lst)
except Exception as error:
  print("Failed to remove old list items!", error)
  sys.exit(1)

scope = 'playlist-modify-public'
try:
  list_name = 'Hälsingetoppen-' + datetime.datetime.now().strftime("%b %d %Y")
  # pp = sp.user_playlist_create(username, list_name, public=True, collaborative=False, description='En publik spellista baserad på Hälsingetoppen - http://www.hälsingetoppen.online')
  # print("New list: ", pp)
except:
  print("* * * * * * * ------> Failed to create playlist " + list_name)
  sys.exit()

# List users public playlists
# playlists = sp.user_playlists(username)
# while playlists:
#   for i, playlist in enumerate(playlists['items']):
#       print("%4d %s %s" % (i + 1 + playlists['offset'], playlist['uri'],  playlist['name']))
#   if playlists['next']:
#       playlists = sp.next(playlists)
#   else:
#       playlists = None

con = sqlite3.connect('toppen.sqlite3')

#for album in albums:
#  print(album['name'])

cur = con.cursor()
cur_write = con.cursor()

rows = cur.execute('SELECT * FROM artists WHERE bInactivate = 0 OR bInactivate IS NULL ORDER BY name,id').fetchall()
total = len(rows)
added = 0
errors = 0
started = time.monotonic()
progress(f"Building playlist from {total} artists")

for i, row in enumerate(rows, 1):

  # Get artist id
  urn = row[TBL_ID]
  elapsed = int(time.monotonic() - started)
  progress(f"[{i:3d}/{total}] {row[TBL_NAME]} ({elapsed // 60}:{elapsed % 60:02d})")

  # Use safe Spotify calls with retry handling
  artist = safe_spotify_artist(sp, urn)
  if not artist:
    logger.error(f"Failed to get artist data for URN: {urn}")
    errors += 1
    continue
  
  # Get top tracks for artist
  tracks = safe_spotify_artist_top_tracks(sp, urn)
  if not tracks:
    logger.error(f"Failed to get top tracks for {artist['name']} (URN: {urn})")
    errors += 1
    continue

  track_items = [item for item in tracks.get('tracks', []) if item]
  track_add_lst = [item['id'] for item in track_items]

  try:
    with con:
      cur_write.execute('DELETE FROM tracks WHERE artist_id = ?', [urn])
      for item in track_items:
        cur_write.execute('''
          INSERT INTO tracks (id, artist_id, name, popularity, album_type, url, release_date)
          VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', [
          f"{item['id']}:{urn}",
          urn,
          item['name'],
          item['popularity'],
          item['album']['album_type'],
          item['external_urls']['spotify'],
          item['album']['release_date']
        ])
  except sqlite3.Error as er:
    logger.error("Failed to store tracks for %s: %s", artist['name'], er)
    errors += 1
    continue

  # Add tracks to playlist -  pp['id']
  if (len(track_add_lst) > 0):
    try:
      spotify_request_with_retry(sp.playlist_add_items, TOPPEN_ID, track_add_lst)
      added += len(track_add_lst)
    except Exception as error:
      print("* * * * * * * ------> Failed to add tracks to playlist " + list_name + " for " + artist['name'], flush=True)
      logger.error("Failed to add tracks to playlist: %s", error)
      print(track_add_lst, len(track_add_lst), flush=True)
      errors += 1
      continue

  # Add rate limiting delay between artists
  rate_limit_delay()

elapsed = int(time.monotonic() - started)
progress(f"Done in {elapsed // 60}:{elapsed % 60:02d}: {added} tracks added to the playlist, {errors} errors")

# try:
#   print(track_add_lst)
#   sp.playlist_replace_items(TOPPEN_ID, track_add_lst)
# except:
#   print("* * * * * * * ------> Failed to add tracks to playlist ")
      
