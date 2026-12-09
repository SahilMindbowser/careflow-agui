.PHONY: api agent web migrate lint
migrate:; cd apps/api && uv run alembic upgrade head
api:; cd apps/api && uv run uvicorn app.main:app --port 8001 --reload
agent:; cd apps/agent && uv run uvicorn app.main:app --port 8000 --reload
web:; pnpm --filter web dev
lint:; cd apps/api && uv run ruff check . && uv run mypy app; cd apps/agent && uv run ruff check . && uv run mypy app

.PHONY: seed test replay
seed:; cd apps/api && uv run python -m app.seed
test:; cd apps/api && uv run pytest -q; cd apps/agent && uv run pytest -q
replay:; cd apps/agent && uv run python scripts/replay_server.py

.PHONY: dev
dev:; $(MAKE) -j3 api agent web
