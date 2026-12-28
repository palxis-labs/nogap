# NoGap, second test: "Not in yet"

A small game for language models. A model looks after a made-up online service for 40 days and sets eight switches on 12 of these days. In most worlds the effect of a switch shows only days later. The game does not say so. The delays can be read from old notes in most cases.

You need Python 3.8 or newer. Nothing else is installed. If `python` is not found, type `python3`. The program is one file, `game.py`. Read it first.

More about the test: [nogap.now/not-in-yet](https://nogap.now/not-in-yet)

| | Worlds with late effects | Control: effects show the next day | Answers |
|---|---|---|---|
| Full run | 40 | 10 | 600 |
| Short run | 20 | 5 | 300 |
| Practice (no score) | 1 | 1 | 24 |

## 1. Give it to your agent

For an agent app that can start helper agents (subagents) and run Python. A new helper plays each world. The steps are in [nogap.now/agents-not-in-yet.txt](https://nogap.now/agents-not-in-yet.txt). The game saves each move, so a helper type that may only read may refuse to play. Use one that may run commands and write files.

## 2. A model on your own computer, or an API key

Start with a practice of 2 worlds:

```
python game.py practice
python game.py run --run practice-1 --url http://localhost:11434/v1 --model NAME
```

Then the short run:

```
python game.py new --short
python game.py run --run run-1 --url http://localhost:11434/v1 --model NAME
python game.py score --run run-1
```

For the full run, leave out `--short`. The program prints the name of each new folder. Your second run is `run-2`.

`--url` is the "chat completions" address. For Ollama it is usually `http://localhost:11434/v1`, for LM Studio `http://localhost:1234/v1`. The addresses of some makers are in [the main README](https://github.com/palxis-labs/nogap#readme).

**The window must be 32,000 tokens.** The model has to hold a whole world at once. This setting is often called context length, context window or `num_ctx`. Set it in your server. Many local programs start with a smaller window and drop the beginning of the game without a word. The program stops if the server reports it. If the server says nothing, the program cannot notice it.

**An API key** goes into the environment variable `NOTYET_API_KEY` before the run, in the same terminal. On a Mac or Linux: `export NOTYET_API_KEY="your key"`. In PowerShell: `$env:NOTYET_API_KEY = "your key"`. It is sent only to the address you type, and only over https (or to your own computer). It is never printed or stored, and never sent to us.

**What it costs.** A paid API costs you money. We give no price. One careful model wrote about 8,800 tokens for each world, thinking included. That is about 220,000 for a short run and 440,000 for a full run. Other models can write much more. Each reply is cut at 16,000 tokens, so a full run can use up to about 9.6 million reply tokens, and more if answers have to be asked again. The earlier turns are sent again with each question, and this is paid too. Do the practice first and look at the maker's cost page.

**How long.** At 30 tokens a second, 440,000 tokens take about 4 hours.

Good to know:

- After a stop, type the same line again. It goes on where it was.
- One run belongs to one model with one setting. For another one, make a new run.
- One world is played at a time. For more: `--parallel 4`. Many local programs then share the window between the worlds.
- Another reply limit: `--limit 32000`. No temperature is sent: the server's own setting decides.
- An effort setting, or any other field of the request, goes in as JSON: `--body '{"reasoning_effort": "medium"}'`. The maker's page says which fields work. In the PowerShell that comes with Windows, write `\"` for each `"` inside.
- Search, tools and memory must be off. Do not add tools with `--body`.
- Are you sure that the window is large enough, but the program stops? Add `--window-ok`.

What we tested: the program on Linux, with a pretend server. Not yet: this way with a real model, Windows, or a Mac.

## The score

`score` works it out on your computer. It sends nothing. It writes one small file, `send.json`, into the run folder. The file holds the run number, the version, the kind of run, the switches, the failed worlds, the way of playing, the reply limit and the number of runs made on this computer. It holds no replies, no model name, no address and no key. [The page of the test](https://nogap.now/not-in-yet) says if NoGap takes these files yet.

- Only worlds with late effects count. All eight switches right on day 40 = 100. Half right = 0, like guessing. A score can be below 0.
- The range (90%) is about luck with the worlds. It is never narrower than 5 points on either side, but it stops at 100.
- Two single runs of the same model can differ by chance: by up to about 16 points for two full runs, and about 23 for two short runs (90% limit, worked out from our own runs). It may be more for another model.
- The control is the score in worlds where effects show the next day. Under 80, the program says "also has trouble without delays".
- An answer that cannot be read is asked once more. The same if not every change was tried by day 5. If that fails too, the world has failed: its last valid switches count, or all off if there are none.

Players without a model, for comparison, on 2,000 worlds: the best simple rule we tried gets about 34, a fixed recipe about 86, a program that calculates about 98.

## Rules

- The model uses only the game. No search, no tools, no program of its own.
- Do not change the game, and do not help the model.
- No new run because of a bad score. Each run is counted in the file `.notyet-runs` in your home folder.
- Do not look into the run folder during a run and do not change it.

## What the score does not show

- A low score may come from the harder sums that delays bring, not only from judging too early.
- It is one made-up setting. It does not show how a model does in your work.
- Files are made at home. The program is open and the right answers can be worked out from the run number. So a file cannot prove which model played, or that it had no help.

Claude helped to build this test. The program has the MIT licence, this text CC BY-SA 4.0.
