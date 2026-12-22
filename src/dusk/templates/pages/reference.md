---
type: reference
created: YYYY-MM-DD
updated: YYYY-MM-DD
source_repo:           # repository slug or cross-cutting
source_paths: []       # what to check against when validating
last_validated_commit:
ttl_days: 90
tags: []
audit_assertions:      # safe checks the audit runs against source — replace the examples (see _meta/SCHEMA.md)
  - kind: path_exists
    path: path/to/file-or-dir
  - kind: file_contains
    path: path/to/file.py
    pattern: 'regex that must match'
  # kinds: path_exists | glob_matches | file_contains; cross-cutting pages add source_repo to each
---

# <Title>

<!-- Evergreen how-to or lookup. State how the content was derived and how to
     regenerate/re-verify it, so validation is mechanical rather than archaeology.
     Follow _meta/WRITING.md: short sentences, and a table for anything looked up. -->
