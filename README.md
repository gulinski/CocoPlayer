# Cocoplayer

Personal web player for Mixcloud, NTS, SoundCloud, Bandcamp and YouTube links. Plain static site, no build step.

- `index.html` – the app. List is stored in each browser; **Sync** makes a link that copies it to another device.
- `list.txt` – links merged into the app on load (new ones go to the top). Generated hourly by the GitHub Action.
- `feeds.json` – set `pinboard_user`, `pinboard_tag`, `youtube_playlists` (URLs or IDs).
- Private Pinboard bookmarks: add repo secret `PINBOARD_TOKEN` (pinboard.in/settings/password, "API token").
- Run the feed update now: Actions → "Update list from Pinboard and YouTube" → Run workflow.
