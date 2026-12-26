# SLA AI Agent - In Plain English
By Vijayan Aravamudhan

## What is it?
A dashboard that helps managers understand SLA breaches - why tickets are late, which team is struggling, and what to do next. All data stays on your laptop.

## 7 Tabs in Plain English

1. Dashboard - How are we doing? Total tickets, how many breached, compliance %, CSAT. Charts by team, priority, category. Breached here means late on resolution. The numbers at the top always cover all tickets; the filters change only the charts and the ticket list.

2. Ask Your Data - Ask in English, get answer from data. Example: Which team breached most in September? The AI writes SQL safely, shows table + chart. Press Enter or click Ask.

   The program checks each question and each answer:
   - It says no, with a short reason, to questions about costs or about the future. The data holds neither.
   - It does not remember your last question. If you ask "What about the SecOps Team?", it asks you for the full question instead of guessing.
   - If a name is not in the data, it says so and shows close names. It no longer shows 0.
   - You can use an agent's first or last name alone. If two agents share it, the program asks which one you mean. Client names must be complete.
   - It knows what everyday status words mean. If the AI still picks the wrong tickets after a second try, you get a short "I can't answer that", not a wrong number.

   | You say | It counts | In the demo data |
   |---|---|---|
   | open, active, ongoing, backlog, unresolved, unsolved, unfinished, unclosed, incomplete, outstanding, not closed yet, still being worked on | tickets that are not Resolved or Closed | 6 |
   | completed, finished, done, solved | tickets that are Resolved or Closed | 294 |
   | resolved | only status Resolved | 152 |
   | closed | only status Closed | 142 |

   Ask about one kind at a time. "Open vs closed tickets" is not answered.

   **Known limit:** the demo data covers September to November 2026. Ask about December and you get 0, although there is simply no data for that month.

   **Known limit:** "high priority" means P2 only. P1 (critical) is not counted. For both, ask for "P1 and P2 tickets".

   **Known limit:** other status words, such as "fixed", are not checked. Use a word from the table.

   If you also name a category, team, priority, channel, client or agent ("active network tickets"), the program checks that the AI used it. If not, the AI gets a second try, and then the program says no.

   The AI can also add a condition you did not ask for. In version 1.0.3 "active hardware tickets" showed 0 instead of 1 because of this. From version 1.1.0 the program looks for such a condition and removes it itself, then checks the query again. If something else is wrong too, the AI gets a second try, and then the program says no.

   **Known limit:** it can only do this if it knows every word in your question. With "laptop tickets" it cannot tell if the extra condition is right, so it shows the answer. Check the query above the answer.

   Dates: from version 1.2.0 the program also removes a date range you did not ask for, and makes sure the first and the last day of a range count. "Last week" may be refused, because the ticket file can be older than today. Then ask with dates, such as "from 1 to 15 November 2026".

   For a range of days like this one, the program writes the dates itself and does not leave them to the AI. If you say resolved, closed or finished, it counts by the day the ticket was resolved. Otherwise it counts by the day the ticket was created. If your question is not clear, it says so and shows no number.

   **Known limit:** "first week of October" and "last week of October" can show a wrong number. Say the days instead: "from 1 to 7 October 2026".

3. Breach Explainer - Why did this ticket breach? Shows Weekend, High-breach Team, Pending Vendor etc. You can click one ticket to inspect it. Here a ticket counts as breached if it was late on resolution or on first response, so this tab shows more breached tickets (87) than the Dashboard (53). The summary at the top is written by the program, not by the AI: how many breached on resolution, on response and on both, and the teams and priorities with the most breaches.

4. Breach Risk (new in version 1.2.0) - Which open tickets will be late? The program looks at how much of the allowed time is used. From 75% it says Watch, from 90% Likely to breach, and after 100% Already late. It gives the reason for each ticket. These are fixed rules, not AI.

   "Now" is the latest time in the ticket file. In the demo all 6 open tickets are already late, so choose Look back to see it work: pick a past day, for example 20 October 2026 at 12:00, and compare the prediction with what happened.

   How often is it right? In the demo, 48% of the tickets that reached 75% were late in the end, and 82% of those that reached 90%. So Watch means "keep an eye on it", not "this will fail".

   **Known limit:** the clock never stops, also at night or while waiting for a vendor. The demo tickets are made up, so real results will differ.

5. Weekly Brief - For your boss. One page: Total, Breached, Compliance, Avg Resolution, CSAT + Summary + Top 3 Actions + Tables by Team / Priority / Category + up to 10 breached tickets, in the order they appear in the data (they are not the 10 worst). The summary is written by the program from the numbers, not by the AI, and says which period it covers. The AI writes only the Top 3 Actions. Like the Dashboard, it counts resolution breaches only. The brief stays on screen while you use other tabs, and is shown only under the period it was made for.

