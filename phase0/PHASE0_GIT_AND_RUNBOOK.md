# Phase 0 — Git Baseline, Branching & Runbook

Follow these exact steps to preserve your v14 baseline, open `feature/v15-foundation`, run locally, and verify CI before starting Phase 1.

## 1. Preserve Untouched v14 Baseline & Create `feature/v15-foundation` (PowerShell / Bash)
```bash
cd C:\RedLine-Rogues\redline-rogues

# 1. Verify current clean state on main
git status
git log -n 3 --oneline

# 2. Tag the current production baseline (rollback point)
git tag -a v14-baseline -m "Untouched baseline before v15 Phase 0 stabilization"
git push origin v14-baseline

# 3. Archive a local backup copy of the untouched v14 zip outside the repo
# Keep redline-rogues-v14-photoreal-openworld.zip untouched in C:\RedLine-Rogues\backups\

# 4. Create and switch to the dedicated v15 foundation branch
git checkout -b feature/v15-foundation
```

## 2. Apply Phase 0 Stabilized Frontend Files
Extract `redline-rogues-v15-phase0-foundation.zip` and copy its contents into `frontend/` (and `phase0/` at repo root):
```powershell
Copy-Item -Path ".\redline-rogues-v15-phase0-foundation\index.html",".\redline-rogues-v15-phase0-foundation\sw.js",".\redline-rogues-v15-phase0-foundation\css",".\redline-rogues-v15-phase0-foundation\js" -Destination "C:\RedLine-Rogues\redline-rogues\frontend\" -Recurse -Force
Copy-Item -Path ".\redline-rogues-v15-phase0-foundation\phase0" -Destination "C:\RedLine-Rogues\redline-rogues\phase0" -Recurse -Force
```

## 3. Run Locally (Recommended HTTP Server — Avoids `file://` SW/Fetch Quirks)
```bash
cd C:\RedLine-Rogues\redline-rogues\frontend
python -m http.server 8080
# Open http://localhost:8080 in Chrome/Edge
```

## 4. Run Automated Phase 0 Static Check + Backend Tests
```bash
# Run frontend Phase 0 static & integrity check
python phase0/scripts/phase0_static_check.py frontend

# Run backend & security test suite
python -m unittest discover -s tests -v
```

> **Known Phase 0 Backend CI Note (from v9.1 audit):**
> `tests/test_v7_security.py` (`test_syndicate_op_requires_run_token_and_chapter50_gate`) previously hit `428 CAPTCHA_REQUIRED` because earlier tests in `TestApiHardening` accumulated anti-bot risk on the shared guest user. Fix that test fixture in `feature/v15-foundation` by minting a fresh `/api/auth/guest` token inside that test so CI returns **34/34 passing**.

## 5. Commit Phase 0 Checkpoint (Never Push Untested Work to `main`)
```bash
git add frontend/ phase0/
git commit -m "Phase 0: Stabilize v14 baseline, fix 12 runtime/input/memory blockers, add diagnostics & QA docs"
git push -u origin feature/v15-foundation
```
