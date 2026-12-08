# DownBeat developer commands. Run `make help` for the list.
.DEFAULT_GOAL := help
.PHONY: help check-tools setup setup-ml dev dev-api dev-worker dev-web dev-mobile \
        test test-integration lint format models

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

check-tools: ## Check that uv, pnpm, ffmpeg and redis are installed
	@for t in uv pnpm ffmpeg redis-server; do \
		command -v $$t >/dev/null || { echo "Missing: $$t (see README, Prerequisites)"; exit 1; }; \
	done
	@echo "All tools found."

setup: check-tools ## Install everything except the heavy ML packages
	@test -f .env || cp .env.example .env
	cd backend && uv sync
	pnpm install
	cd backend && uv run pre-commit install --config ../.pre-commit-config.yaml
	@echo "Done. Fill in .env (Supabase), start Redis, then run: make dev"

setup-ml: ## Install the audio/ML packages (torch, essentia, demucs, ...)
	cd backend && uv sync --group ml

dev: ## Run API, worker and web app together (Ctrl+C stops all)
	$(MAKE) -j3 dev-api dev-worker dev-web

dev-api: ## Run the FastAPI server on :8000
	cd backend && uv run fastapi dev src/downbeat/api/main.py --port 8000

dev-worker: ## Run the RQ worker
	cd backend && uv run python -m downbeat.worker.main

dev-web: ## Run the Next.js web app on :3000
	pnpm --filter @downbeat/web dev

dev-mobile: ## Start Expo (scan the QR code with Expo Go)
	pnpm --filter @downbeat/mobile start

test: ## Run unit tests (backend)
	cd backend && uv run pytest -m "not integration"

test-integration: ## Run integration tests (needs Supabase and Redis)
	cd backend && uv run pytest -m integration

lint: ## Lint and type-check everything
	cd backend && uv run ruff check . && uv run ruff format --check .
	pnpm lint
	pnpm typecheck
	pnpm format:check

format: ## Auto-format Python and TypeScript
	cd backend && uv run ruff format . && uv run ruff check --fix .
	pnpm format

models: ## Download trained model files (from week 15)
	@echo "No models released yet. MixScorer v1 is planned for week 15."