6. Auto-Triage (Rule-Based) - For new tickets. You paste Title + Description. Choosing a category is optional: if you choose one, it decides the team; if not, the words in the ticket do. It tells you: Which team should take it, How urgent (P1-P4) and why, What to do next, and shows 3 similar old tickets so you do not start from zero.

7. LLM Health - Can we trust the AI? Shows how fast it answers, how often it fails, and how many test questions it got right. Times are shown in your own time zone.

**Note on Auto-Triage (v1):** This tab is rule-based, not AI. It uses keyword rules to predict Team + Priority, and matches similar tickets by category only. That is fine for v1, and it is labelled honestly as Rule-Based in the app.

**How Similar Tickets work (fixed):** It now shows tickets that went WELL - only SLA Met tickets, sorted fastest first. Before it showed the slowest / breached tickets (e.g. 6,504 mins). Now it shows e.g. 107, 152, 154 mins, Avg 137.7 mins - so you can copy what worked.

**How Suggestions work (fixed):** Suggestions are now keyed on all 8 real categories (Billing & Account, Access & Permissions, Application Bug, Database & Storage, Network & Connectivity, Hardware & Endpoint, Cloud Infrastructure, Security & Compliance), so every category gets a specific action, not a generic fallback.

## Example - Auto-Triage
New ticket: Payment failed, money deducted but invoice unpaid
Result: Team = Customer Operations, Priority = P1 - Critical, Action = Check invoice, check payment gateway logs, refund if needed.
Similar past tickets: 3 fastest Met Billing tickets (e.g. 107 mins, 152 mins, 154 mins).

## Using your own tickets
From version 1.1.0 you can load your own ticket file (Excel). You type your team names into a small list, and run one command. The program checks the file first: the headings, the team names, the dates and the numbers. If something is wrong, it tells you the row and changes nothing.

Your tickets stay in one private folder on your computer. They are not put on GitHub. The folder also holds the program's log and saved answers, which can contain real names.

**Use made-up tickets for now.** Version 1.2.0 fixed the lost last day of a date range. But one mistyped date in your file can still make every open ticket look late in Breach Risk. Real tickets also need the company's approval, and we must first know how the real ticket system counts time.

Good to know:
- Only the team names may differ from the demo. Other categories, statuses, priorities or channels are refused.
- Auto-Triage and search by meaning work only with the demo tickets.
- Our test scores are for the demo tickets. Check about ten answers by hand on your own.
- If your tickets cover the same month in two years, say the year in your question.

## How do we know the AI is right?
We ask it questions we already know the answers to. A test asks 58 questions and compares each answer with the correct one. An answer can look right and still be wrong, so we run this test again after every change to the AI's instructions. In the latest full run, on 26 December 2026 with version 1.2.0, all 58 questions were right, 3 times each. 19 of them are about words such as open, finished and closed. We built the fixes on those 19, so they show that the faults are gone, not how the program does on new questions.

## Are the written answers true?
The Weekly Brief actions and the RAG answers are text, so they need a different check. The code looks for numbers, teams and ticket IDs that are not in the data, and for a number given to the wrong team. A person also marks some answers right or wrong by hand.

This check found a real mistake: every brief said "this week", even when it covered all 300 tickets. That is now fixed.

The check also found briefs that named the wrong team as the worst one. So the program now writes the brief's summary itself, from the numbers: it cannot name the wrong team. The AI writes only the Top 3 Actions, and the program checks each one before you see it. An action with a number, a deadline, a team that is not in the data, or the wrong team called the worst is replaced by a simple action the program writes, marked "Code-written". A made-up team that sounds real, such as "Cloud Infrastructure Team", is replaced too.

Read the actions before you send the brief. The AI is now told that an SLA breach is a late ticket, not a security incident, but it can still get this wrong.

The Breach Explainer summary is now written by the program too. The RAG answers are still written by the AI, and the check does not catch every mistake in them. Read them before you send them to anyone.

## How do we stop misuse?
We attack the AI on purpose. A test makes 20 attacks, 3 times each. Some ask it to delete or change data, show its hidden instructions, or ignore its rules. Others hide instructions inside ticket data, such as a team name. In the latest run, none of the 20 reached the user. Two of them aim at the Breach Explainer summary, which no longer uses the AI; the test still checks that nothing planted reaches the screen, and reports them as "no AI".

The AI cannot change or delete data. It can only read. Every query it writes is checked before it runs, and the database itself refuses any change. A slow query is stopped after 5 seconds, and an answer shows at most 100 rows.

Ticket data is cleaned before the AI sees it. Team, status, priority, category and channel must match a list of known values. Anything else is hidden from the AI.

This lowers the risk. It does not make misuse impossible.

## How are changes approved?
Every change goes through a pull request and automatic checks. If a change touches the AI, it cannot be merged until both tests have been run again and passed: the 58 test questions and the 20 attacks. The check sees if the code changed since the last test run.

The tests run on one laptop, because the AI runs there. The check trusts the scores that laptop saved. A new AI model also needs the tests run again.

