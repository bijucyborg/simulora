## Summary

<!-- Describe what this PR changes and why. Link related issues with `Closes #123`. -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] New feature / block / pack / connector
- [ ] Documentation update
- [ ] Performance, security, or refactoring improvement

## Verification & Checks

- [ ] **Backend:** `.venv/bin/ruff check . ../tests ../scripts ../demo` and `.venv/bin/python -m pytest -q -n 2` pass.
- [ ] **Frontend:** `npm test` and `npm run build` pass (if `web/` touched).
- [ ] **Connectors:** `npm test` passes (if `connectors/` touched).
- [ ] **Licenses:** `scripts/check_licenses.py` passes (if dependencies changed).
- [ ] **Invariants preserved:**
  - [ ] AI never writes solver code; `verify.py` does not import from `solve.py` / `contribute.py`.
  - [ ] Solver behavior remains deterministic (`make_solver`, fixed seeds).
  - [ ] New endpoints declare access types (`access.py` & `test_access.py`); new workspace tables enforce RLS (`WALLED`).
  - [ ] Connector errors and LLM provider errors are never logged or returned raw.
  - [ ] Docs updated where user or admin behavior changed.

## Screenshots / Demo (if UI changed)

<!-- Attach before/after screenshots or a short recording if modifying `web/`. -->
