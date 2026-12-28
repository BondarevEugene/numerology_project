# Библиотека знаний / Learning collections

Edition 1 (2026-12-28): 10 thematic collections / 100 independent articles in
Russian, Ukrainian and English. Each includes an explanation, everyday example,
practice task, scope/limitations and reference links. The screenshot topic lists
served as editorial subject suggestions only; articles are independently written.

Public routes:
- `/learn/collections` — complete catalog, number/subject/query filters, locale switch;
- `/learn/collections/<collection>/<article>` — individual localized material;
- `/learn/numbers/<1-9>` — suggested number reading route;
- `/learn/search?kind=study` — cross-library search, with optional explicit private saving.

Recommendations by number are editorial suggestions, not scientifically validated
classifications or personal forecasts. All users can access all topics. No implicit
tracking, medical diagnoses, investment recommendations or live generation.

`learning_collections_v1.json` is the versioned complete fallback and source release.
The portal validates all article IDs, translations, text fields and HTTPS references at
startup. Local SQLite `num_learning_draft`, `num_learning_live` and
`num_learning_revision` hold edits, confirmed publications and history. Existing
editor permissions guard `/admin/learning`; an article can be edited per locale or
imported as complete article JSON. Draft content is never public. Separate explicit
publish/discard/reset actions are audited, and stale editor revisions are rejected.
Export downloads all effective public articles; publishing is local, not a write to Neon.
If the optional database content is unavailable or invalid, the validated immutable
release remains available. Static canonical content is also packaged into the suite
container. Backup and restore use the existing deployment's SQLite volume and backup
policy, without creating a new service or changing the existing bot contract.
