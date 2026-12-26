# DownBeat

DownBeat is an AI-assisted DJ mixing system. Give it two tracks and it analyses them
(beats, bars, sections, key, loudness, stems), proposes five ways to mix from one into the
other, renders a preview of each, and explains how to perform the transition on a
Pioneer DDJ-FLX4. Rules score every possible transition and choose the five. A small trained model
(MixScorer) can choose where they start, but it is off (see MixScorer in the app).

It has three parts that share one backend:

- **Web studio** (Next.js): library, track analysis view, mix studio, set builder.
- **Dig** (Expo, iPhone and Android): swipe through 30-second previews and collect tracks into crates.
- **Backend** (FastAPI + RQ worker): analysis, mixing, rendering, the model and the API.

## Prerequisites (macOS, Apple Silicon)

Install with [Homebrew](https://brew.sh):

```bash
brew install uv pnpm node@22 ffmpeg redis
brew services start redis    # job queue for the worker
```

`uv` installs Python 3.12 by itself. The database is a [Supabase](https://supabase.com)
project. For the mobile app, install **Expo Go** on your phone.

## Install

```bash
git clone https://github.com/Gosho69/downbeat.git
cd downbeat
make setup        # creates .env, installs Python and Node packages, installs git hooks
make setup-ml     # audio/ML packages: torch, essentia, demucs, MuQ, ... (several GB)
```

## Database

In Supabase, turn on the `vector` extension (Database, then Extensions). Fill in `DATABASE_URL`
and `JWT_SECRET` in `.env`, then create the tables:

```bash
make migrate      # also run it after pulling new code
```

After a change in `backend/src/downbeat/db/models.py`, create a migration from `backend/`, read
it, and run `make migrate`:

```bash
uv run alembic revision --autogenerate -m "Add crates"
```

Register an account in the app or at http://localhost:8000/docs. To make it an admin, run
`uv run downbeat make-admin <email>` from `backend/`.

The library that every user sees is made of Creative Commons tracks from Jamendo. To fill it:

```bash
make data-jamendo   # download the tracks (needs JAMENDO_CLIENT_ID)
make analyse-all    # takes many hours, can be stopped and started again
make load-library
make embed-library  # so Discover can recommend songs, run it again after every load-library
```

Stop `make dev` before you run `make load-library` again. A mix that is being made at that moment would
keep the old bars of a song that has a new analysis.

## Run

```bash
make dev          # starts the API (:8000), worker and web app (:3000)
```

Ctrl+C stops everything, but the worker first finishes the song, mix or set it is working on, which
can take a few minutes. Press Ctrl+C again to stop at once.

- Web app: http://localhost:3000 (create an account, then upload a song)
- API docs: http://localhost:8000/docs

Mobile app:

```bash
# put your Mac's LAN IP in .env as EXPO_PUBLIC_API_URL, then:
make dev API_HOST=0.0.0.0   # instead of make dev, which only answers this Mac
make dev-mobile             # in a second terminal, scan the QR code with Expo Go
```

The phone has to be on the same Wi-Fi as the Mac. Everyone else there can reach the API too, and it
uses plain http, so passwords travel unencrypted. Only do this on your home Wi-Fi.

Kept songs, crates and every change are saved on the phone first and sent when the server answers,
so the app also works without a connection. A line at the top says how many changes are waiting.
The app downloads some previews ahead: the next 10 songs in Discover, the first 30 in Organise and
up to 30 of the open crate, around the rows that you see. It deletes all others.

## Recommendations in Discover

`make embed-library` lets MuQ listen to the preview of every library song and stores 1024 numbers
per song in Postgres (pgvector). Songs that sound alike have similar numbers.

The user's taste is the average of the liked songs minus half the average of the skipped ones.
Discover shows the new songs closest to it first. Every fifth song is random, so the user also hears
other styles. Without likes, or before `make embed-library`, all songs are random.

The app loads 50 songs at a time, so a new user swipes 50 random songs first. Likes and skips change
the next 50.

## Install the app on a phone

Expo Go needs the Mac to run `make dev-mobile`. An installed app only needs the API
(`make dev API_HOST=0.0.0.0`, only on your home Wi-Fi, see above). Its address is built into the app,
so install it again when the IP of the Mac changes. The first build takes several minutes.

**iPhone** (Xcode and a free Apple ID):

1. Install Xcode and CocoaPods (`brew install cocoapods`). Open Xcode once.
2. In Xcode's settings, under Accounts (Apple Accounts in newer versions), add your Apple ID. Open
   Manage Certificates and add an Apple Development certificate.
3. Connect the iPhone with a cable, unlock it and tap Trust.
4. On the iPhone, turn on Developer Mode in Settings, Privacy & Security. It restarts the phone.
   If it is not in the list, start step 5 first.
5. Build and install the app, and choose your iPhone from the list:

   ```bash
   cd apps/mobile
   EXPO_PUBLIC_API_URL=http://192.168.1.10:8000 npx expo run:ios --device --configuration Release --no-bundler
   ```

6. If the iPhone doesn't open the app, allow it in Settings, General, VPN & Device Management.

With a free Apple ID the app stops opening after 7 days. Run step 5 again, your songs stay.

**Android** (Android Studio, which brings the SDK, and Java 17, `brew install --cask zulu@17`):

1. On the phone, tap the build number in Settings, About phone, seven times. Then turn on USB
   debugging in the developer options.
2. Connect it with a cable and allow the Mac.
3. Build and install the app, and choose your phone from the list:

   ```bash
   cd apps/mobile
   export ANDROID_HOME=$HOME/Library/Android/sdk
   EXPO_PUBLIC_API_URL=http://192.168.1.10:8000 npx expo run:android --device --variant release --no-bundler
   ```

If the IP of the Mac has changed, delete the old build first with `rm -rf android` in `apps/mobile`.
Otherwise the app can keep the old address.

This app doesn't expire. The first build creates the folders `ios/` and `android/`, which are not in
git. After a change in `app.json` or its plugins, delete them and build again.

## Mix two tracks

In the web app, open Studio, choose two songs and press Make mixes. Or without the web app:

```bash
cd backend
uv run downbeat mix ~/Music/a.mp3 ~/Music/b.mp3
```

This analyses both tracks and writes five mixes to `data/mixes/`, each as an MP3 with a text
file that explains how to perform it on the DDJ-FLX4. It needs the packages from
`make setup-ml`.

## Make a set

In the web app, open Sets, make a new set and add 2 to 10 songs in the order you want. Make
transitions gives you five mixes for every two neighbours, like in Studio, and uses the ones that
you already have. DownBeat chooses one for each, so that every song still has room to play between
its two transitions, and you can pick another one. Export full mix then renders the whole set as one
MP3 (`data/sets/`).

After a transition the new song goes back to its own tempo in small steps. A change to the order or
to a transition deletes the exported mix, so export it again. When a song is analysed again, its old
mixes no longer fit: they show as failed, and Make transitions makes them again.

## Import playlists from TIDAL and Spotify

In the web app, open Connections and connect Spotify or TIDAL. You log in on their page, so DownBeat
never sees your password. Then open one of your playlists. DownBeat compares its songs with your
uploads and the library:

- **Found**: the same ISRC (the number that every recording has) with a length within 10 seconds, or
  the same title, version and artist with a length within 2 seconds.
- **Check**: probably the same song, with the reason, like "Another version: Extended Mix".
- **Not in your library**: everything else, with a link to the song on the service.

Save as crate makes a crate of the songs that were found and the ones you ticked. It copies no music:
only songs that are already in DownBeat can be in a crate. Songs that were uploaded before this
feature have no ISRC, so they are compared by title, artist and length.

It needs `make migrate` and a client ID from each service in `.env`. Restart the API after that. Both
services need exactly this redirect address: `http://127.0.0.1:8000/connections/callback`

**Spotify** ([developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)). The owner of
the app needs Premium.

1. Create an app, add the redirect address and tick Web API.
2. Copy the Client ID to `SPOTIFY_CLIENT_ID`. The client secret is not needed.
3. Add everyone else who wants to connect under User Management, with the email of their Spotify
   account. At most 5 people are allowed.

**TIDAL** ([developer.tidal.com/dashboard](https://developer.tidal.com/dashboard)):

1. Create an app and add the redirect address.
2. Tick the scopes `user.read`, `playlists.read` and `collection.read`.
3. Copy the Client ID to `TIDAL_CLIENT_ID`.

The database keeps the name of the account and the login tokens, encrypted with a key made from
`JWT_SECRET`. If you change the secret, connect again. Disconnect deletes both at once. Names of
playlists and songs are read when you open the page. They are not stored and not used for
recommendations or training. DownBeat shows at most 200 playlists and the first 200 songs of each.

## Train MixScorer

MixScorer learns from pairs: a good mix and the same mix with one mistake. It needs the packages
from `make setup-ml` and the analysed library (see Database). The real DJ transitions also need
the Mixotic tracks. Download them before `make analyse-all`. Without them it only trains on mixes
of the library songs.

```bash
cd backend
uv run python ../ml/scripts/mixotic_find_sources.py --mixes 1-297 --download-only
```

Then, from the main folder:

```bash
make clips          # good and broken versions of every transition (hours)
make clip-features  # MuQ embeddings of the clips
make scorer         # train, results on the val split
make scorer-final   # once at the end: test split, report in ml/reports/, model in models/
```

The settings are in `ml/configs/scorer_v1.toml`. The final run of version 1 is done and its report
is in `ml/reports/mixscorer-v1/`, so `make scorer-final` refuses to run again.

On the test songs it scores the good mix above the broken one in 96.8% of 240 pairs. That doesn't
mean it picks better mixes than the rules (B0):

- Beats, tempo, downbeat and bass (150 pairs): 99.3%. B0 can't hear these and gets 50% by design,
  but the app's own mixes already have them right.
- Phrase and vocals (46 pairs), which do differ between the app's mixes: MixScorer 85.5%, B0 95.7%.
  The 95% interval of the difference is -28 to +12 points, so neither is proven better.
  B0 has an advantage here and on key, because its own rules chose the good mixes.
- Key (44 pairs): both 100%.

**Version 1 was trained on clips made before the bass rule in `mixing/rules.py`.** With that rule,
`make clips` picks some other mixes, replaces `training_clips.csv` and deletes the clips that no
longer belong. To get the clips of version 1, run it at commit `c76e542`. New clips need new
embeddings, a new listening check and a new training.

## MixScorer in the app

The rules choose the five mixes: the techniques, the lengths and where they start. MixScorer can
move them to other places, but that is off, because the listening test below didn't show that it
helps. To turn it on, set `USE_MIXSCORER=true` in `.env`, and restart the worker. Then, for each
mix the worker renders up to three more mixes with the same moves that start at other bars, and
MixScorer picks the one it scores highest. Its raw scores only compare mixes of the same two songs
with the same moves, so the app doesn't show them. It learned to hear mistakes in a mix. Whether
it also finds better places is not known yet.

The model file is not in git. Copy `model.pt` to `models/mixscorer/v1/model.pt`. MuQ (about 1.3
GB) is downloaded when the worker starts. If the file or MuQ is missing, or the beats of the two
songs can't be matched, the rules decide alone.

On an M4 Pro the setting adds about 14 seconds to a mix (median of 12 pairs of songs). Probably
about two thirds of that is rendering the extra mixes one after another. If the setting becomes the
default, render them at the same time in `sound_scores()`: with 4 threads the rendering took half as
long in a trial on a 4-core machine.

To hear if MixScorer chooses better than the rules, analyse about 30 of your own songs with
`uv run downbeat analyse <song>` from `backend/`. Then, from the main folder:

```bash
make blind-test     # pairs of mixes in data/checks/blind/, fill in all of sheet.csv there
make blind-report   # after that: whose mixes you liked better
```

**Result of version 1** (25 December 2026, one listener, 20 pairs): MixScorer better 1, the rules
better 7, equal 12, p = 0.07. So the setting stays off. The test doesn't show that MixScorer helps,
and it doesn't show that it is worse either:

- All 8 clear answers were the second sound of the pair, and the rules' mix happened to be second in
  14 of the 20 pairs. If someone picks the second sound in any 8 of these pairs, by chance the rules
  get 7 or more in 19% of cases. The script now puts each side first equally often.
- 20 pairs are few. Even if all have a clear answer, one side needs 15 of them, so the test
  misses a real 70% preference for MixScorer more than half the time.

## Test and lint

```bash
make test               # backend, web and mobile unit tests
make test-integration   # needs the migrated database and Redis, leaves nothing behind
make lint               # ruff, ESLint, TypeScript, Prettier
```

After a change in the API, run `make api-types`. It writes the TypeScript types in
`packages/shared/src/api.ts` from the FastAPI code, so the apps notice when a field changes.

A git hook runs a secret scan (gitleaks) and ruff before every commit.

## Repository layout

```
backend/        FastAPI app, RQ worker, analysis, mixing, rendering, MixScorer (Python 3.12, uv)
apps/web/       Next.js web studio (forwards /api/* to FastAPI)
apps/mobile/    Dig, the Expo app for iPhone and Android
packages/shared TypeScript types shared by web and mobile
ml/             Colab notebooks, data manifests, training configs and reports (no audio)
```

## What is not in this repo

No audio, no model weights, no secrets. Audio and analysis caches live in `data/`, downloaded
models in `models/` (both gitignored). Trained model files will be attached to GitHub Releases.

## Licence

Code: MIT (see `LICENSE`). Third-party libraries, models and music keep their own licences
(Essentia, for example, is AGPL).
