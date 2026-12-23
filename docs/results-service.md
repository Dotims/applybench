# The results service

A run leaves a directory behind, and the site is built from such directories. The service is for more than one person or machine: it keeps runs in PostgreSQL, judges every form again from its recorded events and ranks its own verdicts only. [ADR 0027](decisions/0027-the-service-judges-again.md) explains why it does not believe the verdicts it is sent.

## Start it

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

Everything the service knows is in the database, so a dump of it is a full backup.
