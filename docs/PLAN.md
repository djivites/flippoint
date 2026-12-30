# Plan

Every PRD requirement is in scope. The PRD's Streamlit page is replaced by a Next.js frontend with a FastAPI backend, so the web app gets its own phase and evaluation becomes phase 6.

| Phase | Work | Requirements | Status |
|---|---|---|---|
| 0 | Setup, Docker, keys | | Done, except team registration |
| 1 | Runner, flips, flip point, workaround | R1 to R5 | Done |
| 2 | AI tests, proof gate, research, seven verdicts | R6 to R9 | Done |
| 3 | Capture script, GitHub issues, proof card, where to look | R10, R11, R13 | Done |
| 4 | Find and prove a pair of causes | R12 | Done |
| 5 | FastAPI backend and Next.js frontend | R10, R11, R12, R13 | Done |
| 6 | Evaluation, README, demo script, submission | Quality targets | In progress |

## Phase 4: two causes

- [x] Split the differences into groups and shrink the failing group (`backend/proof/groups.py`)
- [x] Prove the pair and show the four-run table
- [x] Let check 6 of the verdict accept a proven pair
- [x] Add a planted two-cause demo

Exit check: a planted two-cause bug is found and proven.

## Phase 5: web app

- [x] FastAPI: start an investigation, stream live progress, read results, approve a test, load a GitHub issue
- [x] Next.js: report input, test with gate results, live flips, proof card, past investigations
- [x] Let the maintainer edit a test and put it through the gate again
- [x] Remove the Streamlit page once the new one does everything it did

Exit check: someone outside the team goes from issue to proof card without help.

## Phase 6: evaluate and submit

- [x] 30 planted cases: 12 one cause, 6 two causes, 6 fail everywhere, 6 no bug
- [x] 3 to 5 real, solved GitHub issues, with their own threads hidden from Tavily
- [x] Three trial cases on Groq
- [ ] Full run on the final AI provider: report correct verdicts by type, false "Switch found" verdicts, test runs with and without Tavily ranking, and the AI's answers without running anything
- [x] 3D console and globe on the page, driven by real results
- [x] README with setup, limits and prior work
- [x] Demo script, with a tool that performs and times it (`scripts/rehearse.py`)
- [ ] Backup video, and three rehearsals by the people presenting
- [ ] Put the final scores in the README and the demo script
- [ ] Switch to Nebius and retest

Exit check: the project runs from a fresh clone using only the README.
