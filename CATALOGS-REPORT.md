## Guesses, disagreements, and cuts

- `null` denotes the built-in **Generic built-in** option. A `catalog` field on provider analysis is ignored, so the existing explicit-preview/approval provider path is unchanged.
- Matching is merged: domain and built-in patterns match independently. This preserves generic candidates while adding domain-specific vocabulary.
- The staged context omits the original app's database, configuration, security, audit, most service modules, and frontend shell/assets. I reconstructed only the supplied source files at their normal paths and did not invent substitute runtime modules. As a result, the catalog implementation and focused unit tests are complete, but this package is not a complete runnable copy of TaskSplit Studio; the original integration suite cannot import its missing `backend.db` module.

## Matching semantics

**Merged matching.** Domain definitions are appended to built-in `COMPONENTS` and use the same per-clause regex, review, complexity, candidate, and requirement-linking logic. This is the least disruptive choice: existing generic matches remain, and domain matches are additive. `core-application` remains the fallback when no definition matches.

## Files created or changed

- `backend/catalogs/call4me.json` — new eight-component Call4Me catalog.
- `backend/catalogs/telegram-bot.json` — new six-component Telegram bot catalog.
- `backend/services/catalogs.py` — new local JSON loader, schema/regex/key validation, picker options, and visible skip warnings.
- `backend/services/analyzer.py` — accepts an optional catalog, merges definitions, links domain keys, and returns catalog metadata while preserving default analysis output apart from the required `catalog: null` field.
- `backend/server.py` — adds `GET /api/catalogs`, validates deterministic catalog IDs before job creation, records selection in `analysis.started`, and ignores catalogs on provider analysis.
- `backend/jobs.py` — passes selection into deterministic analysis and records catalog ID/name in completion audit data and job result.
- `frontend/app.js` — adds a catalog picker to local analysis and displays the last completed catalog from the project audit response.
- `docs/USER_GUIDE.md` — documents selection, local-only behavior, file location, format, and validation.
- `README.md` — records the feature and the scope limitation of the staged source bundle.
- `tests/test_backend.py` — copied the five supplied tests unchanged and added API tests for catalog listing and unknown-ID rejection/no job creation.
- `tests/test_catalogs.py` — adds five focused tests for domain matching, generic regression, malformed catalogs, collision validation, and picker data.
- `tests/fixtures/call4me-brief.md` — copied supplied Call4Me fixture.
- `examples/sample-project.md` — copied supplied example brief.
- `tests/__init__.py`, `backend/__init__.py`, `backend/services/__init__.py` — package markers.
- `test.sh` — runs the supplied integration module and catalog unit tests.
- `backend/server.py`, `backend/jobs.py`, and `frontend/app.js` were reconstructed from the supplied files under `context/`; the supplied `context/` evidence files are retained.
- `REPORT.md` — this implementation and verification report.

## No-refusal invariant

The deterministic analyzer still uses only local regex matching; catalog loading is local JSON through Python standard-library `json`, `pathlib`, and `re`. Catalog content is validated as data and never executed. Invalid catalogs are skipped with warnings, not used to veto or suppress a brief. Built-in matching and the `core-application` fallback remain, and review cues still flag candidates without suppressing them. The provider workflow remains separate and opt-in.

## Verification

`python3 -m compileall -q backend tests` — passed. `node --check frontend/app.js` — passed. Catalog loading validation — passed: both JSON files load, 14 domain components total, zero warnings. `python3 -m unittest tests.test_catalogs -v` — passed, 5/5. The Call4Me fixture matched all 8 domain components.

The required `./test.sh` ran the five catalog tests successfully, but the supplied integration suite failed during module import because the source bundle does not include `backend/db.py`. Consequently, its five original tests and two added API tests did not execute. Full output:

```text
test_backend (unittest.loader._FailedTest.test_backend) ... ERROR
test_builtin_key_collision_is_skipped_with_warning (tests.test_catalogs.CatalogTests.test_builtin_key_collision_is_skipped_with_warning) ... ok
test_call4me_fixture_matches_at_least_five_domain_components (tests.test_catalogs.CatalogTests.test_call4me_fixture_matches_at_least_five_domain_components) ... ok
test_catalog_picker_includes_generic_and_both_shipped_catalogs (tests.test_catalogs.CatalogTests.test_catalog_picker_includes_generic_and_both_shipped_catalogs) ... ok
test_default_analysis_matches_original_and_sample_still_splits (tests.test_catalogs.CatalogTests.test_default_analysis_matches_original_and_sample_still_splits) ... ok
test_invalid_regex_catalog_is_skipped_with_analysis_warning (tests.test_catalogs.CatalogTests.test_invalid_regex_catalog_is_skipped_with_analysis_warning) ... ok

======================================================================
ERROR: test_backend (unittest.loader._FailedTest.test_backend)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_backend
Traceback (most recent call last):
  File "/usr/local/lib/python3.12/unittest/loader.py", line 137, in loadTestsFromName
    module = __import__(module_name)
             ^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/workspace/Six-Builds/tasksplit-domain-catalogs/tests/test_backend.py", line 20, in <module>
    from backend import db
ImportError: cannot import name 'db' from 'backend' (/home/workspace/Six-Builds/tasksplit-domain-catalogs/backend/__init__.py)


----------------------------------------------------------------------
Ran 6 tests in 0.065s

FAILED (errors=1)
```

## Shipped catalogs

- `backend/catalogs/call4me.json`
- `backend/catalogs/telegram-bot.json`

## Manual steps

None for the catalog feature. Restoring the omitted original runtime modules is required before the existing HTTP integration tests or full application can run.
