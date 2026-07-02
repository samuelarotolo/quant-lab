.PHONY: up down logs migrate makemigration sandbox-image gen-api-types psql test

up: sandbox-image
	docker compose up -d --build
	$(MAKE) migrate

down:
	docker compose down

logs:
	docker compose logs -f backend

migrate:
	docker compose run --rm backend alembic upgrade head

makemigration:
	docker compose exec backend alembic revision --autogenerate -m "$(m)"

sandbox-image:
	docker build -t quantlab-sandbox:latest ./sandbox

gen-api-types:
	curl -s http://localhost:3000/api/openapi.json > /tmp/quantlab-openapi.json
	cd frontend && npx openapi-typescript /tmp/quantlab-openapi.json -o src/lib/api-types.ts

psql:
	docker compose exec postgres psql -U quantlab quantlab

test:
	docker compose exec backend pytest -q
