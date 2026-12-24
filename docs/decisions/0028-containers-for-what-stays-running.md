# 0028. Containers are for what stays running

Date: 2026-12-24. Status: accepted.

## Context

The project has three parts that somebody may want to start: the benchmark itself, the results service with its database, and the site. The benchmark is a command that ends. The other two stay running, and the service needs a database next to it.

## Decision

One `compose.yaml` starts the service, PostgreSQL and the site, filled with the published runs. The benchmark stays a plain command that is installed with uv.

- The benchmark starts browsers, puts programs of other people into [a room of their own](0023-programs-work-in-a-closed-room.md) with the namespaces of the kernel, and talks to models on the same machine. In a container each of these would need rights that a container is there to take away.
- One `Dockerfile` makes both images. The service gets no browser library, which would be larger than everything else in it. A test imports the service without that library.
- `prepare` runs in a container of its own before the service starts. If it fails, the old service goes on. Several copies of the service never change tables at the same time.
- The database is on a network without a way out, and no port of the machine leads to it. The service and the site run without root, with a read-only disk and without any capability of the kernel.
- Base images are pinned by digest, like the actions of the workflows. The same commit gives the same base next year.
- Prometheus and Grafana are behind a profile, so nobody has to run them to see the ranking. Alerts, their tests and the dashboard are files in this repository. A test compares every name in them with the numbers that the service really has.
- `make containers` starts everything and asks each part for its work: whether the service comes to the ranking of the site, whether every alert is loaded, whether every panel has something to show. GitHub Actions does the same.

## Rejected options

- An image of the benchmark. See above. The times it measures would also be those of a container.
- Kubernetes. One service and one database on one machine need no scheduler, and nobody could try it with one command.
- Changing the tables when the service starts. It saves one container, and two copies of the service that start together would both try.
- Traces of the service. It answers a handful of addresses with one or two queries each. The time for each address and the use of database connections say where it hurts. Runs have [traces](0019-a-trace-of-every-run.md), because they have hundreds of steps.
- Loading the published runs with a dump of the database. It would be faster, and it would hide whether the way in still works.

## Consequences

- The first start takes a few minutes, because both images are built.
- The passwords in `compose.yaml` are public. They protect nothing, so all ports listen on this machine only.
- The digests have to be moved by hand from time to time. A weekly workflow scans both images and says when one has a serious hole that a newer base image or package would close.
