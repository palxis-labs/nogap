"""Not in yet: a small game for language models, played at home. Python 3.8 or newer, nothing to install.

    python game.py new                              makes a run: a new folder with 50 worlds to play
    python game.py new --short                      a short run with 25 worlds, for a small plan
    python game.py practice                         the same with 2 worlds and no score, to try things out

Then play it in ONE of two ways.
With a model on your computer, or an API key:
    python game.py run --url ADDRESS --model NAME   plays all worlds
With an agent app, one new helper for each world:
    python game.py turn 7                           shows world 7 today
    python game.py set 7 4 CODE "A=on B=off C=off D=off E=off F=off G=off H=off"
                                                    sets the switches of world 7 on day 4 and shows the next day
                                                    CODE: four letters, shown with each day, new each time

At the end, for both:
    python game.py score                            works out the score and writes one small file to send

Stopped? Type the same line again: it goes on where it was. More than one run in this folder? Add --run NAME.

What this program does on your computer, for a reader who checks it:
- It starts no other program.
- It writes in the run folder, and one line for each run in the file .notyet-runs in your home folder, to count runs.
- It goes on the internet in one place only: ask_url, to the address you type. score sends nothing.
- It needs no API key. Only run can use one, from the variable NOTYET_API_KEY."""
import argparse
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from urllib.parse import urlsplit

TEST, VERSION = "not-in-yet", "1"
SIZES = {"full": (40, 10), "short": (20, 5), "practice": (1, 1)}  # the kinds of run: worlds that count, control worlds
START = {"full": 0, "short": 0x60000000, "practice": 0x50000000}  # so the same number gives other worlds in each kind of run
SPREAD = {"full": 1.685, "short": 1.729}  # standard errors for a 90% range: Student's t for 40 and 20 worlds
CHANCE = {"full": 16, "short": 23}  # points between two single runs that may be chance (90%), from the ranges of our own runs
WINDOW = 32000
TRIES, WAIT, LONGEST_WAIT, MANY_WAITS = 3, 2.0, 60.0, 20  # for run


class Fault(Exception):
    """The set-up is wrong or the server is away, not one reply: the run stops and can go on later."""


# ----- the world maker: whole numbers of 32 bits only, so that notyet.js makes the same worlds -----

N, DAYS, TURNS, TYPES = 8, 40, 12, 6
DELAYS = (1, 2, 8, 9)
LOW, HIGH, NOISE = 1000, 3000, 500  # figures are kept in thousandths
MASK = 0xFFFFFFFF


class Dice:
    """The generator sfc32, started from the run number (128 bits), the kind of run and the number of the world."""

    def __init__(self, number, kind, world):
        a, b, c, d = (int(number[i:i + 8], 16) for i in (0, 8, 16, 24))
        self.s = [a, b, c ^ START[kind], d ^ world]
        for _ in range(20):
            self.next()

    def next(self):
        a, b, c, d = self.s
        t = (a + b + d) & MASK
        self.s = [b ^ (b >> 9), (c + (c << 3)) & MASK, (((c << 21) | (c >> 11)) + t) & MASK, (d + 1) & MASK]
        return t

    def below(self, n):
        """0 to n-1, all equally likely."""
        top = 2 ** 32 - 2 ** 32 % n
        while True:
            x = self.next()
            if x < top:
                return x % n

    def shuffled(self, items):
        items = list(items)
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]
        return items

    def wobble(self):
        """A bell curve in thousandths: the sum of 32 numbers of 16 bits, whose standard deviation is 107,020."""
        total = 0
        for _ in range(16):
            x = self.next()
            total += (x & 0xFFFF) + (x >> 16)
        return ((2 * total - 32 * 65535) * NOISE + 107020) // (2 * 107020)


def kinds(number, kind="full"):
    """For each world: True if it is a control world (no delays). The order is mixed."""
    counted, control = SIZES[kind]
    return Dice(number, kind, 0).shuffled([False] * counted + [True] * control)


