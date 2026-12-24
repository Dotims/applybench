# The results service

A run leaves a directory behind, and the site is built from such directories. The service is for more than one person or machine: it keeps runs in PostgreSQL, judges every form again from its recorded events and ranks its own verdicts only. [ADR 0027](decisions/0027-the-service-judges-again.md) explains why it does not believe the verdicts it is sent.

## Start it with containers

```
docker compose up --build --wait
```

This builds the images, creates the database, sends the runs of this repository to the service and starts two addresses: the service on `http://127.0.0.1:19400/docs` and the site with the ranking and the replays on `http://127.0.0.1:19401`. Nothing else has to be installed, and only your own machine can reach them.

| Command | What it does |
| --- | --- |
| `docker compose --profile monitoring up --build --wait` | Adds Prometheus (port 19490) and Grafana with a dashboard of the service (port 19430) |
| `docker compose logs service` | What the service has to say |
| `docker compose down` | Stops everything and keeps the database. With `--volumes` the database goes too |
| `make containers` | Starts everything, looks whether each part does its work, and stops it |

The passwords in `compose.yaml` are for your own machine. Before anybody else can reach the service, set `APPLYBENCH_DATABASE_PASSWORD`, `APPLYBENCH_SERVICE_TOKEN` and `APPLYBENCH_GRAFANA_PASSWORD`.

To update, get the new version and run the first command again. It waits until the new version has judged the stored forms before it takes the place of the old one.

## Start it without containers

It needs a PostgreSQL database, which can be empty.

```
export APPLYBENCH_DATABASE_URL=postgresql://user:password@localhost/applybench
export APPLYBENCH_SERVICE_TOKEN=a-long-secret
uv run applybench service prepare
uv run applybench service start
```

`prepare` creates the tables. After an update of applybench run it again before `start`: it changes the tables if needed and judges every stored form that the new judge has not seen. It never changes what is stored, so it can be stopped and repeated, and the old version can go on serving in the meantime.

The service listens on `http://127.0.0.1:19400`. Everybody who reaches it can read, and sending runs takes the token. Without a token it is read-only. The token travels in a header, so put a proxy with TLS in front of the service before it leaves your machine.

Runs of the hidden suite are taken only when the service knows the secret behind it (`--salt-file`), and their forms are shown to senders only.

## Send runs and bring them back

```
uv run applybench service submit runs/latest --to http://127.0.0.1:19400
uv run applybench service fetch http://127.0.0.1:19400 --out stored
uv run applybench export stored/*
```

`submit` names every form on which the service came to another verdict and then ends with exit code 1. `fetch` writes runs as directories, so `export`, `report` and `compare` work on them. Traces and pictures stay where the run was made.

## Ask it

| Address | What it answers |
| --- | --- |
| `/boards` | The rankings, one for each suite, with intervals |
| `/mistakes` | The questions that contestants got wrong most often |
| `/runs`, `/runs/{id}`, `/runs/{id}/forms` | Stored runs and what became of each form |
| `/forms/{number}` | Everything that was recorded about one form |
| `/docs` | All addresses, with their fields |
| `/health/live`, `/health/ready` | Whether the process runs, and whether it can work with its database |
| `/metrics` | Numbers for Prometheus |

## Watch it

| Alert | When |
| --- | --- |
| `ServiceDown` | No answer for 2 minutes |
| `RequestsFail` | More than 2 of 100 requests fail for 5 minutes |
| `ReadingIsSlow` | One in 20 requests to an address takes longer than a second for 10 minutes |
| `ConnectionsUsedUp` | Every connection to the database is in use for a minute |
| `VerdictsDiffer` | A sender came to another verdict than the service |

The rules are in [`deploy/monitoring/alerts.yml`](../deploy/monitoring/alerts.yml), with tests next to them. Prometheus only shows the alerts, because sending them somewhere takes an account that everybody has to choose for themselves.

## Back it up

Everything the service knows is in the database, so a dump of it is a full backup:

```
docker compose exec db pg_dump -U applybench -Fc applybench > applybench.dump
docker compose exec -T db pg_restore -U applybench -d applybench --clean --if-exists < applybench.dump
```
