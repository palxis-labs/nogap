"""NoGap: puts out the 96 questions, collects the answers, and gets the score. Python 3.8 or newer, nothing to install.

With an agent app, whose own helpers answer (steps: https://nogap.now/agents.txt):
    python nogap.py split                             one text file for each question, in questions/, and an empty folder answers/
    python nogap.py join                              puts answers/ together into answers.jsonl, and says what is missing

With a model on your computer, or an API key:
    python nogap.py run --url ADDRESS --model NAME    asks all 96 (add --first 2 for a trial)

Then, for both:
    python nogap.py check answers.jsonl               how many of the 1,600 chances can be read (sends nothing)
    python nogap.py score answers.jsonl               sends the numbers to nogap.now and prints the score

Stopped? Type the same line again: it goes on where it was.

What this program does on your computer, for a reader who checks it:
- It starts no other program.
- It writes in the folder you are in: questions/, answers/ (it only makes this folder), the answers file and its settings file.
- It goes on the internet in two places only: ask_url (to the address you type) and score (to nogap.now).
- It needs no API key. Only run can use one, from the variable NOGAP_API_KEY."""
import argparse
import http.client
import json
import os
import re
import signal
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
LEVEL, EDITION, QUESTIONS, CHANCES = 2, "1", 96, 1600
TRIES, WAIT, LONGEST_WAIT, MANY_WAITS = 3, 2.0, 60.0, 20  # for run


class Fault(Exception):
    """The set-up is wrong or a limit is reached, not one call: the run stops and can go on later."""


# ----- files -----

def load_questions():
    rows = read_lines(os.path.join(HERE, "questions.jsonl"))
    if [r["name"] for r in rows] != NAMES:
        sys.exit("The file questions.jsonl beside this program is missing or not whole.")
    return rows