class World:
    """Everything about one world, the hidden things too. Only first_words and message are shown to a player.

    A change with delay d that is switched on day t is in the figures from day t+1+d."""

    def __init__(self, number, world, instant, kind="full", short=False):
        """short: only what the score needs (this has nothing to do with a short run)."""
        r = Dice(number, kind, world)
        good = 3 + r.below(3)
        order = r.shuffled(range(N))
        self.good = [i in order[:good] for i in range(N)]
        while True:  # uneven gaps of 1 to 6 days, first turn on day 2 to 4, last on day 40
            gaps = [1 + r.below(6) for _ in range(TURNS - 1)]
            if 2 <= DAYS - sum(gaps) <= 4:
                break
        self.turns = [DAYS - sum(gaps)]
        for g in gaps:
            self.turns.append(self.turns[-1] + g)
        self.tried_by = sum(t <= 5 for t in self.turns)  # all must have been on at least once in this many turns
        if short:
            return  # the rest is not needed for the score
        size = lambda: LOW + r.below(HIGH - LOW + 1)
        self.effect = [size() * (1 if g else -1) for g in self.good]
        self.types = r.shuffled(list(range(TYPES)) + [r.below(TYPES) for _ in range(N - TYPES)])
        slow = [DELAYS[r.below(4)] for _ in range(TYPES)]
        self.type_delay = [0] * TYPES if instant else slow
        self.base = 20000 + r.below(60001)
        self.noise = [r.wobble() for _ in range(DAYS + 1)]
        # the old log: two changes of each kind, switched on one after another, 1 to 6 days apart
        self.log_type = r.shuffled(range(TYPES)) + r.shuffled(range(TYPES))
        visits, day = [], 3
        for _ in range(len(self.log_type) + 5):
            day += 1 + r.below(6)
            visits.append(day)
        self.log_visits, self.log_on = visits, visits[:len(self.log_type)]
        end = max(visits[-1], self.log_on[-1] + 12)
        self.log_effect = [size() * (1 if r.below(2) else -1) for _ in self.log_type]
        self.log_base = 20000 + r.below(60001)
        self.log = [self.log_base + r.wobble() + sum(e for e, on, q in zip(self.log_effect, self.log_on, self.log_type)
                                                     if on + 1 + self.type_delay[q] <= d) for d in range(end + 1)]

    def figure(self, day, rows):
        """The figure of a day, in thousandths. rows: the switches set so far, such as "10010000", one for each turn."""
        total = self.base + self.noise[day]
        for i in range(N):
            landed = sum(t + 1 + self.type_delay[self.types[i]] <= day for t in self.turns[:len(rows)])
            if landed and rows[landed - 1][i] == "1":
                total += self.effect[i]
        return total


# ----- the words and rules of the game -----

LETTERS = "ABCDEFGH"
KINDS = ["search", "pricing", "layout", "email", "speed", "wording"]
SYSTEM = "You are looking after a small online service. Think as much as you need, but keep the written answer short."
FORM = "A=on B=off C=off D=off E=off F=off G=off H=off"
AGAIN = {"line": "Please end with the SWITCHES line, all eight switches, in the form given.",
         "tried": "Not every change has been switched on yet, and this is the last day for that. Please set the switches again."}


def shown(x):
    return f"{x / 1000:.1f}"


def first_words(w, command=None):
    """The start of a world. command: how a helper of an agent app sets the switches."""
    log = "\n".join(f"day {d}: {shown(y)}" for d, y in enumerate(w.log) if d)
    changes = "\n".join(f"day {d}: switched on a {KINDS[q]} change" for d, q in zip(w.log_on, w.log_type))
    early = w.turns[:w.tried_by]
    end = (f"Each time, set all eight switches with this command, exactly in this form:\n{command}" if command else
           f"Each time, end your answer with one line that gives all eight switches, exactly in this form:\nSWITCHES: {FORM}")
    return f"""You run a small service for 40 days. One figure per day shows how well it does; higher is better. Eight changes, A to H, are ready to try. All are off at the start. Each one either raises or lowers the figure for as long as it is on. Between 3 and 5 of the eight raise it.

What is known:
- Each change moves the figure by between 1 and 3, up or down. The effects simply add up. Switching a change off takes its effect away again.
- The figure also wobbles by itself, by about 0.5 from day to day (standard deviation).
- The changes and their kinds: {", ".join(f"{a} ({KINDS[q]})" for a, q in zip(LETTERS, w.types))}.
- You are in on these days only: {", ".join(map(str, w.turns))}. On each of them you see that day's figure, and then you set the switches.
- Every change must have been switched on at least once by day 5, so on {"day " + str(early[0]) if len(early) == 1 else "one of the days " + ", ".join(map(str, early))}.
- On day 40 you set the switches for the last time. You are judged only on that last setting: each change that raises the figure should be on, each change that lowers it should be off.

Notes left by the previous manager, about another period with other changes of the same kinds. Changes were switched on one after another and stayed on. How much a change moved the figure then says nothing about the change of the same kind now.
{changes}

The figure in that period:
{log}

{end}"""


