# DownBeat

DownBeat is an AI-assisted DJ mixing system. Give it two tracks and it analyses them
(beats, bars, sections, key, loudness, stems), proposes five ways to mix from one into the
other, renders a preview of each, and explains how to perform the transition on a
Pioneer DDJ-FLX4. A small trained model (MixScorer) ranks the candidate transitions, with a
rule-based scorer as the baseline and fallback.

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
```

## Run

```bash
make dev          # starts the API (:8000), worker and web app (:3000)
```

Ctrl+C stops everything, but the worker first finishes the song it is analysing, which can take a
minute. Press Ctrl+C again to stop at once.

- Web app: http://localhost:3000 (create an account, then upload a song)
- API docs: http://localhost:8000/docs

Mobile app:

```bash
# put your Mac's LAN IP in .env as EXPO_PUBLIC_API_URL, then:
make dev-mobile   # scan the QR code with Expo Go
```

## Mix two tracks

```bash
cd backend
uv run downbeat mix ~/Music/a.mp3 ~/Music/b.mp3
```

This analyses both tracks and writes five mixes to `data/mixes/`, each as an MP3 with a text
file that explains how to perform it on the DDJ-FLX4. It needs the packages from
`make setup-ml`.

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
models in `models/` (both gitignored). Trained model files are attached to GitHub Releases.

## Licence

Code: MIT (see `LICENSE`). Third-party models and music keep their own licences.
