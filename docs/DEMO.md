# Demo script

Three minutes. One person speaks and one drives. The lines under **Say** fit their time at a normal speaking pace, and `scripts/rehearse.py` performs everything under **Do**.

## Before you start

1. Start Docker Desktop and wait until it is running.
2. Run `python scripts/rehearse.py`. It must end with `Ready to present`. This also builds the containers and saves the AI and search replies, so the live runs are quick.
3. Run `python api.py` and open http://127.0.0.1:8000 in a full-screen window.
4. Open a terminal in the project folder and type this without pressing Enter:

   ```
   python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
   ```

5. Turn off notifications. Open the backup video in another window.

## 0:00 to 0:25: the vague issue

**Do:** Show the page. Point at the issue. Pull the **Python** lever.

**Say:** "Here is a real kind of bug report: *Dates are wrong, please fix.* The maintainer runs the app and it works. The reporter's setup differs in three ways: Python, a package and the timezone. Which one causes the bug? Most people guess. We'll guess Python, and let FlipPoint check."

## 0:25 to 0:55: the captured report and the AI's test

**Do:** Open **Compare both setups**. Press **Investigate**. Let the levers move.

**Say:** "The reporter ran one small script. It recorded their setup and removed private details. Now AI reads the issue and the project, and writes one test. The test must fail in the same way as the report, three times, on the reporter's setup. Each lever you see moving is a real test in a locked container. And the answer isn't Python. It's the timezone."

## 0:55 to 1:15: the gate says no

**Do:** Switch to the terminal and press Enter.

**Say:** "Can we trust a test that AI wrote? Not by default. This one looks fine, but it freezes the clock in a way that resets the timezone, so it would hide the bug. FlipPoint rejects it and says why."

## 1:15 to 1:45: the switch

**Do:** Switch to the page. Press **Replay the proof**.

**Say:** "This is the proof. The working setup passes. Add only the timezone, and it fails. The reporter's full setup fails. Take only the timezone away, and it passes. Every result was repeated three times. On, off, both ways. No AI decides this. Plain code does, from the test results."

## 1:45 to 2:10: the flip point and the workaround

**Do:** Press **Go to the proof card**. Turn the globe. Press **Copy** beside the workaround.

**Say:** "Next, where does it start? FlipPoint tests offsets around the world. For this input, UTC plus three thirty passes and UTC plus four fails. So Dubai gets the wrong year and London doesn't. And here is a workaround that was tested, not suggested. The maintainer still approves the test."

## 2:10 to 2:35: twelve suspects

**Do:** Scroll up. Choose **Package**. Press **Investigate**. When it finishes, scroll to **Sources**.

**Say:** "Second bug: twelve packages changed at once. Tavily searches their release notes, and AI puts the likely one first. That changes only the order, never the verdict. NumPy is tested first, and it is the switch. There is the source, and we never had to test the other eleven."

## 2:35 to 3:00: numbers, limits, close

**Do:** Show the evaluation report from `results/eval/`.

**Say:** "We built thirty-five cases, five from real GitHub issues, and compare FlipPoint with the same AI answering alone. *[Read the correct verdicts and the false switches from the final report.]* It covers Python versions, packages and timezones, and at most two causes together. Other tools give an opinion about a bug. FlipPoint gives you its switch."

> The numbers must come from the full run on the AI provider you present with. Until then, say "the full run is still to come". Do not use the three-case trial.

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

**Are the AI replies live?** In the demo they are replayed from the rehearsal. The container runs are live. A bug nobody has run before makes new AI calls.

**What if the AI writes a wrong test?** The gate rejects tests that do not fail like the report. One that passes the gate can still expect the wrong value, so FlipPoint shows its source and asks the maintainer to approve it.

**Why not ask an AI for the cause?** It gives an opinion. FlipPoint names a switch only after adding it causes the same failure and removing it stops the failure, three times each.

**Can it find every bug?** No. It covers differences in Python version, packages and timezone. It does not cover operating systems, hardware, databases or timing between threads.

**Is it safe to run a stranger's code?** It runs in a container without network, keys or write access to your files.