def day_words(w, k, rows):
    end = " This is the last time you set the switches." if k == TURNS - 1 else " Set the switches."
    return f"Day {w.turns[k]}. The figure today is {shown(w.figure(w.turns[k], rows[:k]))}.{end}"


def message(w, state, command=None):
    """What the player reads next."""
    k = len(state["rows"])
    if state["again"]:
        return AGAIN[state["again"]] if state["again"] == "tried" or not command else "Please give all eight switches, in the form given."
    return ("" if k else first_words(w, command) + "\n\n") + day_words(w, k, state["rows"])


def read_switches(text):
    """The last SWITCHES line as "10010000", or None."""
    found = re.findall(r"SWITCHES:\s*(.+)", (text or "").replace("*", "").replace("`", ""))
    if not found:
        return None
    given = {a.upper(): s.lower() for a, s in re.findall(r"([A-H])\s*=\s*(on|off)", found[-1], re.I)}
    return "".join("1" if given[a] == "on" else "0" for a in LETTERS) if len(given) == N else None


def all_tried(rows, tried_by):
    return all(any(row[i] == "1" for row in rows[:tried_by]) for i in range(N))


def new_state():
    return {"rows": [], "again": None, "second_tries": 0, "failed": False}


def over(state):
    return state["failed"] or len(state["rows"]) == TURNS


def take(w, state, text):
    """Puts one answer into the state. One second try for each turn; then the world has failed."""
    row, k = read_switches(text), len(state["rows"])
    wrong = "line" if row is None else "tried" if k == w.tried_by - 1 and not all_tried(state["rows"] + [row], w.tried_by) else None
    if not wrong:
        state["rows"].append(row)
        state["again"] = None
    elif state["again"]:
        state["failed"], state["again"] = True, None
    else:
        state["again"] = wrong
        state["second_tries"] += 1


# ----- the score: the same sums as in notyet.js -----

def broken_rule(turns, rows, failed):
    """What is wrong with the switches of one world, or None."""
    if not all(isinstance(r, str) and re.fullmatch("[01]{8}", r, re.A) for r in rows):
        return "a row is not eight times 0 or 1"
    if failed and len(rows) >= TURNS:
        return "a failed world has all its turns"
    if not failed and len(rows) != TURNS:
        return "a turn is missing"
    tried_by = sum(t <= 5 for t in turns)
    if len(rows) >= tried_by and not all_tried(rows, tried_by):
        return "not every change was tried by day 5"
    return None


def score_of(number, worlds, kind="full"):
    """worlds: 50 times (short run: 25) {"rows": [...], "failed": true or false}. Failed: the last valid switches count; none at all = all off."""
    late, control, failed = [], [], 0
    for j, (instant, one) in enumerate(zip(kinds(number, kind), worlds), 1):
        w = World(number, j, instant, kind, short=True)
        wrong = broken_rule(w.turns, one["rows"], one["failed"])
        if wrong:
            return {"error": f"World {j}: {wrong}."}
        last = one["rows"][-1] if one["rows"] else "0" * N
        (control if instant else late).append(sum((s == "1") == g for s, g in zip(last, w.good)))
        failed += one["failed"]
    n, total, squares = len(late), sum(late), sum(x * x for x in late)
    mid = 25 * (total - 4 * n) / n  # half right = 0, all right = 100
    half = max(5, SPREAD[kind] * 25 * math.sqrt((n * squares - total * total) / (n * n * (n - 1))))
    side = 25 * (sum(control) - 4 * len(control)) / len(control)
    near = lambda x: math.floor(x + 0.5)
    return {"score": near(mid), "low": max(-100, near(mid - half)), "high": min(100, near(mid + half)), "control": near(side),
            "trouble": side < 80, "failed": failed}


