# or-simul

Describe an operations problem in plain language and get a plan you can trust. Open source, Apache-2.0.

**Status: early development.** The shift-planning and load-planning engines run as a local service with an API.
There is no chat or web interface yet, and **no sign-in**: the service only listens on this machine.

## Run it

Needs Docker or Podman with Compose.

```sh
cp .env.example .env      # then set POSTGRES_PASSWORD (skip if you already have a .env)
docker compose up -d --build --wait
```

Open <http://localhost:8080/docs> to try the API. `POST /api/runs` with `{"pack": "load_planning"}` or
`{"pack": "shift_planning"}` plans the demo; `GET /api/runs/{id}` returns the result. Stop with `docker compose down`.

## Upgrade

```sh
./scripts/backup.sh       # writes backups/orsimul-<time>.dump
git pull
docker compose up -d --build --wait   # migrates the database, then restarts
```

To restore a backup into an empty database:
`docker compose exec -T postgres pg_restore -U orsimul -d orsimul --clean --if-exists < backups/<file>`

See `CLAUDE.md` for the development commands.
