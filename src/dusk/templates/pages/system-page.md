---
type: system
created: YYYY-MM-DD
updated: YYYY-MM-DD
source_repo:           # repository slug or cross-cutting
source_paths: []       # repo-relative files/dirs this page describes
last_validated_commit: # short SHA the claims were verified against; empty = never
ttl_days: 30
critical: false
audit_assertions:      # safe checks the audit runs against source — replace the examples (see _meta/SCHEMA.md)
  - kind: path_exists
    path: path/to/file-or-dir
  - kind: file_contains
    path: path/to/file.py
    pattern: 'regex that must match'
  # kinds: path_exists | glob_matches | file_contains; cross-cutting pages add source_repo to each
---

# <System / subsystem name>

## What it is
<!-- Two or three short sentences: what it is and what it is for. Then, in a second
     short paragraph, what it deliberately does NOT do. Follow _meta/WRITING.md. -->

## Architecture
<!-- Components, data flow, how it connects to the other systems. Say what each part
     does; name its file once. Leave function signatures to the code. -->

## Contracts
<!-- External surfaces others depend on: APIs, tables, queues, webhooks. -->

## Operations
<!-- Where it runs, how it deploys, where the runbooks are. -->

## In the repo
<!-- Links to canonical in-repo docs (README, architecture notes) — this page
     summarizes; the repo details. -->