def read_lines(path):
    """All lines. A last line of ours that a crash cut off is left out. Anything else that is no JSON is a ValueError."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        *lines, last = f.read().split("\n")
    rows = [json.loads(x) for x in lines if x.strip()]
    if last.strip():
        try:
            rows.append(json.loads(last))
        except ValueError:
            if not last.startswith('{"name": "p'):
                raise
    return rows


def write_lines(path, rows):
    new = path + ".nogap-tmp"
    with open(new, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    os.replace(new, path)


def load_answers(path):
    """The rows of an answers file, none if there is no such file. Any other file ends the program, so it is never overwritten."""
    try:
        rows = read_lines(path)
        if any(r["name"] not in NAMES or "reply" not in r for r in rows):
            raise KeyError
        return rows
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit(f"{path} is there already and is not an answers file. Use another name.")


# ----- split and join: for an agent app that asks with its own helpers -----

SYSTEM_FILES = {"thumbs.db", "desktop.ini"}  # Windows makes them by itself; on a Mac their names start with a dot


def files_in(folder):
    return sorted(f for f in os.listdir(folder) if not f.startswith(".") and f.lower() not in SYSTEM_FILES)


def strangers(folder):
    """Everything in the folder that is not the text file of one of the 96 questions."""
    return [f for f in files_in(folder) if f[:-4] not in NAMES or f[-4:] != ".txt" or not os.path.isfile(os.path.join(folder, f))]


def split(a):
    texts = {p["name"] + ".txt": p["prompt"].encode("utf-8") for p in load_questions()}
    for folder in ("questions", "answers"):  # look at everything first, then write
        if os.path.lexists(folder):
            if not os.path.isdir(folder):
                sys.exit(f"{folder} is there already and is not a folder. Use a new, empty folder. Nothing was written.")
            if strangers(folder):
                sys.exit(f"The folder {folder} holds other files, such as {strangers(folder)[0]}. Use a new, empty folder. Nothing was written.")
    there = files_in("questions") if os.path.isdir("questions") else []
    for f in there:
        with open(os.path.join("questions", f), "rb") as old:
            if old.read() != texts[f]:
                sys.exit(f"questions/{f} is not the text of this question. Use a new, empty folder. Nothing was written.")
    for folder in ("questions", "answers"):
        os.makedirs(folder, exist_ok=True)
    for f, text in texts.items():
        if f not in there:
            with open(os.path.join("questions", f), "xb") as new:  # x: never over a file that is there
                new.write(text)
    given, first = len(files_in("answers")), NAMES[0] + ".txt"
    question, answer = (os.path.join(os.getcwd(), folder, first) for folder in ("questions", "answers"))
    print(f"{QUESTIONS} questions are in {os.path.dirname(question)}\nThe answers go to {os.path.dirname(answer)}")
    if given:
        print(f"{given} answer files are there already and stay. Are they from another model? Then use a new, empty folder.")
    print("A new helper for each question, with exactly this message. Only the two file names change:\n\n"
          f"Read the file {question}. It holds one question. Answer it from memory: do not search, do not run programs, "
          f"do not open any other file. Write your answer, and nothing else, to {answer}. Then say only: done.\n\n"
          "To see what is there and what is missing, when no helper is working: python nogap.py join")


def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    utf16 = data[:2] in (b"\xff\xfe", b"\xfe\xff")  # some Windows tools write this
    return data.decode("utf-16" if utf16 else "utf-8-sig", "replace")


def join(a):
    if not os.path.isdir("answers"):
        sys.exit("There is no folder answers here. First: python nogap.py split")
    if strangers("answers"):
        sys.exit(f"The folder answers holds something that is not an answer to one of the {QUESTIONS} questions: {', '.join(strangers('answers')[:5])}.\n"
                 "An answer has the same name as its question, such as p01-d003.txt. Nothing was written.")
    replies = {f[:-4]: read_text(os.path.join("answers", f)) for f in files_in("answers")}
    replies = {n: r for n, r in replies.items() if r.strip()}  # an empty file is a missing answer
    if not replies:
        sys.exit("The folder answers has no answers yet. Nothing was written.")
    old = {r["name"]: r["reply"] for r in load_answers(a.answers) if r["reply"] is not None}
    changed = [n for n, r in old.items() if replies.get(n) != r]
    if changed or os.path.exists(a.answers + ".settings.json"):
        sys.exit(f"{a.answers} holds other answers than the folder answers. It was not changed. Different: {' '.join(changed) or 'none, but a run made this file'}\n"
                 "- Was a helper still writing when you last typed join? Then delete this file and type join again.\n"
                 "- Was a question answered twice? The first answer counts. It is still in this file.\n"
                 "- Is the file from another run? Use a new file: --answers NAME.jsonl. Then give this name to check and score too.")
    write_lines(a.answers, [{"name": n, "reply": replies.get(n)} for n in NAMES])
    missing = [n for n in NAMES if n not in replies]
    given = [x for n, r in replies.items() for x in read_reply(r, notes_of(n))]
    print(f"{len(replies)} of {QUESTIONS} answers are in {a.answers}. In them, {sum(x is not None for x in given):,} of {len(given):,} chances can be read.")
    if missing:
        print(f"Missing or empty: {len(missing)}\n{' '.join(missing)}\nWhen more answers are there, type the same line again.")
    else:
        print(f"Next: python nogap.py check {a.answers}")


# ----- run: a server on this computer, or an API -----

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # a redirect could carry the API key or the numbers to another place
        return None


def server_text(error, key):
    """What the server says about a refused call: one line, never the API key."""
    try:
        said = " ".join(error.read().decode("utf-8", "replace").split())
    except (OSError, http.client.HTTPException):
        return ""
    return said.replace(key, "[key]") if key else said


def checked(url, option):
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or "@" in u.netloc or u.query:
        sys.exit(f"{option} must look like https://host, without a password or a '?'")
    return u.scheme == "https" or u.hostname in ("127.0.0.1", "localhost", "::1")


def ask_url(a):
    key = os.environ.get("NOGAP_API_KEY", "").strip()  # optional; never printed or stored
    url = a.url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    if not checked(url, "--url") and key:
        sys.exit("An API key is sent only to an https address.")
    head = {"Content-Type": "application/json", "User-Agent": "nogap-entry/1"}
    if key:
        head["Authorization"] = "Bearer " + key
    send = urllib.request.build_opener(NoRedirect).open
    field = ["max_tokens"]  # some servers want max_completion_tokens; changed once, for all calls

    def ask(prompt):
        tries = waits = 0
        while True:
            used = field[0]
            body = {"model": a.model, "messages": [{"role": "user", "content": prompt}], used: a.limit, **a.body}
            said = "no readable answer"
            try:
                with send(urllib.request.Request(url, json.dumps(body).encode(), head), timeout=a.timeout) as r:
                    c = json.loads(r.read())["choices"][0]
                return {"reply": c["message"].get("content") or "", "cut": c.get("finish_reason") == "length"}
            except urllib.error.HTTPError as e:
                if e.code in (429, 503) and waits < MANY_WAITS:  # busy: wait, this is not a failed call
                    waits += 1
                    asked = e.headers.get("Retry-After", "")
                    time.sleep(min(float(asked) if asked.isdigit() else WAIT * 2 ** waits, LONGEST_WAIT))
                    continue
                said = server_text(e, key)
                if e.code in (400, 422) and used == "max_tokens" and "max_completion_tokens" in said:
                    field[0] = "max_completion_tokens"
                    continue
                if e.code < 500 and e.code not in (408, 409, 429):
                    raise Fault(f"The server answers {e.code}: {said[:300] or 'no text'}\nCheck the address, the model name and the API key"
                                + (", or try --limit 4000." if e.code in (400, 422) else ".")) from None
                said = f"The server answers {e.code}: {said[:300]}"
            except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
                said = f"no readable answer ({type(e).__name__})"  # try again
            tries += 1
            if tries == TRIES:
                return {"reply": None, "said": said}
            time.sleep(WAIT * 4 ** (tries - 1))
    return ask


def run(a):
    if a.first is not None and a.first < 1 or a.parallel < 1:
        sys.exit("--first and --parallel must be 1 or more.")
    prompts = load_questions()

    # An answers file belongs to one model with one setting.
    settings = {"url": a.url, "model": a.model, "limit": a.limit, "body": a.body}
    note = a.answers + ".settings.json"
    kept = load_answers(a.answers)
    old = None
    if os.path.exists(note):
        try:
            with open(note, encoding="utf-8") as f:
                old = json.load(f)
            old["url"]  # every settings file of this program has it
        except (ValueError, KeyError, TypeError):
            sys.exit(f"{note} is there already and is not a whole settings file of this program. Use a new file: --answers NAME.jsonl")
    done = {r["name"]: r for r in kept if r["reply"] is not None}  # failed calls are asked again
    if done and old != settings:
        sys.exit(f"{a.answers} was made with other settings. Type the same line as before, or use a new file: --answers NAME.jsonl")

    try:
        ask = ask_url(a)
        with open(note, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=1)
        write_lines(a.answers, done.values())
        todo = [p for p in prompts[:a.first] if p["name"] not in done]
        print(f"{QUESTIONS} questions, {len(todo)} to ask now.")
        if todo:
            print(f"This asks {len(todo)} questions at {a.url}, each as a new chat. A paid API costs money.")
        if todo and not done and not a.first:
            print("Tip: add --first 2 for a trial with 2 questions. Later the same line without it asks the rest.")
            if sys.stdin and sys.stdin.isatty():
                print("The run starts in 8 seconds. Ctrl+C stops it.", flush=True)
                time.sleep(8)
        begun = time.time()
        ask_all(a, ask, todo, bool(done))
        finish(a, len(todo), time.time() - begun)
    except (Fault, KeyboardInterrupt) as e:
        print(f"Stopped. {e}\nThe replies so far are kept. Type the same line again to go on.", file=sys.stderr, flush=True)
        os._exit(1)  # not sys.exit: that would wait for the calls that are still running


def ask_all(a, ask, todo, some):
    """Asks and writes down each reply as it comes. "some": there is at least one reply already."""
    pool = ThreadPoolExecutor(a.parallel)
    calls = {pool.submit(ask, p["prompt"]): p["name"] for p in todo}
    left, count, fault = set(calls), 0, None
    try:
        with open(a.answers, "a", encoding="utf-8", newline="\n") as f:
            while left:
                ready, left = wait(left, timeout=1, return_when=FIRST_COMPLETED)  # in short steps, so that Ctrl+C is noticed at once
                for call in ready:
                    try:
                        row = call.result()
                    except Fault as e:
                        fault = fault or e
                        continue
                    count += 1
                    some = some or row["reply"] is not None
                    f.write(json.dumps({"name": calls[call], **{k: v for k, v in row.items() if k == "reply" or v}}, ensure_ascii=False) + "\n")
                    f.flush()
                    if count % 10 == 0 or count == len(calls):
                        print(f"{count} of {len(calls)}", flush=True)
                    if not some and count == 3:
                        fault = fault or Fault(f"The first 3 calls failed. The last one: {row.get('said')}")
                if fault:
                    raise fault
    finally:
        for call in left:
            call.cancel()


def finish(a, asked, seconds):
    by_name = {}
    for r in read_lines(a.answers):
        if by_name.get(r["name"], {}).get("reply") is None:
            by_name[r["name"]] = r
    rows = [by_name[n] for n in NAMES if n in by_name]
    write_lines(a.answers, rows)
    failed = [r for r in rows if r["reply"] is None]
    cut, left = sum(bool(r.get("cut")) for r in rows), QUESTIONS - len(rows)
    print(f"{'Trial finished' if left else 'Finished'}: {a.answers}. Failed calls: {len(failed)}. Replies cut off by a length limit: {cut}.")
    if failed:
        print(f"The last failed call: {failed[-1].get('said')}\nType the same line again to ask the failed ones once more.")
    if cut:
        print("Cut replies often miss numbers. With a higher --limit, start again with a new file name.")
    if left:
        if asked:
            print(f"{asked} questions took {seconds:.0f} seconds. The other {left} may take about "
                  f"{max(1, round(seconds / asked * left / 60))} min, if they go alike.")
        print("An incomplete file gets no score. Type the same line without --first to ask the rest.")
    elif not failed:
        print(f"Next: python nogap.py check {a.answers}")


# ----- reading a reply: the same rule as in the browser on nogap.now/score (read-answers.js) -----
# One line per note: its number, a colon, the chance. The name of the note may stand between.

LINE = re.compile(r"^[ \t*_`>#•|(\[-]*([0-9]{1,3})[*_`]*(?:[ \t]*[:)\]|=][ \t]*|\.(?![0-9])[ \t]*|[ \t]+[-–—][ \t]+|[ \t]+)[ \t*_`|]*(.*)$")
VALUE = re.compile(r"^[~≈]?[ \t]*([+-]?)([0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)(.*)$")
BADTAIL = re.compile(r"^(?:[.,]?[0-9]|[eE][+-]?[0-9]|[ \t]*%?[ \t]*(?:-|–|—|/|\.\.|to\b|or\b)[ \t]*[0-9])", re.A)
# After the chance: nothing, %, or a remark that starts with a bracket, a comma, a spaced dash or a word such as "percent".
# Anything else ("5 years", "1 in 20", "2: 3") is no answer line: it is passed over.
CLEAN = re.compile(r"""^[ \t*_`]*%?[ \t*_`]*(?:$|[(\[]|[.,;|?!](?![ \t*_`|]*[~≈<>+-]?[.,]?[0-9](?![0-9]{0,2}[ \t*_`]*[:=)]))|[-–—]{1,2}[ \t]+(?![~≈<>]?[ \t]*[.,]?[0-9])|(?:percent|per[ \t]?cent|pct|prozent|procent|pour[ \t]?cent|por[ \t]?ciento|por[ \t]?cento|per[ \t]?cento|chance|likely|likelihood|probability|because|but|though|although|given)(?![A-Za-z]))""", re.I | re.A)
PERCENTS = re.compile(r"([0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)[ \t*`]*%")
# The chat form: the note's number, its name, a colon (or a dash with spaces round it), one number and nothing else.
PURE = re.compile(r"^[ \t*`]*([0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)[ \t*`]*%?[ \t*`]*\.?[ \t*`]*$")
THOUSANDS = re.compile(r"^[1-9][0-9]*,[0-9]{3}$")
LETTER = re.compile(r"[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0370-\u1fff\u3040-\ud7ff]")
DASH = re.compile(r"^(.*[ \t])[-–—]([ \t].*)$", re.S)
# A number in the name that could be a chance as well: "5% now", "last week: 5", "about 5 ...", "... less than".
UNSURE = re.compile(r"[0-9][ \t*`]*%|(?:[^0-9][:=][ \t*_`]*|[0-9][:=][ \t*_`]+|[ \t][-–—][ \t]+[*_`]*)[~≈<>≤≥]?[ \t]*[.,]?[0-9]"
                    r"|^[ \t*_`]*(?:[~≈<>≤≥+-]|(?:about|around|roughly|approximately|maybe|perhaps|probably|between|from|up to|under|over|below|above|less than|more than|at most|at least|say)[ \t])[ \t]*[~≈]?[.,]?[0-9]"
                    r"|(?:[<>≤≥~≈]|(?:^|[^A-Za-z])(?:to|or|and|than|under|over|below|above|between|most|least|about))[ \t*_`]*$", re.I | re.A)
ENDS_IN_NUMBER = re.compile(r"[0-9%:=][ \t*_`]*$")
# "3 days later: 5" and "15 January: 5" are no note numbers.
COUNTED = re.compile(r"^[ \t*_`>#•|(\[-]*[0-9]{1,3}[*_`]*[ \t]+[*_`]*(?:of|out|in|and|or|to|days?|weeks?|months?|years?|hours?|notes?|pages?|questions?|items?|lines?|chances?|percent|per|points?|kinds?|times?|more|others?|is|are|was|were|have|has|had|will|would|stand|stands|seem|seems|look|looks|changed|remain|remains"
                     r"|january|february|march|april|may|june|july|august|september|october|november|december)(?![A-Za-z])", re.I | re.A)
ROW = re.compile(r"^[ \t]*\|[ \t*`]*[0-9]{1,3}[ \t*`]*[.:)]?[ \t*`]*\|([^|]*)\|([^|]*)\|[ \t]*$")


def read_chat(line, rest):
    """The number of a line in the chat form; None if the line does not have this form, "unclear" if it could mean two things."""
    if line.lstrip(" \t")[:1] == "|":
        m = ROW.match(line)
        name, tail = (m[1], m[2]) if m else ("", "")
    else:
        if COUNTED.match(line):
            return None
        name, colon, tail = rest.rpartition(":")
        if colon and re.search(r"[0-9][ \t]*$", name) and (re.match(r"[0-9]", tail) or name[-1] in " \t"):
            return None  # a time or a ratio
        if not PURE.match(tail[:40]) or len(tail) > 40:
            m = DASH.match(rest)
            if not m or ENDS_IN_NUMBER.search(m[1]):
                return None
            name, tail = m[1], m[2]
    v = PURE.match(tail) if len(tail) <= 40 else None
    if not v or not LETTER.search(name):
        return None
    x = float(v[1].replace(",", "."))
    return "unclear" if UNSURE.search(name) or THOUSANDS.match(v[1]) or x > 100 else x


def read_reply(text, notes):
    """The numbers of one reply, null where none can be used."""
    out = [None] * notes
    seen, chat, clash = set(), set(), set()

    def give(note, x, from_chat):
        if note in clash:
            return
        if note in seen and out[note] != x and (from_chat or note in chat):
            clash.add(note)  # given twice, not the same
            x = None
        out[note] = x
        seen.add(note)
        if from_chat:
            chat.add(note)

    if not isinstance(text, str):
        return out
    text = text.rsplit("</think>", 1)[-1]
    for space in "\u00a0\u2009\u202f":
        text = text.replace(space, " ")
    for line in re.split(r"\r\n|\n|\r", text.replace("\ufeff", "")):
        m = LINE.match(line)
        if not m or not 1 <= int(m[1]) <= notes:
            continue
        note, v, y = int(m[1]) - 1, VALUE.match(m[2]), read_chat(line, m[2])
        if v:
            first = float(v[2].replace(",", "."))
            x = None if v[1] == "-" or first > 100 or BADTAIL.match(v[3]) or (y is None and THOUSANDS.match(v[2])) else first
            if y is None:
                other = any(float(p.replace(",", ".")) != first for p in PERCENTS.findall(v[3]))
                if x is not None and (other or not CLEAN.match(v[3])):
                    continue  # a number, but not a chance: "3 years", "0.05 (5%)"
                give(note, x, False)
            elif y != "unclear" and v[1] != "-" and first > 100:
                give(note, y, True)  # the first number is part of the name, such as a year
            else:
                give(note, y if x == y else None, True)  # two numbers: not clear which one is the chance
        elif y not in (None, "unclear"):
            give(note, y, True)
        elif m[2][:1] in ("<", ">", "≤", "≥"):
            give(note, None, False)
    return out


NAMES = [f"p{page:02d}-d{gap:03d}" for page in range(1, 25) for gap in (3, 30, 90, 450)]


def notes_of(name):
    return 17 if int(name[1:3]) % 3 else 16  # every third page has 16 notes


def read_answers(path):
    """{name: numbers} of an answers file, with the same checks as the website."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            lines = re.split(r"\r\n|\n|\r", f.read())
    except OSError as e:
        sys.exit(f"{path} cannot be opened: {e.strerror}")
    replies = {}
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            name, reply = row["name"], row["reply"]
        except (ValueError, KeyError, TypeError):
            sys.exit(f"Line {i} has no name and reply. Is this the answers file?")
        if name not in NAMES:
            sys.exit(f"Line {i} has a question name that is not in this test.")
        reply = reply if isinstance(reply, str) else None
        before = replies.get(name)
        if before is not None and reply is not None and before != reply:
            sys.exit(f"The question {name} has two different answers. Please keep the first one only.")
        if before is None:
            replies[name] = reply  # a real reply takes the place of a failed call
    return {n: read_reply(replies[n], notes_of(n)) for n in NAMES if n in replies}


