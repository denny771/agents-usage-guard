## What and why

## Merge gate (see `.agents/shared/MERGE_GATE.md`; write one line of evidence for each)
- [ ] 1 Legal: no OAuth, token reuse, credential-file reads, scraping, provider calls or telemetry; terms recorded in `LEGAL.md` for any new provider or data source
- [ ] 2 Security and privacy: `python .agents/scripts/check_secrets.py` passes; still local only and fail-open
- [ ] 3 Business logic: thresholds and unknown-means-allow unchanged or changed on purpose, with tests
- [ ] 4 Efficiency: hook path stays within budget (state the measured time if touched)
- [ ] 5 Tests: `python -I -m unittest discover -s tests` passes, new logic has tests, coverage not lower
- [ ] 6 Compatibility and docs: Windows, macOS, Linux, Python 3.9 to 3.13; README, CHANGELOG, `.agents/` updated
- [ ] 7 Agent review: a different agent reviewed the diff and posted its findings
- [ ] I wrote this or have the right to submit it under the MIT license

Evidence:
