# Demo script

Three minutes. One person speaks and one drives. The lines under **Say** fit their time at a normal speaking pace, and `scripts/rehearse.py` performs everything under **Do**.

## Before you start

1. Plug in the laptop. On battery the first run took 51 seconds instead of 22. Start Docker Desktop, and stop containers you do not need.
2. Run `python scripts/rehearse.py`. It must end with `Ready to present`. This also builds the containers and saves the AI and search replies, so the live runs are quick.
3. Run `python api.py` and open http://127.0.0.1:8000 in a full-screen window.
4. Open a terminal in the project folder and type this without pressing Enter:

   ```
   python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
   ```

5. Turn off notifications. Open the backup video in another window.

## 0:00 to 0:25: a vague bug, already running

**Do:** Pull the **Python** lever and press **Investigate** during the first sentence. Let the levers move while you speak.

**Say:** "*Dates are wrong, please fix.* That is the whole bug report. The app works for the maintainer. The reporter's computer differs in three ways: Python, a package and the timezone. We guess Python. FlipPoint doesn't guess. AI writes one test from the report, and every lever you see moving is a real run in a locked container."

## 0:25 to 0:45: the switch

**Do:** Nothing. The proof plays by itself when the run ends. If you missed it, press **Replay the proof**.

**Say:** "And there it is. Working setup: pass. Add only the timezone: fail. The reporter's setup: fail. Take only the timezone away: pass. On, off, both ways, three times each. It was never Python. Plain code decides this, not AI."

## 0:45 to 1:10: the judge flips it

**Do:** Scroll to the globe. Ask a judge for a city, or press **Dubai** and then **London**.

**Say:** "Don't trust our recording. Pick a city, and we run the test there now. Dubai: fail. It is already next year there. London: pass. Same code, same moment, only the timezone changed. These are new containers, started when you chose."

## 1:10 to 1:35: can we trust the test?

**Do:** Switch to the terminal and press Enter.

**Say:** "But AI wrote that test. Can we trust it? Not by default. This test looks fine, but the way it freezes the clock resets the timezone, so it would hide the bug. FlipPoint's gate rejects it and says why. A test must fail like the report, three times, before it counts."

## 1:35 to 1:55: the proof card

**Do:** Switch to the page. Press **Go to the proof card**. Press **Copy** beside the workaround. Press **Approve test**.

**Say:** "The proof card says where the bug starts: UTC plus four fails, plus three thirty passes. It gives a tested workaround. The maintainer approves, and downloads the test for the project."

## 1:55 to 2:30: a real GitHub issue

**Do:** Scroll up. Choose **Real issue**. Press **Investigate**. When it finishes, scroll to **Sources**.

**Say:** "Now a real issue, Werkzeug 2789, with the Flask and Werkzeug versions it names, in a small app we wrote. Seven packages changed. Tavily searches their release notes, and AI chooses the order. Werkzeug goes first. Without the search it would be last. The order saves time here but never decides the verdict. Proof: the new Werkzeug breaks it, and the old one fixes it, with the source beside it."

## 2:30 to 3:00: numbers, limits, close

**Do:** Press **All issues**. Leave the list on the screen.

**Say:** "Here is a maintainer's list: every issue, its verdict and what to do next. Thirty-five are test cases with known answers. FlipPoint got thirty-two right and never named a wrong switch. The same AI alone got twenty-six and named two wrong ones. FlipPoint covers Python versions, packages and timezones, and at most two causes together. Other tools give an opinion about a bug. FlipPoint gives you its switch."

> These numbers are from the full run on Groq on 31 December 2026. If you present with another AI provider, run the evaluation again and change them.

## If something goes wrong

| Problem | Do this |
|---|---|
| A live run takes more than 40 seconds | Open the same bug under **Past investigations**. Say it is a saved run. |
| The internet is down | Carry on. The rehearsal saved the AI and search replies, so the demos still run. |
| The AI service fails on a new bug | Run `python flippoint.py demo/invoice/case_hand_test.json`. It uses a hand-written test and no AI. |
| Docker stops | Open **Past investigations**. The levers, the replay and the globe work from saved results. |
| The 3D console does not appear | Carry on. The same switches appear as buttons. |
| Anything else | Play the backup video. |

## Questions judges may ask

**Does it work on a real issue you did not prepare?** Paste its link on the page. The issue needs Python code that runs by itself. New package versions take up to a minute to download. If the code cannot run alone, FlipPoint says so.

**Are the AI replies live?** In the demo they are replayed from the rehearsal. The container runs are live, and so is every city. A bug nobody has run before makes new AI calls.

**What if the AI writes a wrong test?** The gate rejects tests that do not fail like the report. One that passes the gate can still expect the wrong value, so FlipPoint shows its source and asks the maintainer to approve it.

**Why not ask an AI for the cause?** It gives an opinion. FlipPoint names a switch only after adding it causes the same failure and removing it stops the failure, three times each.

**What did it get wrong?** Three of 35. Twice the AI wrote a wrong test, and FlipPoint said "Fails on all tested setups" and asked for a human check. Once our own gate wrongly rejected the test, because it read the text "1.9" as a number, so FlipPoint asked for more information. It never blamed the wrong setting.

**Does the search save time?** Not in our evaluation: 56 test runs with it and 56 without, because the guilty packages were imported directly and FlipPoint tries those first. It helps when the package is hidden behind another one, as in the real issue, where it moves from seventh to first.

**Is the AI alone not good enough?** With a real cause it often guesses well. But in all six reports without a reproducible bug, it said the bug was real. FlipPoint was right in five of those.

**Can it find every bug?** No. It covers differences in Python version, packages and timezone. It does not cover operating systems, hardware, databases or timing between threads.

**Is it safe to run a stranger's code?** It runs in a container without network, keys or write access to your files.
