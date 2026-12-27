# CI report - v1.3.0

| stage | result | detail |
|---|---|---|
| version | PASS | VERSION=1.3.0 consistent across web, python, export files, docs, README, CHANGELOG |
| lint | PASS | 12 Python files compile (pyflakes not installed, skipped) + 3 workflow files parse |
| js | PASS | 5 scripts pass node --check |
| unit | PASS | Ran 23 tests (rules vs brute force, Flask routes, history file, lock/delete) |
| build | PASS | docs/ rebuilt twice, identical (sha 61fda1cb68) |
| drift | PASS | flag set and docs/ match src/ and vendor/ |
| e2e | PASS | Ran 18 tests (PWA files, offline reload, install metadata, delete/lock, date format, history file, JS=Python engine, sandboxed frame) |
| package | PASS | 3 packages built and verified; packaged Python app started and served v1.3.0 |
