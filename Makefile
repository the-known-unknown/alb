.DEFAULT_GOAL := help
.PHONY: help dev


# backend/dist is gitignored, so it doesn't exist in a fresh checkout. It must exist before
# docker compose mounts it into the client build container, or the build can't write to it.
backend/dist:
	mkdir -p backend/dist

up: backend/dist ## Build the React client into backend/dist, then run web (Django, serving API + client), the worker, Postgres, Redis
	docker compose up

worker-logs: ## Follow the casestudy exchange worker's logs
	docker compose logs -f casestudy-exch-worker

worker-all: ## Restart the worker refreshing prices around the clock (refresh mode 'all')
	REFRESH_MODE=all docker compose up -d --no-deps casestudy-exch-worker

worker-trading-hours: ## Restart the worker refreshing prices only while the exchange is open
	REFRESH_MODE=trading_hours docker compose up -d --no-deps casestudy-exch-worker

down: ## Stop and remove all containers (the database volume is kept)
	docker compose down --remove-orphans

build-client: backend/dist ## Build the React client into backend/dist (served by Django at /)
	docker compose run --rm --no-deps app yarn build

sh: ## Open a shell with all dependencies
	docker compose run web sh

sh-app: ## Open a shell with all dependencies
	docker compose run app sh

psql: ## Open a Postgres shell
	docker compose run web python manage.py dbshell

build: ## Build the docker image used by the 'web' and 'celery' services in the docker-compose.yml
	docker compose build

build-no-cache: ## Build the docker image, without the the docker build cache, used by the 'web' and 'celery' services in the docker-compose.yml
	docker compose build web --no-cache

createsuperuser: ## Create (or restore and reset) the root Django superuser with username=root password=root
	docker compose run --rm web python manage.py ensure_superuser --username root --email root@casestudy.com --password root

createusers: ## Create 2 standard users, user1 and user2, with random passwords (printed once)
	docker compose run --rm web python manage.py create_user user1 --email user1@casestudy.com --first-name User --last-name One
	docker compose run --rm web python manage.py create_user user2 --email user2@casestudy.com --first-name User --last-name Two


migrate: ## Create and apply database migrations
	docker compose run web python manage.py makemigrations
	docker compose run web python manage.py migrate

test: backend/dist ## Run all backend tests (uses a throwaway test database; no billed API calls). Pass a subset with: make test t=api
	docker compose run --rm -T -e DJANGO_TEST_DB_NAME=test_postgres_$$$$ web python manage.py test $(t) --noinput

open-admin: ## Open the Django admin page
	open http://localhost:8000/admin

open-app: ## Open the React app (served by Django)
	open http://localhost:8000

submit: ## Dump the Postgres database and package your project into a solution.zip file you can submit
	zip -r solution.zip .

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-30s\033[0m %s\n", $$1, $$2}'
