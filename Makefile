# DownBeat developer commands. Run `make help` for the list.
.DEFAULT_GOAL := help
.PHONY: help check-tools setup setup-ml dev dev-api dev-worker dev-web dev-mobile migrate \
        api-types test test-integration lint format models \
        data-jamendo data-splits mixotic-survey mixotic-sources pilot-align pilot-clips pilot-report \
        analyse analyse-all load-library embed-library analyse-check analyse-report sections-check sections-report \
        mix-check mix-report dj-bars clips clips-check clips-report clip-features scorer scorer-final \
        blind-test blind-report

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

check-tools: ## Check that uv, node, pnpm, ffmpeg and redis are installed
	@for t in uv node pnpm ffmpeg redis-server; do \
		command -v $$t >/dev/null || { echo "Missing: $$t (see README, Prerequisites)"; exit 1; }; \
	done
	@echo "All tools found."

setup: check-tools ## Install everything except the heavy ML packages
	@test -f .env || cp .env.example .env
	cd backend && uv sync --inexact
	pnpm install
	cd backend && uv run pre-commit install --config ../.pre-commit-config.yaml
	@echo "Done. Fill in .env (Supabase, JWT_SECRET), start Redis, then run: make migrate and make dev"

setup-ml: ## Install the audio/ML packages (torch, essentia, demucs, ...)
	cd backend && uv sync --group ml

# Next and Expo only read .env files in their own folders, so pass on the one value each needs.
env_value = $$(sed -n 's/^$(1)=//p' .env | tail -1 | sed -e 's/^["'"'"']//' -e 's/["'"'"']$$//')

# Only this Mac can reach the API. For a phone on the same Wi-Fi: make dev API_HOST=0.0.0.0
API_HOST ?= 127.0.0.1

dev: ## Run API, worker and web app together (Ctrl+C stops all)
	$(MAKE) -j3 dev-api dev-worker dev-web

dev-api: ## Run the FastAPI server on :8000
	cd backend && uv run fastapi dev src/downbeat/api/main.py --host $(API_HOST) --port 8000

dev-worker: ## Run the RQ worker
	cd backend && uv run python -m downbeat.worker.main

dev-web: ## Run the Next.js web app on :3000
	API_URL="$(call env_value,API_URL)" pnpm --filter @downbeat/web dev

dev-mobile: ## Start Expo (scan the QR code with Expo Go)
	EXPO_PUBLIC_API_URL="$(call env_value,EXPO_PUBLIC_API_URL)" pnpm --filter @downbeat/mobile start

migrate: ## Bring the database tables up to date
	cd backend && uv run alembic upgrade head

# FastAPI describes its endpoints from the code, so this needs no running server.
api-types: ## Write the TypeScript types of the API to packages/shared (after an API change)
	cd backend && uv run python -c "import json; from downbeat.api.main import app; print(json.dumps(app.openapi()))" \
		| pnpm --filter @downbeat/shared exec openapi-typescript --output src/api.ts
	pnpm exec prettier --write packages/shared/src/api.ts

test: ## Run unit tests (backend, web and mobile)
	cd backend && uv run pytest -m "not integration"
	pnpm --filter @downbeat/web test
	pnpm --filter @downbeat/mobile test

test-integration: ## Run integration tests (needs Supabase and Redis)
	cd backend && uv run pytest -m integration

lint: ## Lint and type-check everything
	cd backend && uv run ruff check . ../ml/scripts && uv run ruff format --check . ../ml/scripts
	pnpm lint
	pnpm typecheck
	pnpm format:check

format: ## Auto-format Python and TypeScript
	cd backend && uv run ruff format . ../ml/scripts && uv run ruff check --fix . ../ml/scripts
	pnpm format

# Training data. Audio goes to data/ (gitignored), manifests to ml/data/manifests/.
PILOT ?= 1-10

data-jamendo: ## Download the CC tracks of the Jamendo manifest (needs JAMENDO_CLIENT_ID)
	cd backend && uv run python ../ml/scripts/jamendo_download.py

data-splits: ## Assign Jamendo tracks to train/val/test by artist (70/15/15)
	cd backend && uv run python ../ml/scripts/make_splits.py