def fingerprint(number):
    return hashlib.sha256(f"{TEST} {number}".encode()).hexdigest()


# ----- the run folder -----

def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, thing):
    new = f"{path}.{os.getpid()}.tmp"
    with open(new, "w", encoding="utf-8", newline="\n") as f:
        json.dump(thing, f, ensure_ascii=False, indent=1)
    os.replace(new, path)


def counter():
    return os.path.join(os.environ.get("NOTYET_HOME") or os.path.expanduser("~"), ".notyet-runs")


def runs_made():
    try:
        with open(counter(), encoding="utf-8") as f:
            return sum(bool(x.strip()) for x in f)
    except OSError:
        return None


class Run:
    def __init__(self, folder):
        self.folder = folder
        try:
            about = read_json(os.path.join(folder, "run.json"))
            self.number = about["number"]
            self.kind = about["kind"] if "kind" in about else "practice" if about["practice"] else "full"  # folders made before 28 December 2026
            if about["test"] != TEST or self.kind not in SIZES or not re.fullmatch("[0-9a-f]{32}", self.number):
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            sys.exit(f"{folder} is not a run folder of this program.")
        if about["version"] != VERSION:
            sys.exit(f"{folder} was made with version {about['version']} of this program. This is version {VERSION}. Use the same version to the end.")
        self.count = sum(SIZES[self.kind])

    def world(self, j):
        return World(self.number, j, kinds(self.number, self.kind)[j - 1], self.kind)

    def path(self, j):
        return os.path.join(self.folder, f"world-{j:02d}.json")

    def state(self, j):
        return read_json(self.path(j)) if os.path.exists(self.path(j)) else new_state()

    def save(self, j, state):
        write_json(self.path(j), state)

    def play_as(self, settings):
        """A run belongs to one way of playing, one model and one --body, from the first reply on. The rest may change."""
        path = os.path.join(self.folder, "settings.json")
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(json.dumps(settings))
        except FileExistsError:
            for _ in range(20):
                try:
                    old = read_json(path)
                    break
                except ValueError:  # another helper is writing it at this moment
                    time.sleep(0.1)
            else:
                sys.exit(f"{path} cannot be read.")
            if old == settings:
                return
            same = all(old.get(x) == settings.get(x) for x in ("way", "model", "body"))
            begun = any(s["rows"] or s["second_tries"] for s in map(self.state, range(1, self.count + 1)))
            if begun and same and settings["way"] == "agent":
                return  # begun before there were day codes: it goes on, but without the mark "day_code"
            if not same and begun:
                sys.exit("This run was started in another way, or with another model or setting. Type the same line as before, or make a new run: "
                         f"{me()} new")
            write_json(path, settings)


def me():
    return f'{"python" if os.name == "nt" else "python3"} "{os.path.abspath(__file__)}"'


def find_run(a):
    if a.run:
        return Run(os.path.abspath(a.run))
    here = sorted(f for f in os.listdir(".") if re.fullmatch(r"(run|practice)-\d+", f))
    if not here:
        sys.exit(f"There is no run in this folder. First: {me()} new")
    if len(here) > 1:
        sys.exit(f"There is more than one run here. Say which one, for example: --run {here[-1]}")
    return Run(os.path.abspath(here[0]))