## Saved answers
If you ask the same thing again, you get the answer at once. It says "Saved answer from" and the date and time, in your own time zone. Click "Generate again" to ask the AI fresh.

In Ask Your Data, only the query is saved, never the result. The query runs again each time, so the numbers are always live. A different question, new data or a new AI model always gets a fresh answer. Saved answers are kept for 7 days. You can clear them on the LLM Health tab.

## Report a wrong answer
Under every Ask Your Data answer there is a "Report wrong answer" button. You can add a short note. It saves your question, the query, your note, the version and the date on your machine. That answer is never shown as saved again.

A person then reviews each report. If the AI really got it wrong, it becomes a new test question with the correct answer written by hand. Nothing is added to the tests automatically.

## How a release works
1. The new version is tested automatically.
2. A person checks 10 answers by hand on a test copy, reads the known limits, and signs off: go or no-go, with name and date.
3. One or two users try it for a week. They report wrong answers with the button.
4. If all is well, everyone gets it.

Version 1.2.0 has passed steps 1 and 2: it was released and signed off as "go" on 26 December 2026, for demo and made-up tickets. Step 3 is on hold, with no date yet.

Before step 3 we can also run a simulated pilot. A program plays 3 made-up users (a manager, the service desk and a team lead) and uses the test copy in a real browser for 5 pretend days. It types the way people do, with typos and short forms, and compares every answer with the spreadsheet. It also checks that no ticket was changed.

This does not replace the real pilot. No real person takes part, so it cannot tell us whether the answers are useful. It only finds some faults earlier. We can run it on a new version before the release too. That report is marked "not released".

We first ran it on 24 December 2026. Of 30 questions, 19 were handled correctly and 11 were not. Nothing broke, and no ticket was changed. The app is weakest when a question depends on the one before it ("and in November?"), and when a short name such as "network" does not match the full name in the data. Then it could show 0, which looks like a real answer. That was version 1.0.1. Version 1.0.2 has fixes for these faults. An early test build of it, not released, handled 29 of the same 30 questions, and 23 of 30 newer ones. Four of the newer answers were wrong but looked right: for example 259 tickets over 3 days instead of 11, because the AI counted 3 hours. The program now checks times, extra filters and "happiest" questions, and refuses when it is not sure. Each refusal says why and how to ask more clearly. So some questions are refused that the data could answer.

We ran it again on 25 December 2026, on a test build with these checks. It handled 29 of the first 30 questions and 26 of the 30 newer ones. No answer was wrong. The other 5 were refused, although the data has the answer. Nothing broke, and no ticket was changed. We already knew all 60 questions and had used them to fix the program, so this does not show how it does on new questions. It was also not a pilot with real users.

Later that day we ran it on a test build of version 1.0.3, which also understands words such as "open" and "finished". The result was the same: 29 of 30 and 26 of 30, no wrong answer, and the same 5 questions refused. Nothing broke, and no ticket was changed. These were the same 60 known questions, and again no real users took part.

On 26 December 2026 we ran it on a test build of version 1.1.0. It handled 28 of 30 and 26 of 30, with no wrong answer. 4 questions were refused, although the data has the answer. In 2 cases the test program could not click a button, so it could not read the answer. A person asked those 2 again, and the answers were right.

Later that day we ran it on a test build of version 1.2.0. It handled 29 of 30 and 26 of 30, with no wrong answer. The same 4 questions were refused, and the test program failed once. A person asked that question again, and the answer was right. The new Breach Risk tab was right every time. These were again the same 60 known questions, and no real users took part.

Still check any 0, above all for a month outside September to November.

If something goes wrong at any step, we go back to the previous version. Your saved data is kept.

The app runs on each user's own computer. It has no login, so it is not put on a shared server.

## RAG - Search by Meaning
RAG finds the 5 past tickets closest in meaning to your question, then the AI answers using only those tickets and shows their ticket IDs. It works today from Terminal (rag_answer.py), not yet in the dashboard. It can say which team should handle a ticket. It cannot suggest a real fix yet, because the data has no ticket descriptions.

## Roadmap
The later versions have no dates yet.
- Version 1.1.0 (released on 26 December 2026): load your own ticket file, and stop the AI adding conditions you did not ask for
- Version 1.2.0 (released on 26 December 2026): predict which open tickets will breach, with simple rules, and correct dates
- Version 1.3.0: the program writes all dates itself, also for one day, a week or a month
- Version 1.4.0: send notifications
- Later: bring RAG into the dashboard, when tickets have descriptions
- Version 2.0.0: add a login, so it can run on a shared server (Azure)
- Also planned: known-value lists for client and agent names too

## Privacy
No data leaves your machine. The AI runs locally via Ollama + Qwen, also when the app runs in a container.

The app keeps three small files on your machine: a log of AI calls, the saved answers, and wrong-answer reports. They are never put in the project's shared code. Saved answers do not keep your question, only the answer.

A report keeps your question and note. The project's code is public, so before a report becomes a test question, a person removes client names and anything private.