mixotic-survey: ## Survey the Mixotic mixes and download the pilot mixes (PILOT=1-10)
	cd backend && uv run python ../ml/scripts/mixotic_survey.py --download $(PILOT)

mixotic-sources: ## Download the source tracks of the pilot mixes that were found on archive.org
	cd backend && uv run python ../ml/scripts/mixotic_find_sources.py --mixes $(PILOT) --download-only

pilot-align: ## Align the pilot mixes to their tracks and cut transitions
	cd backend && uv run python ../ml/scripts/align_mix.py --mixes $(PILOT)

pilot-clips: ## Export listening clips and the listening sheet
	cd backend && uv run python ../ml/scripts/pilot_report.py --clips

pilot-report: ## Write the go/no-go report (after filling the listening sheet)
	cd backend && uv run python ../ml/scripts/pilot_report.py

# Track analysis. JSON goes to data/analysis/jamendo/, previews to data/previews/jamendo/.
N ?= 10

analyse: ## Analyse N Jamendo train tracks, the same number per genre (N=10)
	cd backend && uv run python ../ml/scripts/analyse_tracks.py --count $(N)

analyse-all: ## Analyse every Jamendo track and the Mixotic tracks we train on (many hours)
	cd backend && uv run python ../ml/scripts/analyse_tracks.py --all
	cd backend && uv run python ../ml/scripts/analyse_tracks.py --mixotic

load-library: ## Put the analysed Jamendo tracks into the app's library
	cd backend && uv run python ../ml/scripts/load_library.py

embed-library: ## Let MuQ listen to the library, for the recommendations in Discover (minutes)
	cd backend && uv run python ../ml/scripts/embed_library.py

analyse-check: ## Write click-track clips and the check sheet for the analysed tracks
	cd backend && uv run python ../ml/scripts/analyse_check.py --clips

analyse-report: ## Compare the analysis with the filled-in check sheet (ear + Mixxx)
	cd backend && uv run python ../ml/scripts/analyse_check.py

sections-check: ## Write songs with a beep at every section, and the sheet to fill in
	cd backend && uv run python ../ml/scripts/sections_check.py --clips

sections-report: ## Score the filled-in section sheet
	cd backend && uv run python ../ml/scripts/sections_check.py

# Mixer. Clips go to data/checks/mixes/.
PAIRS ?= 20

mix-check: ## Mix PAIRS good matches and write the listening sheet (PAIRS=20)
	cd backend && uv run python ../ml/scripts/mix_check.py --clips --pairs $(PAIRS)

mix-report: ## Score the filled-in listening sheet
	cd backend && uv run python ../ml/scripts/mix_check.py

# Training clips for MixScorer. Audio goes to data/clips/.
dj-bars: ## Measure which bars the DJs of the Mixotic mixes put together
	cd backend && uv run python ../ml/scripts/dj_bars.py

clips: ## Make good and broken versions of every transition (hours, replaces old clips, see README)
	cd backend && uv run python ../ml/scripts/training_clips.py

clips-check: ## Pick pairs of a good and a broken clip and write the listening sheet
	cd backend && uv run python ../ml/scripts/clips_check.py --clips

clips-report: ## Score the filled-in listening sheet
	cd backend && uv run python ../ml/scripts/clips_check.py

# MixScorer. Embeddings go to data/features/, the model to models/, the results to ml/reports/.
clip-features: ## Turn the training clips into MuQ embeddings (can be stopped)
	cd backend && uv run python ../ml/scripts/clip_features.py

scorer: ## Train MixScorer and show the results on the val split
	cd backend && uv run python ../ml/scripts/train_scorer.py

scorer-final: ## Train, test and save the final MixScorer (once, at the end)
	cd backend && uv run python ../ml/scripts/train_scorer.py --final

blind-test: ## Mix your own songs as the rules and as MixScorer choose, to compare blind (PAIRS=20)
	cd backend && uv run python ../ml/scripts/blind_test.py --clips --pairs $(PAIRS)

blind-report: ## Count the filled-in blind test sheet
	cd backend && uv run python ../ml/scripts/blind_test.py

models: ## Download trained model files (not released yet)
	@echo "No models released yet. MixScorer v1 is trained, but its file is not on GitHub Releases."
