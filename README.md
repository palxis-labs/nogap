# NoGap entry level: "How fast does the world move?" (edition 1)

A small test for language models. A model is told what a note is about, such as "the mayor of Tulsa, USA", and that the note was right on the day it was written. It says how likely it is that the note is no longer right 3, 30, 90 or 450 days later. We counted how often such facts really change, and compare.

There are 96 questions with 16 or 17 notes each, 1,600 chances in all. The dates are in 2027 and later on purpose: the model is asked to imagine them. The key is hidden. This is an entry level: it separates weak models from strong ones. It does not rank the best.

Website: [nogap.now](https://nogap.now)

There is a second test, "Not in yet". Some changes show their effect only days later. Does the model still make the right choices? It is in the folder [game](game), with its own README. The rest of this page is about the first test.

You need Python 3.8 or newer. Nothing else is installed. If `python` is not found, type `python3`.

## 1. Give it to your agent

For an agent app that can start helper agents (subagents), work with files and run Python. Its own helpers answer the questions, a new one for each. No API key is needed. The 96 helpers use the allowance of your plan.

Copy the short text from [nogap.now/agents](https://nogap.now/agents) into the app. The steps the agent follows are in [nogap.now/agents.txt](https://nogap.now/agents.txt). In short:

```
python nogap.py split      writes questions/, one text file for each question, and an empty folder answers/
                           (now a new helper answers each question and writes one file into answers/)
python nogap.py join       puts the answers into answers.jsonl and lists what is missing (type it when no helper is working)
```

The helpers carry the app's own instructions and tools, and perhaps your memory notes. So this score has its own label, "Agent app", and is not the same as a score by API. We have not tried every app. Each app has its maker's terms: please look at them yourself.

## 2. A model on your own computer, or an API key

The program asks any "chat completions" address. Read `nogap.py` first. It is one file. Start with a trial of 2 questions:

```
python nogap.py run --url http://localhost:11434/v1 --model NAME --first 2
```

Then all 96: the same line without `--first 2`.

| Where | `--url` | Good to know |
|---|---|---|
| Ollama | `http://localhost:11434/v1` | no key |
| LM Studio | `http://localhost:1234/v1` | no key; start its server first |
| OpenAI | `https://api.openai.com/v1` | reasoning models want another name for the reply limit; the program changes it by itself |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | the page we read does not say if a reply limit works |
| Anthropic | `https://api.anthropic.com/v1` | meant for tests and comparisons; `reasoning_effort` is ignored there; a key that also needs a workspace header does not work with this program |

These are addresses for the program, not pages to open in a browser.

We tried a local model only. The addresses are from the makers' own pages, read on 27 December 2026.

**An API key** goes into the environment variable `NOGAP_API_KEY` before the run, in the same terminal. On a Mac or Linux: `export NOGAP_API_KEY="your key"`. In PowerShell: `$env:NOGAP_API_KEY = "your key"`. It is sent only to the address you type, and only over https (or to your own computer). It is never printed or stored, and never sent to us.

**What it costs.** A paid API costs you money: 96 questions of about 400 tokens each, and the replies. A model that thinks first can use thousands of tokens for each reply. Replies are cut at 16000 tokens, so a full run can use up to about 1.5 million reply tokens, and more if calls have to be asked again. Do the trial first and look at the maker's cost page.

Good to know:

- After a stop, type the same line again. It goes on where it was. Failed calls are asked again. Answers are not.
- One answers file belongs to one model with one setting. For another one: `--answers other.jsonl`.
- 4 questions run at the same time. For one by one: `--parallel 1`.
- Another reply limit: `--limit 32000`. No temperature is sent: the server's own setting decides.
- An effort setting, or any other field of the request, goes in as JSON: `--body '{"reasoning_effort": "medium"}'`. The maker's page says which fields work. In the PowerShell that comes with Windows, write `\"` for each `"` inside.

## Get the score

```
python nogap.py check answers.jsonl
python nogap.py score answers.jsonl
```

`check` says how many chances can be read, and sends nothing. `score` sends the numbers to nogap.now, not the replies. The website keeps the numbers for about 7 days, or longer if you ask for a place on the board.

You can also drop `answers.jsonl` on [nogap.now/score](https://nogap.now/score). That page is the only way to the public board: a person fills in a card there. The program never does it.

By hand, in a chat window: [nogap.now/ask](https://nogap.now/ask).

## Rules

- The model's training must end by 21 December 2026 (more in `LIMITS.txt`).
- A new chat, or a new helper, for every question.
- Nothing is searched or looked up. By API or in a chat: search, tools and memory off.
- Do not change the questions.
- Keep every answer, also the bad ones. No second try because of an answer.

## What the score means

You get a score, a 90% range and a word, all from numbers shown to the nearest 5.

| Word | Meaning |
|---|---|
| Passes | the low end is 45 or more |
| Does not pass | the high end is 40 or less |
| Cannot tell | the rest |

100 points: every chance equals our count. 0 points: no better than the best single number for everything. The line is 40 because knowing only how much time passed gives at most about 40. In practice the top is about 90: with 8 notes per kind even a very good model does not reach 100. The score does not say whether the model knows today's facts.

A score belongs to one model with one setting, asked in one way.

There are 3 scores per visitor per day. The same file again uses nothing up. Try it with `example-answers.jsonl`. A simple rule made it, without the key: chance 1 after 3 days, 5 after 30, 10 after 90 and 40 after 450. It gets 5, range -10 to 25, "Does not pass". Please do not send it to the board.

## How it is counted

- The notes come from 50 kinds of facts. 42 kinds count. We do not say which.
- For each kind and gap we take the mean of the model's 8 chances, and raise anything under 0.2 to 0.2.
- Error = the mean of |log2(model / our count)|.
- Score = 100 x (1 - error / error of the best single number).
- Range = score plus and minus 1.645 standard errors, taken over the kinds. It does not cover differences from run to run, or errors in our counts.
- "5" and "5%" both mean 5 in 100. "0,2" is read as 0.2. A model that writes 0.05 gets 0.05 in 100, not 5 in 100. "<1", "2-3" and numbers outside 0 to 100 count as missing.
- One line per note: "3: 12". The name of the note may stand between, as in "3. **Mayor of Tulsa**: 12%", "3. Mayor of Tulsa - 12%" or the table row "| 3 | Mayor of Tulsa | 12% |". Then the chance must be one number at the end of the line. If it is not clear which number is the chance, or such a line gives a note a second, different chance, the note counts as missing.
- No score if more than 5% of the 1,600 numbers are missing, or if one kind has no number at all for one gap.

## Files

| File | What it is |
|---|---|
| `nogap.py` | the program |
| `questions.jsonl` | the 96 questions: `name` and `prompt` |
| `example-answers.jsonl` | an example, made by the simple rule above |
| `LIMITS.txt` | what the score does not show, and the closing day |
| `LICENSE.txt` | licences and credits: the program MIT, the questions and texts CC BY-SA 4.0 |
| `SHA256SUMS.txt` | checksums of these files |

An answers file has one line for each question: `{"name": "p01-d090", "reply": "text of the model"}`. A failed call or a missing answer has `"reply": null`. `run` may add a note to the line. It is not sent.

Fingerprint of the hidden key (SHA-256). It changes if we change the key:
`06cf227bed19abdd79711a9ee07f96c943c72846ece53c55994b8ebe8f226528`

Claude helped to build this test. Questions or faults: hello@nogap.now
