# DbD Killer App

A Windows app for Dead by Daylight: a killer overview, two challenges, kill statistics and games requested
by Twitch viewers.

## Getting started

Double-click `DbdKillerApp.exe` in this folder. Keep the exe here and put a shortcut on your desktop:
the app always looks for the `userdata`, `portraits` and `icons` folders next to itself.

Neither the exe nor the images are part of the git repository. After downloading the project, prepare
them like this:

```
python -m pip install -r requirements.txt
python tools/download_images.py
.\build.bat
```

To run the app without building it, use `python main.py`.

## Features

- **Menu:** all killers. Click one to see its perks, add-ons and your statistics with it.
- **Random Perks (green):** a random or chosen killer with 4 random perks and 2 random add-ons.
- **Win Challenge (red):** killers in random order, each of which you mark as Win or Lost. The lost ones
  go to the next round until you have a win with every killer. At the end you see which killer was won
  in which round. Progress is saved, so you can close the app and continue later.
- **Stats (arrow in the top left corner):** record the kills from your last game and see the average and
  median overall, for the last 180, 30 and 7 days, for the last 24 hours and for Recent.
- **Recent:** the last 24 hours, but after "Reset Recent" it only counts games saved since the reset. No
  games are deleted.
- **Statistics window ("Open statistics window" in Stats):** everything from Stats, all saved games (50 per
  page) and a chart of every game with the average and median over time, for all games, 7 days, 24 hours or
  Recent. Point at the chart to read the values.
- **Deleting data:** "Delete all statistics" and "Reset Recent" in Stats and "Reset challenge" in Win
  Challenge ask twice. First Yes/No, then you have to type `DELETE ALL STATISTICS`, `RESET RECENT TIMER` or
  `RESET WIN CHALLENGE` in capital letters.
- **Twitch:** shows on your stream which killer a viewer requested with Channel Points, or counts down and
  reveals a random killer with random perks and add-ons. See [Twitch and OBS](#twitch-and-obs).
- **I own this killer:** a killer you uncheck is left out of both challenges, and so are its perks. If a
  perk also has a general version (e.g. Deadlock and No Holds Barred), that one is used instead.

## Twitch and OBS

Channel Points need an Affiliate or Partner channel.

**Connect Twitch (once)**

1. Create two rewards on Twitch, one for a chosen killer and one for a random game. Turn on "Require Viewer
   to Enter Text" for the first one, so that viewers can type the killer.
2. Register an application in the [Twitch console](https://dev.twitch.tv/console/apps). Twitch asks you to
   turn on two-factor authentication first. Use any unique name, the redirect URL `http://localhost:3000`
   and the Client Type **Public**.
3. In the app open **Twitch**, paste the Client ID, click "Connect Twitch" and confirm the code in the browser.
4. Choose your two rewards under Rewards.

From then on the app connects on its own when it starts. It can only read rewards and redemptions. It does
not accept or refund them, so you still do that on Twitch.

**Add the window to OBS**

1. Click "Open stream window" and add it in OBS as a **Window Capture** (window "Stream alerts", capture
   method Windows 10).
2. Add the **Color Key** filter to this source with the key color green. Only the request stays visible.
3. Try it with "Test killer request" and "Test RANDOM".

The window can be behind other windows, but do not minimize it, or OBS stops capturing it.

**Good to know**

- Requests that come at the same time are shown one after another. "Latest requests" keeps the last 20 until
  the app is closed, including the random perks and add-ons.
- Nicknames (Myers, Bubba, Wesker) and small typos are recognized. Any other text is shown as the viewer
  typed it, shortened to 40 characters.
- Rewards redeemed while the app is closed or offline are not shown later.

## Portraits and icons

`python tools/download_images.py` downloads killer portraits to `portraits` and perk and add-on icons to
`icons` (about 35 MB in total). It only downloads what is still missing. The images belong to the makers
of the game, so they are for personal use only and git ignores them.

To use your own portrait, put it in `portraits` in place of the original; the script will not overwrite
it. The file name is the killer's name in lowercase, without accents and with underscores instead of
spaces: `trapper.png`, `ghost_face.png`, `onryo.png`. Supported formats are png, jpg, jpeg and webp. Keep
only one file per killer.

## Saved data

Everything is in the `userdata` folder: `matches.json` (games), `win_challenge.json` (challenge progress)
and `settings.json` (killers you don't own and the last Recent reset). To make a backup, just copy this folder.

`twitch.json` has the Twitch settings and `twitch_login.json` the login. Never share `twitch_login.json`: whoever
has it can read the redemptions on your channel. "Disconnect" deletes it.

## New killer or patch

```
python tools/update_game_data.py
python tools/download_images.py
```

The first command downloads the current killers, perks and add-ons from the
[Dead by Daylight Wiki](https://deadbydaylight.wiki.gg) to `data/gamedata.json`, the second one adds the
new images. There is no need to rebuild the exe, just restart the app. The wiki may also include content
from the public test build (PTB).

## Development

The logic is in `dbdkiller/`, the window in `dbdkiller/ui/`. Tests: `python -m pytest`.