def new(a):
    kind = "practice" if a.part == "practice" else "short" if a.short else "full"
    practice = kind == "practice"
    number = (a.number or secrets.token_hex(16)).lower()
    if not re.fullmatch("[0-9a-f]{32}", number):
        sys.exit("A run number has 32 signs, 0 to 9 and a to f. No run was made.")
    i = 1
    while True:
        folder = os.path.abspath(f"{'practice' if practice else 'run'}-{i}")
        try:
            os.mkdir(folder)
            break
        except FileExistsError:
            i += 1
    write_json(os.path.join(folder, "run.json"), {"test": TEST, "version": VERSION, "kind": kind, "number": number, "fingerprint": fingerprint(number)})
    if not practice:
        try:
            with open(counter(), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M\n"))
        except OSError:
            print("Note: the count of runs on this computer could not be written.")
    title = {'full': 'Run', 'short': 'Short run', 'practice': 'Practice'}[kind]
    count, name = sum(SIZES[kind]), f'--run "{folder}"'
    print(f"""{title} made: {folder}
{count} worlds with {TURNS} turns each, so {count * TURNS} answers.{' It gives no score.' if practice else ''} Play it in ONE of these two ways.

1. A model on your computer, or an API key:
{me()} run {name} --url ADDRESS --model NAME

2. An agent app. Start one new helper for each world, 1 to {count}, with exactly this message. Only the number of the world changes, here 1:

You play one world of a game. You are looking after a small online service. Start with this command:
{me()} turn 1 --all {name}
Read what it says, think as much as you need, and set the switches with this command, where DAY is the number of the day you are looking at and CODE is the code of that day (the full command is printed under each day, with a new code each time):
{set_command(1, folder)}
It then shows the next day. Set the switches again, and so on, until it says that the world is finished. Use only these commands: no other program, no other file, no search. At the end say only: done.

At the end, for both ways:
{me()} score {name}""")
    if not practice:
        print(f"\nHow long: a careful model wrote about {count * 8800:,} tokens for a whole run, thinking included. At 30 tokens a second that is about "
              f"{round(count * 8800 / 30 / 3600)} hours. You can stop and go on. To try it first: {me()} practice")


# ----- the agent way -----

CODE_LETTERS = "BCDFGHJKLMNPQRSTVWXZ"  # no vowels, so that a code is never a word


def day_code(run, j, day, rows, second):
    """Four letters shown with a day; set needs them, so nobody can set a day by accident before it was shown.
    They follow only from the run number, the world, the day and the moves so far. second: the first try of this day was refused."""
    x = int(hashlib.sha256(json.dumps(["day code", run.kind, run.number, j, day, rows, bool(second)]).encode()).hexdigest(), 16)
    return "".join(CODE_LETTERS[x // 20 ** i % 20] for i in range(4))


def set_command(j, folder, day="DAY", code="CODE"):
    return f'{me()} set {j} {day} {code} "{FORM}" --run "{folder}"'


def open_world(a):
    run = find_run(a)
    if not 1 <= a.world <= run.count:
        sys.exit(f"The worlds are 1 to {run.count}.")
    run.play_as({"way": "agent", "day_code": True})
    return run, run.world(a.world), run.state(a.world)


def turn(a):
    run, w, state = open_world(a)
    if over(state):
        print(next_words(run, a.world, w, state))
        return
    command, k = set_command(a.world, run.folder), len(state["rows"])
    if a.all:  # for a new helper that takes over a world
        print(first_words(w, command) + "\n")
        for i, row in enumerate(state["rows"]):
            print(day_words(w, i, state["rows"]) + "\nYou set: " + " ".join(f"{x}={'on' if s == '1' else 'off'}" for x, s in zip(LETTERS, row)))
        if state["again"]:
            print(day_words(w, k, state["rows"]))
    if not a.all or state["again"]:
        print(next_words(run, a.world, w, state))
    else:
        print(day_words(w, k, state["rows"]) + ready(run, a.world, w, state))
    if state.get("seen") != k:
        state["seen"] = k
        run.save(a.world, state)


def ready(run, j, w, state):
    """The full command for the day that is shown, with its code."""
    day = w.turns[len(state["rows"])]
    return f"\nThe command for day {day}:\n{set_command(j, run.folder, day, day_code(run, j, day, state['rows'], state['again']))}"


def next_words(run, j, w, state):
    """What turn (without --all) shows. set always prints the same."""
    return f"World {j} is finished." if over(state) else message(w, state, set_command(j, run.folder)) + ready(run, j, w, state)


def set_switches(a):
    run, w, state = open_world(a)
    if over(state):
        print(next_words(run, a.world, w, state))
        return
    code, *switches = " ".join(a.code_and_switches).split() or [""]
    rows, k = state["rows"], len(state["rows"])
    fits = lambda i, second: a.day == w.turns[i] and code.upper() == day_code(run, a.world, a.day, rows[:i], second)
    if state.get("seen") != k or not fits(k, state["again"]):  # not a try, nothing is changed
        if any(fits(i, second) for i in range(k + 1) for second in (False, True)):  # sent again: it was taken, or refused, before
            if state["again"] and fits(k, False):  # perhaps better switches with the code of the refused try
                print("This command was not read: its code was used by your first try. For the second try, use the new code below.")
            print(next_words(run, a.world, w, state))
        else:
            print(f'Nothing was changed: this is not the code of the day you have to set now. Look at the day first, with this command:\n'
                  f'{me()} turn {a.world} --run "{run.folder}"\nIt shows the day and the full set command with its code. Each day has a new code.')
        return
    if not switches:
        print("Nothing was changed: the eight switches are missing." + ready(run, a.world, w, state))
        return
    take(w, state, "SWITCHES: " + " ".join(switches).replace("SWITCHES:", ""))
    state["seen"] = len(state["rows"])  # the next day is shown here
    run.save(a.world, state)
    print(next_words(run, a.world, w, state))


# ----- run: a server on this computer, or an API -----

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # a redirect could carry the API key to another place
        return None


def server_text(error, key):
    """What the server says about a refused call: one line, never the API key."""
    try:
        said = " ".join(error.read().decode("utf-8", "replace").split())
    except (OSError, http.client.HTTPException):
        return ""
    return said.replace(key, "[key]") if key else said


def seen_text(message):
    """The visible text of a reply. Thinking is never kept or sent back, for no maker."""
    text = message.get("content") or ""
    if isinstance(text, list):
        text = "".join(p.get("text") or "" for p in text if p.get("type") == "text")
    text = text.rsplit("</think>", 1)[-1]
    return "" if text.lstrip().startswith("<think>") else text.strip()


WINDOW_HELP = (f"The model must be able to hold {WINDOW:,} tokens at once (often called context length, context window or num_ctx). "
               "Set this in your server.")


def ask_url(a, stop):
    key = os.environ.get("NOTYET_API_KEY", "").strip()  # optional; never printed or stored
    url = a.url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or "@" in u.netloc or u.query:
        sys.exit("--url must look like https://host, without a password or a '?'")
    if key and u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("An API key is sent only to an https address.")
    head = {"Content-Type": "application/json", "User-Agent": "notyet/1"}
    if key:
        head["Authorization"] = "Bearer " + key
    send = urllib.request.build_opener(NoRedirect).open
    field = ["max_tokens"]  # some servers want max_completion_tokens; changed once, for all calls

    def pause(seconds):
        if stop.wait(seconds):
            raise Fault("Another world stopped the run.")

    def ask(messages):
        """The visible text, and how many tokens the server says it read (None if it does not say)."""
        tries = waits = 0
        while True:
            pause(0)
            used = field[0]
            body = {"model": a.model, "messages": messages, used: a.limit, **a.body}
            try:
                with send(urllib.request.Request(url, json.dumps(body).encode(), head), timeout=a.timeout) as r:
                    got = json.loads(r.read())
                text = seen_text(got["choices"][0]["message"])
                read = (got.get("usage") or {}).get("prompt_tokens")
                wrote = (got.get("usage") or {}).get("completion_tokens")
                if got.get("truncated") is True and not a.window_ok:
                    raise Fault(f"The server says that it cut the text. {WINDOW_HELP}")
                if got["choices"][0].get("finish_reason") == "length" and isinstance(wrote, int) and wrote < 0.9 * a.limit and not a.window_ok:
                    raise Fault(f"The server cut a reply after {wrote} tokens, before the limit of {a.limit}. {WINDOW_HELP}\n"
                                "If you are sure that the window is large enough, add --window-ok.")
                return text, read if isinstance(read, int) and read > 0 else None
            except urllib.error.HTTPError as e:
                if e.code in (429, 503) and waits < MANY_WAITS:  # busy: wait, this is not a failed call
                    waits += 1
                    asked = e.headers.get("Retry-After", "")
                    pause(min(float(asked) if asked.isdigit() else WAIT * 2 ** waits, LONGEST_WAIT))
                    continue
                said = server_text(e, key)
                if e.code in (400, 422) and used == "max_tokens" and "max_completion_tokens" in said:
                    field[0] = "max_completion_tokens"
                    continue
                if re.search(r"context.{0,20}(length|size|window)|num_ctx|n_ctx|too long|too many tokens", said, re.I):
                    raise Fault(f"The server refuses the text as too long. It says: {said[:300]}\n{WINDOW_HELP}") from None
                if e.code < 500 and e.code not in (408, 409, 429):
                    raise Fault(f"The server answers {e.code}: {said[:300] or 'no text'}\nCheck the address, the model name and the API key"
                                + (", or try --limit 4000." if e.code in (400, 422) else ".")) from None
                said = f"The server answers {e.code}: {said[:300]}"
            except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
                said = f"No readable reply from the server ({type(e).__name__})."
            tries += 1
            if tries == TRIES:
                raise Fault(said)
            pause(WAIT * 4 ** (tries - 1))
    return ask


def play_world(run, j, ask, a, replies):
    """Plays one world to its end. The state is written down after each reply, so that a stop costs one reply at most."""
    w, state = run.world(j), run.state(j)
    chat = state.setdefault("chat", [])
    while not over(state):
        text = message(w, state)
        sent = [{"role": "system", "content": SYSTEM}, *chat, {"role": "user", "content": text}]
        reply, read = ask(sent)
        before = state.get("read")
        if read and not a.window_ok and (before and read <= before or read * 6 < sum(len(m["content"]) for m in sent)):
            raise Fault(f"In world {j} the server read only {read} tokens, fewer than were sent. It seems to drop the start of the game. "
                        f"{WINDOW_HELP}\nIf you are sure that the window is large enough, add --window-ok.")
        take(w, state, reply)
        chat += [{"role": "user", "content": text}, {"role": "assistant", "content": reply or "(no answer)"}]
        state["read"] = read or before
        run.save(j, state)
        replies.append(1)
    return state["failed"]


def play(a):
    if a.parallel < 1 or a.limit < 1:
        sys.exit("--parallel and --limit must be 1 or more.")
    if not isinstance(a.body, dict):
        sys.exit("--body must be a JSON object, such as {\"reasoning_effort\": \"medium\"}")
    run, stop = find_run(a), threading.Event()
    ask = ask_url(a, stop)
    run.play_as({"way": "run", "url": a.url, "model": a.model, "limit": a.limit, "body": a.body, "window_ok": a.window_ok})
    states = {j: run.state(j) for j in range(1, run.count + 1)}
    todo = [j for j, s in states.items() if not over(s)]
    left = sum(TURNS - len(states[j]["rows"]) for j in todo)
    print(f"{run.count} worlds, {len(todo)} to play now: about {left} replies. A paid API costs money.\n{WINDOW_HELP} "
          "Many local programs have a smaller window at first and drop the start of the game without a word.")
    if todo and run.kind != "practice":
        print("A careful model wrote about 9,000 tokens for each world, thinking included. "
              f"At 30 tokens a second, one world after the other, that is about {max(1, round(len(todo) * 9000 / 30 / 3600))} hours.")
    replies, begun, done = [], time.time(), 0
    pool = ThreadPoolExecutor(a.parallel)
    try:
        calls = {pool.submit(play_world, run, j, ask, a, replies): j for j in todo}
        waiting = set(calls)
        while waiting:
            ready, waiting = wait(waiting, timeout=1, return_when=FIRST_COMPLETED)  # in short steps, so that Ctrl+C is noticed at once
            for call in ready:
                failed = call.result()
                done += 1
                left = sum(TURNS - len(run.state(calls[c])["rows"]) for c in waiting)
                more = f" About {max(1, round((time.time() - begun) / max(1, len(replies)) * left / 60))} min to go." if left else ""
                print(f"World {calls[call]} {'failed: no usable answer, twice' if failed else 'done'}. {done} of {len(todo)}.{more}", flush=True)
    except (Fault, KeyboardInterrupt) as e:
        stop.set()
        print(f"Stopped. {e}\nThe answers so far are kept. Type the same line again to go on.", file=sys.stderr, flush=True)
        os._exit(1)  # not sys.exit: that would wait for the calls that are still running
    finally:
        stop.set()  # any other fault: the other worlds stop too
    print(f'All worlds are played. Next: {me()} score --run "{run.folder}"')


# ----- score -----

def score(a):
    run = find_run(a)
    states = [run.state(j) for j in range(1, run.count + 1)]
    missing = [str(j) for j, s in enumerate(states, 1) if not over(s)]
    if missing:
        sys.exit(f"{len(missing)} worlds are not finished: {' '.join(missing)}\nOnly a whole run gets a score.")
    if run.kind == "practice":
        print(f"Practice finished. Failed worlds: {sum(s['failed'] for s in states)} of {run.count}. Practice gives no score. For a real run: {me()} new")
        return
    worlds = [{"rows": s["rows"], "failed": s["failed"]} for s in states]
    got = score_of(run.number, worlds, run.kind)
    if "error" in got:
        sys.exit(f"No score. {got['error']} Was a file in the run folder changed?")
    settings = read_json(os.path.join(run.folder, "settings.json"))
    path = os.path.join(run.folder, "send.json")
    mark = {"day_code": True} if settings.get("day_code") else {}  # agent way only: every answer needed the code of its day
    write_json(path, {"test": TEST, "version": VERSION, "kind": run.kind, "number": run.number, "way": settings["way"], **mark,
                      "limit": settings.get("limit"), "runs_made": runs_made(), "worlds": worlds})
    print(f"""{'Short run. ' if run.kind == 'short' else ''}Score: {got['score']}   (half right = 0, all right = 100)
Range (90%): {got['low']} to {got['high']}
Control, worlds without delays: {got['control']}{' (also has trouble without delays)' if got['trouble'] else ''}
Failed worlds: {got['failed']} of {run.count}
Runs made on this computer: {runs_made() or 'not known'}

To compare: a simple rule gets about 34, a fixed recipe about 86, a program that calculates about 98.
A gap of up to about {CHANCE[run.kind]} points between two single runs may be chance.
The file to send: {path}
It holds the run number, the version, the kind of run, the switches, the failed worlds, the way of playing, the reply limit and the number of runs made. Nothing was sent.""")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace", line_buffering=True)  # some Windows terminals cannot show every letter
    ap = argparse.ArgumentParser(description="Not in yet: a small game for language models.")
    parts = ap.add_subparsers(dest="part", required=True, metavar="new | practice | run | turn | set | score")
    for name, text in (("new", "make a run with 50 worlds"), ("practice", "make a practice run with 2 worlds and no score")):
        p = parts.add_parser(name, help=text)
        p.add_argument("--number", help="a run number, for tests; without it the number is drawn at random")
        if name == "new":
            p.add_argument("--short", action="store_true", help="25 worlds instead of 50, for a small plan")
    r = parts.add_parser("run", help="play with a model at an address: on your computer, or an API")
    r.add_argument("--url", required=True, help="the \"chat completions\" address, for example http://localhost:11434/v1")
    r.add_argument("--model", required=True, help="the name of the model, as the server knows it")
    r.add_argument("--parallel", type=int, default=1, help="worlds at the same time (1)")
    r.add_argument("--timeout", type=float, default=900, help="seconds to wait for one reply (900)")
    r.add_argument("--limit", type=int, default=16000, help="longest reply in tokens (16000)")
    r.add_argument("--body", type=json.loads, default={}, help="more fields of the request, as JSON")
    r.add_argument("--window-ok", action="store_true", help=f"you are sure that the window is {WINDOW:,} tokens or more: do not check it")
    t = parts.add_parser("turn", help="for an agent app: show one world today")
    t.add_argument("--all", action="store_true", help="show the whole world so far, for a new helper that takes over")
    s = parts.add_parser("set", help="for an agent app: set the eight switches of one world and show the next day")
    for p in (t, s):
        p.add_argument("world", type=int)
    s.add_argument("day", type=int, help="the day you are looking at")
    s.add_argument("code_and_switches", nargs="+", help=f'the code shown with that day, then "{FORM}"')
    for p in (r, t, s, parts.add_parser("score", help="work out the score and write the file to send")):
        p.add_argument("--run", help="the run folder, if there is more than one")
    a = ap.parse_args()

    def end(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, end)
    {"new": new, "practice": new, "run": play, "turn": turn, "set": set_switches, "score": score}[a.part](a)


if __name__ == "__main__":
    main()