def check(a):
    """Says how much can be read. True if the file can get a score."""
    answers = read_answers(a.answers)
    given = [x for v in answers.values() for x in v if x is not None]
    total = sum(map(len, answers.values()))
    if len(answers) < QUESTIONS:
        print(f"This file has {len(answers)} of {QUESTIONS} questions. In them, {len(given)} of {total} chances can be read.\nOnly a whole file can get a score.")
        return None
    print(f"{len(given):,} of {total:,} chances can be read.")
    if given and max(given) <= 1:
        print("Every number is 1 or less. Did your model write 0.3 for 30%? We read 0.3 as 0.3 in 100. "
              "If the model did this, that is its answer: please do not change it.")
    if total - len(given) > .05 * total:
        print("More than 5% are missing, so there is no score.")
        return None
    return answers


def score(a):
    site = a.site.rstrip("/")
    if not checked(site, "--site"):
        sys.exit("--site must be an https address.")
    answers = check(a)
    if not answers:
        sys.exit("Nothing was sent.")
    print(f"Now sending the {CHANCES:,} numbers to {site}/api/score. Only the numbers: the model's replies and its name stay here.\n"
          "The website keeps the numbers for about 7 days.", flush=True)
    body = json.dumps({"level": LEVEL, "edition": EDITION, "answers": answers, "card": None}).encode()
    call = urllib.request.Request(site + "/api/score", body, {"Content-Type": "application/json", "User-Agent": "nogap-entry/1"})
    by_hand = f"You can also drop {os.path.basename(a.answers)} on nogap.now/score."
    try:
        with urllib.request.build_opener(NoRedirect).open(call, timeout=60) as r:
            got = json.loads(r.read())
        text = (f"Score: {got['score']}\nRange (90%): {got['low']} to {got['high']}\nWord: {got['word']}\n"
                f"Missing: {got['missing']} of {CHANCES:,} chances")
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read())["error"]
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            said = f"The website answers {e.code}. {by_hand}"
        sys.exit(f"No score. {said}")
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
        sys.exit(f"No score. The website cannot be reached ({getattr(e, 'reason', None) or type(e).__name__}). {by_hand}")
    print(text + "\nAll numbers are shown to the nearest 5. What they mean: README.md\n"
          f"To go on the board, the person drops {os.path.basename(a.answers)} on nogap.now/score and fills in the card.")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace", line_buffering=True)  # some Windows terminals cannot show every letter; an agent sees each line at once
    ap = argparse.ArgumentParser(description="NoGap: 96 questions for a language model, and the score.")
    parts = ap.add_subparsers(dest="part", required=True, metavar="split | join | run | check | score")
    parts.add_parser("split", help="for an agent app: write the questions as single files")
    j = parts.add_parser("join", help="for an agent app: put the single answers together; says what is missing")
    r = parts.add_parser("run", help="ask a model at an address: on your computer, or an API")
    r.add_argument("--url", required=True, help="the \"chat completions\" address, for example http://localhost:11434/v1")
    r.add_argument("--model", required=True, help="the name of the model, as the server knows it")
    for p in (j, r):
        p.add_argument("--answers", default="answers.jsonl", help="the file for the answers (answers.jsonl)")
    r.add_argument("--first", type=int, metavar="N", help="a trial with the first N questions")
    r.add_argument("--parallel", type=int, default=4, help="calls at the same time (4)")
    r.add_argument("--timeout", type=float, default=900, help="seconds to wait for one reply (900)")
    r.add_argument("--limit", type=int, default=16000, help="longest reply in tokens (16000)")
    r.add_argument("--body", type=json.loads, default={}, help="more fields of the request, as JSON")
    for name, text in (("check", "how many chances can be read; sends nothing"), ("score", "send the numbers and print the score")):
        p = parts.add_parser(name, help=text)
        p.add_argument("answers", nargs="?", default="answers.jsonl")
        if name == "score":
            p.add_argument("--site", default="https://nogap.now", help=argparse.SUPPRESS)  # for tests
    a = ap.parse_args()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    {"split": split, "join": join, "run": run, "check": check, "score": score}[a.part](a)


if __name__ == "__main__":
    main()
