# GitHub backup — STAGED, awaiting repo creation

- **Staged:** Mon Dec 14, 2026 (Jason approved: "Repo TaskSplit and Call4Me too")
- **Target repo:** jasethepeople/tasksplit-studio (private, empty, no README — Jason creates it; the Muse GitHub App cannot create repos, 403)
- **Source dir:** ~/workspace/tasksplit-return-2/
- **Manifest:** ~/workspace/tasksplit-return-2.muse-paths (NUL-delimited, 42 files, ~428 KB content — within snapshot limits)
- **Push fires:** via the daily GitHub push check once the repo exists, following /opt/hatch/connectors/github/references/snapshot-push.md

## Tree state
Closed out Dec 14, 2026: 4/4 backend tests passing, start.sh/test.sh/build.sh launchers built and verified, live flow run end to end (see CLOSEOUT-REPORT.md in this tree). Hygiene done at closeout: shipped .pyc files and the providers.py.tmp leftover deleted; no __pycache__, caches, databases, or real .env present (data/ holds only .gitkeep).

## Secrets scan
CLEAN — no private keys, no provider token patterns (GitHub/OpenAI/Stripe/AWS/Google/Slack), no Bearer tokens, no credential assignments. One scan candidate reviewed: none in this tree. All 42 files are valid UTF-8 text. Nothing excluded from the push set.

## Notes
- This STAGING-NOTE.md is deliberately excluded from the manifest (staging metadata, not project content).
- VERIFY-REPORT.md and CLOSEOUT-REPORT.md ARE included in the push set — they are the verification record for this tree.
