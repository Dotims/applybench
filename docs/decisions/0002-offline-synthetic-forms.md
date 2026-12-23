# 0002. Only local, self-written forms and synthetic candidates

Date: 2026-12-23. Status: accepted.

## Context

The behaviour under test includes submitting applications and ticking consents. Measuring that on live employer sites would send fake applications to real recruiters, break the sites' terms of use, and give results nobody could reproduce once a site changes.

## Decision

Agents run only against forms served by this project on the local machine. The forms belong to fictional companies and are filled in for generated candidates. Submit requests end at the local server, which records them. The form code is written from scratch: the interaction patterns of real applicant tracking systems are reproduced, their markup, styles, scripts, names and logos are not.

Candidate data cannot belong to a real person by construction: reserved email domains, phone numbers from ranges set aside for fiction, invented street addresses.

## Rejected options

- Live sites in read-only mode. An agent under test decides for itself what to click, so "read-only" cannot be guaranteed.
- Saved copies of real forms. They carry third-party code and trademarks, and they freeze one company's form at one moment.

## Consequences

- Results are reproducible and the benchmark can run in CI and on a laptop with no network.
- The forms are simpler than the worst real ones. The families are built from patterns that were first observed on real forms, and the limitations section of the README says what is not covered.
