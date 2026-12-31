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
- [x] Full run on the final AI provider: report correct verdicts by type, false "Switch found" verdicts, test runs with and without Tavily ranking, and the AI's answers without running anything
- [x] 3D console and globe on the page, driven by real results
- [x] README with setup, limits and prior work
- [x] Demo script, with a tool that performs and times it (`scripts/rehearse.py`)
- [x] Demo video with a spoken explanation (`scripts/make_video.py`)
- [ ] Three rehearsals by the people presenting
- [x] Put the final scores in the README and the demo script
- [ ] Switch to Nebius and retest

Exit check: the project runs from a fresh clone using only the README.

## Known bug

- [ ] The proof gate compares a reported value such as 1.9 as a number, so it rejects a correct test when the project returns the text "1.9" (evaluation case `all-sort`). Fix it, then run the whole evaluation again before changing the score.

## Next: changes that help the demo win

In this order. Work on a branch named `phase-7-demo-impact`. After each one, run the tests and `scripts/rehearse.py`.

1. [x] **Let a judge flip the switch.** On a timezone result, add a list of cities. Choosing one runs the accepted test in a container on the reporter's setup with that city's timezone, then moves the console and the globe.
   - Reuse `Runner` and the saved test. The page needs one new API call, and it must accept only known timezone names.
   - Show that it is a live run. The clock stays at the test's moment, so say so next to the result.
   - Done when: Dubai fails, London passes, and a judge can do it without help.
2. [x] **Show the switch within 45 seconds.** Reorder `docs/DEMO.md`: vague issue, pass, fail, pass, then how it works. Move the proof gate later and update the timings in the script.
   - A live run takes about 22 seconds, so start it in the first sentence.
   - Done when: the rehearsal shows pass, fail, pass before 0:45.
3. [x] **Use one real GitHub issue in the demo.** Add Werkzeug issue 2789 (`url_quote` removed in 3.0.0) as a demo, from `eval/real.py`. It replaces the NumPy demo in the three minutes; NumPy stays on the page.
   - Built as `demo/flask_site`, a small app with the Flask and Werkzeug versions from the issue, so that the guilty package is not imported directly. The page says so and links to the issue.
   - Done when: it is found from the issue text three times in a row.
4. [x] **Make Tavily's value visible.** On package results, show how many test runs the switch took in Tavily's order and in the plain order.
   - Correction: the "7 against 11" from the trial compared Tavily with alphabetical order. Against FlipPoint's own order without a search, that case needed 7 runs both ways.
   - The proof card shows the package's place in the order with and without the search. The evaluation measures the runs.
   - Done when: the page and the demo use measured numbers, including cases where the order did not help.
5. [x] **Download the test.** Add a button on the proof card that saves the accepted test as a `.py` file, with the issue, the switch and the extra packages it needs in a comment at the top.
   - Offer it only after a maintainer approves the test.
   - Done when: the file runs with `pytest` in the demo project, fails on the reporter's setup and passes on the working one.
6. [x] **The maintainer's list.** One table of every investigation, sorted by verdict: issue, verdict, cause, and what to do next. Clicking a row opens it.
   - Needs the full 35-case run first, because the table should show real results.
   - Give a source for "40 issues a week", or do not say it.
   - Done when: all 35 cases appear with their real verdicts, wrong ones included.

## Phase 8: start from a GitHub link

1. [x] **Fill in everything from the link.** Code, Python and package versions come from the issue, and each one is checked against its text. The other packages come from the date of the issue.
2. [x] **Find a working setup without help.** Try 6, 12 and 24 months before the issue, then 4 and 12 months after it.
3. [x] **Show the bug before looking for the cause.** A person confirms it.
4. [x] **Python 3.8 to 3.10.** They get older test tools, because the newest need Python 3.11.
5. [x] **A film that starts on GitHub.** `scripts/make_video.py` opens the real issue pages and starts with no saved AI replies.
