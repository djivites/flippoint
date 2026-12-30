# Plan

Every PRD requirement is in scope. The PRD's Streamlit page is replaced by a Next.js frontend with a FastAPI backend, so the web app gets its own phase and evaluation becomes phase 6.

| Phase | Work | Requirements | Status |
|---|---|---|---|
| 0 | Setup, Docker, keys | | Done, except team registration |
| 1 | Runner, flips, flip point, workaround | R1 to R5 | Done |
| 2 | AI tests, proof gate, research, seven verdicts | R6 to R9 | Done |
| 3 | Capture script, GitHub issues, proof card, where to look | R10, R11, R13 | Done, page to be replaced in phase 5 |
| 4 | Find and prove a pair of causes | R12 | Done |
| 5 | FastAPI backend and Next.js frontend | R10, R11, R12, R13 | Next |
| 6 | Evaluation, README, demo script, submission | Quality targets | |

## Phase 4: two causes

- [x] Split the differences into groups and shrink the failing group (`groups.py`)
- [x] Prove the pair and show the four-run table
- [x] Let check 6 of the verdict accept a proven pair
- [x] Add a planted two-cause demo

Exit check: a planted two-cause bug is found and proven.

## Phase 5: web app

- [ ] FastAPI: start an investigation, stream live progress, read results, approve a test, load a GitHub issue
- [ ] Next.js: report input, test with gate results, live flips, proof card, past investigations
- [ ] Let the maintainer edit a test and put it through the gate again
- [ ] Remove the Streamlit page once the new one does everything it did

Exit check: someone outside the team goes from issue to proof card without help.

## Phase 6: evaluate and submit

- [ ] 30 planted cases: 12 one cause, 6 two causes, 6 fail everywhere, 6 no bug
- [ ] 3 to 5 real, solved GitHub issues, with their own threads hidden from Tavily
- [ ] Report correct verdicts by type, false "Switch found" verdicts, test runs with and without Tavily ranking, and the AI's answers without running anything
- [ ] README with setup, limits and prior work
- [ ] Demo script, backup video and three rehearsals
- [ ] Switch to Nebius and retest

Exit check: the project runs from a fresh clone using only the README.
