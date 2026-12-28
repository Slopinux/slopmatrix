#!/usr/bin/env python3
"""Tests slopmatrix in a pseudo-terminal, with a small terminal that reads its output.

usage: slopmatrix-test.py PROGRAM

The terminal knows only the sequences that the Linux console and slopgfx's terminal know too,
and refuses every other. It keeps every change of a cell, so the tests see how the rain moves,
not only how it looks at one moment.
"""
import codecs
from collections import namedtuple
from concurrent.futures import ProcessPoolExecutor
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time

PROGRAM = Path(sys.argv[1]).resolve()
NAME = PROGRAM.name
GREEN, WHITE = 2, 7
COLORS = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
DEADLINE = 20
Cell = namedtuple("Cell", "ch color bold")
BLANK = Cell(" ", 7, False)
checks = failures = 0


def check(name, condition, detail=""):
    global checks, failures
    checks += 1
    if not condition:
        failures += 1
        print(f"{NAME}-test: FAIL: {name}: {detail}", file=sys.stderr)


class Terminal:
    SEQUENCE = re.compile(r"\x1b\[(\??)([0-9;]*)([A-Za-z])")

    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.next_size = None
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.text = ""
        self.received = 0  # bytes
        self.modes = {25: True, 1049: False}
        self.saved_twice = 0  # how often the alternate screen came while it was on
        self.color, self.bold = 7, False
        self.changes = []  # (row, col, old cell, new cell)
        self.frames = None  # if a list, the columns after every frame
        self.last = (0, 0)
        self.clear()

    def clear(self):
        if self.next_size:
            (self.rows, self.cols), self.next_size = self.next_size, None
        self.grid = [[BLANK] * self.cols for _ in range(self.rows)]
        self.row = self.col = 0

    def feed(self, data):
        self.received += len(data)
        self.text += self.decoder.decode(data)
        while self.text:
            if self.text[0] != "\x1b":
                self.put(self.text[0])
                self.text = self.text[1:]
                continue
            match = self.SEQUENCE.match(self.text)
            # The program drops what the terminal has not taken yet when it ends, maybe in the
            # middle of a sequence. The next one then begins, as in a real terminal.
            if not match and (cut := re.match(r"\x1b\[?\??[0-9;]*(?=\x1b)", self.text)):
                self.text = self.text[cut.end():]
                continue
            if not match:
                if len(self.text) > 20:
                    raise ValueError(f"unknown sequence {self.text[:20]!r}")
                return
            self.text = self.text[match.end():]
            self.control(match[1], [int(part or 0) for part in match[2].split(";")], match[3])

    def control(self, private, args, letter):
        if private and letter in "hl" and args[0] in self.modes:
            # Some terminals, as Vim's, then save the cursor and its colour over the shell's.
            self.saved_twice += args[0] == 1049 and letter == "h" and self.modes[1049]
            self.modes[args[0]] = letter == "h"
        elif letter == "H":
            self.row = max(args[0], 1) - 1
            self.col = max(args[1] if len(args) > 1 else 1, 1) - 1
        elif letter == "J" and args == [2]:
            self.clear()
        elif letter == "m":
            for arg in args:
                if arg == 0:
                    self.color, self.bold = 7, False
                elif arg == 1:
                    self.bold = True
                elif 30 <= arg <= 37:
                    self.color = arg - 30
                else:
                    raise ValueError(f"unknown colour {arg}")
        else:
            raise ValueError(f"unknown sequence {private}{args}{letter}")

    def put(self, ch):
        if self.next_size:
            return  # this was sent before the program saw the new size
        if ord(ch) < 32 or self.row >= self.rows or self.col >= self.cols:
            raise ValueError(f"{ch!r} at {self.row},{self.col} of {self.rows}x{self.cols}")
        # A frame is drawn from the top down, so a step back begins the next one.
        if self.frames is not None and (self.row, self.col) <= self.last:
            self.frames.append(self.columns())
        self.last = self.row, self.col
        new = BLANK if ch == " " else Cell(ch, self.color, self.bold)
        self.changes.append((self.row, self.col, self.grid[self.row][self.col], new))
        self.grid[self.row][self.col] = new
        self.col += 1

    def lit(self):
        return [cell for row in self.grid for cell in row if cell.ch != " "]

    def line(self, row):
        return "".join(cell.ch for cell in self.grid[row])

    def columns(self):
        return ["".join(row[col].ch for row in self.grid) for col in range(0, self.cols, 2)]


class Session:
    """The program in a terminal of its own. With shell, a parent in the same session starts it
    as a job, as a shell does: only such a program can be stopped with Ctrl-Z. With source, the
    job has that terminal as its input and runs in the background. earlier is output that the
    terminal gets before the program starts, or FULL for as much as it takes."""
    FULL = b" " * 4096

    def __init__(self, *args, rows=24, cols=80, shell=False, source=None, earlier=b""):
        self.screen = Terminal(rows or 24, cols or 80)
        self.status = None
        go, ready = os.pipe()
        reports, report = os.pipe()
        orders, self.orders = os.pipe()
        self.pid, self.master = pty.fork()
        if self.pid == 0:
            try:
                os.close(ready)
                os.close(self.orders)
                os.read(go, 1)  # until the size is set
                if shell:
                    self.be_shell(report, orders, args, source)
                os.execv(PROGRAM, [NAME, *args])
            finally:
                os._exit(127)
        os.close(go)
        os.close(report)
        os.close(orders)
        self.reports = reports
        self.resize(rows, cols, now=True)
        self.before = termios.tcgetattr(self.master)
        if earlier:
            self.fill(earlier)
        os.close(ready)

    @staticmethod
    def be_shell(report, orders, args, source):
        """Start the job, and take the terminal back whenever it stops. An order then says how it
        goes on: f and b are fg and bg, and k is kill, which wakes a stopped job too. The last
        word of a report is how much typed input is left for the shell."""
        def unread():
            return struct.unpack("i", fcntl.ioctl(0, termios.FIONREAD, bytes(4)))[0]

        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
        job = os.fork()
        if job == 0:
            os.setpgid(0, 0)
            if source:
                os.dup2(os.open(source, os.O_RDWR | os.O_NOCTTY), 0)
                os.write(report, b"started %d\n" % os.getpid())
            else:
                os.tcsetpgrp(0, os.getpid())
            signal.signal(signal.SIGTTOU, signal.SIG_DFL)
            os.execv(PROGRAM, [NAME, *args])
        while True:
            _, status = os.waitpid(job, os.WUNTRACED)
            if not os.WIFSTOPPED(status):
                os.write(report, b"ended %d\n" % unread())
                os._exit(os.waitstatus_to_exitcode(status) & 255)
            os.tcsetpgrp(0, os.getpgrp())
            os.write(report, b"stopped %d %d %d\n" % (os.WSTOPSIG(status), job, unread()))
            order = os.read(orders, 1)
            if order == b"f":
                os.tcsetpgrp(0, job)
            elif order == b"k":
                os.kill(job, signal.SIGTERM)
            os.kill(job, signal.SIGCONT)

    def report(self):
        """What the shell says next: [b"stopped", signal, job, unread] or [b"ended", unread], or []
        in time."""
        if not select.select([self.reports], [], [], DEADLINE)[0]:
            return []
        return os.read(self.reports, 100).split()

    def order(self, order):
        os.write(self.orders, order)

    def fill(self, data):
        """Output of another program: this once, or for FULL until the terminal takes no more."""
        slave = os.open(os.ptsname(self.master), os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        if data is not self.FULL:
            assert os.write(slave, data) == len(data)
        else:
            for _ in range(3):  # the kernel moves some of it on, which makes room again
                try:
                    while True:
                        os.write(slave, data)
                except BlockingIOError:
                    time.sleep(0.05)
        os.close(slave)

    def rest(self):
        """All output that is left, as it is."""
        data = b""
        while select.select([self.master], [], [], 0.2)[0]:
            try:
                data += os.read(self.master, 65536)
            except OSError:  # the program has ended
                break
        return data

    def drain(self):
        while self.read(0.1):
            pass

    def resize(self, rows, cols, now=False):
        if not now:
            self.screen.next_size = rows, cols
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def read(self, wait):
        """Read what comes within the time. False if nothing came."""
        if not select.select([self.master], [], [], wait)[0]:
            return False
        try:
            data = os.read(self.master, 65536)
        except OSError:  # the program has ended
            return False
        self.screen.feed(data)
        return bool(data)

    def until(self, condition):
        end = time.monotonic() + DEADLINE
        while not condition(self.screen):
            if time.monotonic() > end:
                return False
            self.read(0.1)
        return True

    def run_for(self, seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.read(left)
        return self

    def press(self, keys):
        os.write(self.master, keys)

    def wait(self):
        """The exit status, negative for a signal, or None if it does not end."""
        end = time.monotonic() + DEADLINE
        while self.status is None and time.monotonic() < end:
            self.read(0.02)
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                while self.read(0.02):
                    pass
                self.status = os.waitstatus_to_exitcode(status)
        return self.status

    def ends_unread(self, seconds):
        """Whether it ends in time although nobody reads its output."""
        end = time.monotonic() + seconds
        while self.status is None and time.monotonic() < end:
            time.sleep(0.02)
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = os.waitstatus_to_exitcode(status)
        return self.status is not None

    def close(self):
        if self.status is None:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
        os.close(self.master)
        os.close(self.reports)
        os.close(self.orders)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        check("the alternate screen is not switched on twice",
              not self.screen.saved_twice, self.screen.saved_twice)


def raining(screen):
    return len(screen.lit()) > screen.rows * screen.cols // 12


def given_back(name, session, empty=True):
    """The terminal is as it was before, and empty. Not empty if the program cannot know whether
    the alternate screen is on: a terminal without one, as this one, then keeps what was drawn."""
    screen = session.screen
    check(f"{name}: the screen is empty", not empty or not screen.lit(), screen.lit()[:5])
    check(f"{name}: colour", (screen.color, screen.bold) == (7, False),
          (screen.color, screen.bold))
    check(f"{name}: cursor and alternate screen", screen.modes == {25: True, 1049: False},
          screen.modes)
    now = termios.tcgetattr(session.master)
    check(f"{name}: terminal attributes", now == session.before, now)


def test_arguments():
    def run(*args):
        return subprocess.run([PROGRAM, *args], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=DEADLINE)

    source = (Path(__file__).parents[2] / "slopmatrix/main.c").read_text()
    version = re.search(r'#define VERSION "(.*)"', source)[1]
    for option in ("-V", "--version"):
        result = run(option)
        check(option, (result.returncode, result.stdout) == (0, f"slopmatrix {version}\n"), result)
    for option in ("-h", "-?", "--help"):
        result = run(option)
        check(option, result.returncode == 0 and not result.stderr, result)
        for letter in "abBcCrmkouMtsLnhV":
            check(f"{option} names -{letter}", f"\n  -{letter}" in result.stdout, result.stdout)
    for args, problem in [
            (["-x"], "unknown option in -x"), (["-aZ"], "unknown option in -aZ"),
            (["rain"], "unknown argument rain"), (["--rain"], "unknown argument --rain"),
            (["-"], "unknown argument -"), (["-C"], "a value is missing after -C"),
            (["-au"], "a value is missing after -u"), (["-C", "pink"], "unknown color pink"),
            (["-u", "11"], "the delay is not 0 to 10: 11"), (["-u", "-1"], "not 0 to 10: -1"),
            (["-u", ""], "the delay is not 0 to 10: "), (["-u4x"], "the delay is not 0 to 10: 4x")]:
        result = run(*args)
        check(f"{args} is refused", result.returncode == 2 and problem in result.stderr
              and "usage:" in result.stderr and not result.stdout, result)
    for args, problem in [([], "standard input and output must be a terminal"),
                          (["-t", "/dev/null"], "this is not a terminal"),
                          (["-t", "/dev/none"], "/dev/none: No such file or directory")]:
        result = run(*args)
        check(f"{args} without a terminal", result.returncode == 1 and not result.stdout
              and result.stderr == f"slopmatrix: {problem}\n", result)


def test_rain():
    with Session("-u1") as session:
        check("it rains", session.until(raining))
        session.run_for(2)
        screen = session.screen
        check("raw mode", not termios.tcgetattr(session.master)[3] &
              (termios.ICANON | termios.ECHO))
        check("the cursor is hidden", screen.modes == {25: False, 1049: True}, screen.modes)
        check("only every second column", all(col % 2 == 0 for _, col, _, _ in screen.changes))
        check("only printable ASCII", all("!" <= cell.ch <= "~" for cell in screen.lit()))
        check("not bold", not any(cell.bold for cell in screen.lit()))
        check("the last row and column are used",
              {row for row, *_ in screen.changes} == set(range(24)) and
              {col for _, col, *_ in screen.changes} == set(range(0, 80, 2)))
        # How a cell may change: a white head appears, turns green, and goes dark.
        wrong = [change for change in screen.changes if not (
            (change[2] == BLANK and change[3].color == WHITE) or
            (change[2].color == WHITE and change[3] == Cell(change[2].ch, GREEN, False)) or
            (change[2].color == GREEN and change[3] == BLANK))]
        check("characters stay where they are", not wrong, wrong[:5])
        # A head comes from the first row, or from one row above.
        heads, jumped = {}, []
        for row, col, _, new in screen.changes:
            if new.ch != " " and new.color == WHITE:
                if row != 0 and row - 1 not in heads.get(col, ()):
                    jumped.append((row, col))
                heads[col] = heads.get(col, set()) - {row - 1} | {row}
        check("streams move down row by row", not jumped, jumped[:5])
        session.press(b"q")
        check("q ends it", session.wait() == 0, session.status)
        given_back("q", session)


def moved(before, after):
    """How many rows a column moved down (at most 3), or None."""
    for rows in range(4):
        if after[rows:] == before[:len(before) - rows]:
            return rows
    return None


def test_scrolling():
    for args, same in ((["-o"], True), (["-o", "-a"], False)):
        with Session(*args, "-u2", rows=12) as session:
            session.until(raining)
            session.screen.frames = frames = []
            session.until(lambda screen: len(screen.frames) > 20)
            speeds, unknown = set(), 0
            for previous, now in zip(frames, frames[1:]):
                steps = [moved(a, b) for a, b in zip(previous, now) if a.strip() or b.strip()]
                unknown += steps.count(None)
                speeds.add(len(set(steps)) == 1)
            check(f"{args}: whole columns move down", unknown == 0, unknown)
            check(f"{args}: all at the same speed is {same}", speeds == {True} if same
                  else False in speeds, speeds)


def look(*args, keys=b"", wait=1.5):
    with Session("-u1", *args) as session:
        session.until(raining)
        if keys:
            session.press(keys)
        session.run_for(wait)
        return session.screen


def body(screen):
    """The colours of the characters behind the heads."""
    return {cell.color for cell in screen.lit()} - {WHITE}


def test_colors():
    keys = b")!@#$%^&"
    for color, name in enumerate(COLORS):
        expected = {color} - {WHITE}
        check(f"-C {name}", body(look("-C", name, wait=0.2)) == expected)
        check(f"key {keys[color:color + 1]}",
              body(look("-C", "red" if name != "red" else "blue",
                        keys=keys[color:color + 1], wait=0.5)) == expected)
    check("-r", body(look("-r")) == {1, 2, 3, 4, 5, 6})
    check("key r", len(body(look(keys=b"r"))) == 6)
    check("a color ends the rainbow", body(look("-r", keys=b"$")) == {4})


def test_bold():
    for args, keys, expected in [(["-B"], b"", {True}), (["-b"], b"", {True, False}),
                                 ([], b"B", {True}), ([], b"b", {True, False}),
                                 (["-B"], b"n", {False}), (["-n"], b"B", {True}),
                                 # -n overrides both others, and -B overrides -b, in any order.
                                 (["-B", "-n"], b"", {False}), (["-n", "-B"], b"", {False}),
                                 (["-b", "-n"], b"", {False}), (["-n", "-b"], b"", {False}),
                                 (["-b", "-B"], b"", {True}), (["-B", "-b"], b"", {True})]:
        bold = {cell.bold for cell in look(*args, keys=keys).lit()}
        check(f"bold with {args} and {keys}", bold == expected, bold)


def test_sequences():
    """Keys that send a sequence are no commands, also if it comes byte by byte: Down and F2 of
    the Linux console would turn bold on, and Shift-Up of rxvt the different speeds."""
    for keys in (b"\x1b[B", b"\x1b[1;2B", b"\x1bOB", b"\x1b[[B", b"\x1b\x1b[B"):
        for pause in (0, 0.03):
            with Session("-u1") as session:
                session.until(raining)
                for key in [keys] if not pause else [keys[i:i + 1] for i in range(len(keys))]:
                    session.press(key)
                    session.run_for(pause)
                session.run_for(0.5)
                check(f"{keys} with pauses of {pause} s is no command",
                      not any(cell.bold for cell in session.screen.lit()))
                session.press(b"B")
                check(f"a key after {keys} with pauses of {pause} s is one", session.until(
                    lambda screen: all(cell.bold for cell in screen.lit())))
    with Session("-u1") as session:
        session.until(raining)
        session.press(b"\x1bB")
        session.run_for(0.2)
        session.press(b"\x1bq")
        session.run_for(0.5)
        check("Alt with a letter is no command", session.screen.modes[1049] and
              not any(cell.bold for cell in session.screen.lit()))
    with Session("-u10") as session:
        session.until(raining)
        session.press(b"\x1b")
        session.run_for(0.2)
        session.press(b"q")
        check("q after Escape ends it", session.wait() == 0, session.status)


def test_characters():
    check("-m", {cell.ch for cell in look("-m").lit()} == {"λ"})
    check("key m", {cell.ch for cell in look(keys=b"m").lit()} == {"λ"})
    check("key m again", len({cell.ch for cell in look("-m", keys=b"m").lit()}) > 20)
    japanese = {cell.ch for cell in look("-c").lit()}
    check("-c", len(japanese) > 20 and all("\uff66" <= ch <= "\uff9d" for ch in japanese),
          japanese)

    def rewritten(screen):
        return sum(old.ch != new.ch and " " not in (old.ch, new.ch)
                   for _, _, old, new in screen.changes)
    check("-k", rewritten(look("-k")) > 50)
    check("without -k", rewritten(look()) == 0)


def test_speed():
    def heads(delay):
        with Session("-u10") as session:
            session.press(delay)
            session.run_for(0.3)
            session.screen.changes.clear()
            session.run_for(1)
            return sum(row == 0 and new.color == WHITE for row, _, _, new in session.screen.changes)
    slow, fast = heads(b"9"), heads(b"1")
    check("a smaller delay is faster", fast > 2 * slow, (slow, fast))


def test_message():
    with Session("-u1", "-M", "Wake up,\x1b[31m Neo\u00e9") as session:
        session.until(raining)
        session.run_for(1)
        text = "Wake up,?[31m Neo??"
        rows = [session.screen.line(row) for row in (11, 12, 13)]
        begin = (80 - len(text)) // 2
        around = slice(begin - 2, begin + len(text) + 2)
        check("-M in the middle, cleaned", rows[1][around] == f"  {text}  ", rows)
        check("-M has a border", not (rows[0][around] + rows[2][around]).strip(), rows)
    with Session("-M", "0123456789", rows=3, cols=4) as session:
        check("a long message is cut", session.until(lambda s: s.line(1) == "0123"),
              session.screen.line(1))


def test_ending():
    with Session("-s") as session:
        session.until(raining)
        session.press(b"x")
        check("-s ends with any key", session.wait() == 0, session.status)
        given_back("-s", session)
    with Session() as session:
        session.until(raining)
        session.press(b"x\x13\x1a")  # Ctrl-S and, with no shell to return to, Ctrl-Z
        session.run_for(0.5)
        session.screen.changes.clear()
        session.run_for(0.5)
        check("other keys do not end it", bool(session.screen.changes))
        session.press(b"\x03")
        check("Ctrl-C ends it", session.wait() == -signal.SIGINT, session.status)
        given_back("Ctrl-C", session)
    with Session("-L", "-s") as session:
        session.until(raining)
        session.press(b"q\x03\x1a\x1c")
        session.run_for(0.5)
        check("-L says so", "  Computer locked.  " in session.screen.line(12),
              session.screen.line(12))
        session.screen.changes.clear()
        session.run_for(0.5)
        check("no key ends -L", bool(session.screen.changes))
        os.kill(session.pid, signal.SIGTERM)
        check("SIGTERM ends -L", session.wait() == -signal.SIGTERM, session.status)
        given_back("-L", session)
    with Session() as session:
        session.until(raining)
        os.kill(session.pid, signal.SIGHUP)
        check("SIGHUP ends it", session.wait() == -signal.SIGHUP, session.status)
    with Session("-u0", "-o") as session:
        time.sleep(2)  # nobody reads, so the terminal is full
        os.kill(session.pid, signal.SIGTERM)
        check("a terminal that takes nothing does not keep it", session.ends_unread(DEADLINE))
        session.drain()
        given_back("a full terminal", session, empty=False)


def test_signal_between_writes():
    """The terminal becomes full and the signal comes while the program computes a frame. It must
    not start a write then, which nothing would interrupt. Without that check nearly every try
    fails."""
    for _ in range(4):
        with Session("-u0", rows=200, cols=400) as session:
            # Read fast, without a look at it: the program then computes most of the time.
            end = time.monotonic() + 0.15
            while time.monotonic() < end:
                os.read(session.master, 65536)
            os.kill(session.pid, signal.SIGSTOP)
            os.waitpid(session.pid, os.WUNTRACED)
            while select.select([session.master], [], [], 0.05)[0]:
                os.read(session.master, 65536)
            session.fill(session.FULL)
            os.kill(session.pid, signal.SIGTERM)
            os.kill(session.pid, signal.SIGCONT)
            check("a signal between two writes ends it", session.ends_unread(3))


def only_alternate_cleared(name, data):
    """Before each sequence that clears, the last switch must be to the alternate screen, and the
    last one of all must be back. Or it sent nothing."""
    cleared = [data[:match.start()].rpartition(b"\x1b[?1049")[2][:1]
               for match in re.finditer(rb"\x1b\[2J", data)]
    check(f"{name}: only the alternate screen is cleared", set(cleared) <= {b"h"} and
          (b"\x1b" not in data or data.endswith(b"\x1b[?1049l")), data[-80:])


def test_earlier_output():
    """What the terminal showed before must stay, however soon the program ends."""
    # More than the 4096 bytes that the reading end keeps, but less than makes the terminal full.
    earlier = b"".join(b"line %d\n" % number for number in range(600))
    shown = earlier.replace(b"\n", b"\r\n")
    # For a typed key the kernel itself would drop the output, and the program would not know.
    for name, key in (("SIGTERM", None), ("Ctrl-C", b"\x03"), ("Ctrl-\\", b"\x1c")):
        with Session("-u10", earlier=earlier) as session:
            time.sleep(0.5)
            if key:
                session.press(key)
            else:
                os.kill(session.pid, signal.SIGTERM)
            check(f"{name}: it ends before its output was read", session.ends_unread(DEADLINE))
            data = session.rest()
            check(f"{name}: earlier output is not lost", data.startswith(shown), len(data))
            only_alternate_cleared(name, data)
    with Session(earlier=Session.FULL) as session:
        time.sleep(0.5)
        os.kill(session.pid, signal.SIGTERM)
        check("it ends before the terminal took anything", session.ends_unread(DEADLINE))
        only_alternate_cleared("a full terminal", session.rest())
    # The terminal takes output again when the program has given up a part of what it sends last.
    with Session("-u0", earlier=earlier) as session:
        time.sleep(1)
        slave = os.open(os.ptsname(session.master), os.O_RDWR | os.O_NOCTTY)
        termios.tcflow(slave, termios.TCOOFF)
        os.kill(session.pid, signal.SIGTERM)
        time.sleep(1.5)
        termios.tcflow(slave, termios.TCOON)
        os.close(slave)
        check("it ends when the output was stopped", session.ends_unread(DEADLINE))
        only_alternate_cleared("stopped output", session.rest())


def test_terminal_that_becomes_full():
    """Nobody reads any more, long after the switch to the alternate screen has arrived. The
    program must not switch again, which every session checks, and it can still be stopped."""
    def fill(session):
        session.until(lambda screen: screen.received > 50000)
        time.sleep(0.5)

    for name, key in (("SIGTERM", None), ("Ctrl-C", b"\x03")):
        with Session("-u0") as session:
            fill(session)
            if key:
                session.press(key)
            else:
                os.kill(session.pid, signal.SIGTERM)
            check(f"{name} ends it on a full terminal", session.ends_unread(DEADLINE))
            session.drain()
            given_back(f"{name} on a full terminal", session)
    # As with a serial line's flow control, or Ctrl-S in another program.
    with Session("-u0") as session:
        fill(session)
        slave = os.open(os.ptsname(session.master), os.O_RDWR | os.O_NOCTTY)
        termios.tcflow(slave, termios.TCOOFF)
        os.kill(session.pid, signal.SIGTERM)
        time.sleep(1.5)
        termios.tcflow(slave, termios.TCOON)
        os.close(slave)
        check("it ends when the output stands still", session.ends_unread(DEADLINE))
        session.drain()
        given_back("output that stood still", session)
    # Who wants it to end does not press the key only once. Each wait for the terminal still has to
    # end in its time: half a second, and 2 s if the terminal does not even take the last bytes.
    for name, key, every, stopped, most in (("held Ctrl-C", b"\x03", 0.05, False, 1.5),
                                            ("SIGTERM again and again", None, 0.2, False, 1.5),
                                            ("SIGTERM to output that stands still", None, 0.4, True,
                                             3.5)):
        with Session("-u0") as session:
            fill(session)
            slave = os.open(os.ptsname(session.master), os.O_RDWR | os.O_NOCTTY)
            if stopped:
                termios.tcflow(slave, termios.TCOOFF)
            begin = time.monotonic()
            while session.status is None and time.monotonic() < begin + most:
                if key:
                    session.press(key)
                else:
                    os.kill(session.pid, signal.SIGTERM)
                session.ends_unread(every)
            took = time.monotonic() - begin
            check(f"{name} ends it", session.status == (-signal.SIGINT if key else -signal.SIGTERM),
                  f"{session.status} after {took:.2f} s")
            check(f"{name}: the terminal's attributes are back",
                  termios.tcgetattr(session.master) == session.before)
            if stopped:
                termios.tcflow(slave, termios.TCOON)
            os.close(slave)
            session.drain()
            if not stopped:
                given_back(name, session)
    # What was typed for the program must not become a command of the shell.
    with Session("-u0", shell=True) as session:
        fill(session)
        session.press(b"ls\n")
        session.press(b"\x03")
        report = session.report()
        check("Ctrl-C leaves no typed keys for the shell", report == [b"ended", b"0"], report)
    for name, key in (("SIGTSTP", None), ("Ctrl-Z", b"\x1a")):
        with Session("-u0", shell=True) as session:
            fill(session)
            session.press(b"ls\n")
            if key:
                session.press(key)
            else:
                os.kill(os.tcgetpgrp(session.master), signal.SIGTSTP)
            report = session.report()
            check(f"{name} stops it on a full terminal", report[:1] == [b"stopped"], report)
            check(f"{name} leaves no typed keys for the shell", report[-1:] == [b"0"], report)
            session.drain()
            given_back(f"{name} on a full terminal", session)
            session.order(b"f")
            check(f"{name}: it goes on", session.until(raining))
            session.press(b"q")
            check(f"{name}: q still ends it", session.wait() == 0, session.status)


def test_terminal_that_becomes_full_early():
    """Nobody reads any more after the first few KB. The switch to the alternate screen has arrived,
    but the program cannot know that. It must not switch again, which every session checks."""
    def take(session, amount):
        while session.screen.received < amount:
            session.screen.feed(os.read(session.master, amount - session.screen.received))

    for amount in (256, 4096, 8192):
        for name, key in (("SIGTERM", None), ("Ctrl-C", b"\x03")):
            name = f"{name} after {amount} bytes"
            with Session("-u0") as session:
                take(session, amount)
                time.sleep(0.5)
                if key:
                    session.press(key)
                else:
                    os.kill(session.pid, signal.SIGTERM)
                check(f"{name} ends it", session.ends_unread(DEADLINE))
                session.drain()
                given_back(name, session, empty=False)
    # A short pause, as on a slow line: nothing is lost then, so the screen is cleared. Several times,
    # because the terminal sometimes has room for the last bytes.
    for amount in (256, 1000, 2000, 4096, 6000, 8192):
        with Session("-u0") as session:
            take(session, amount)
            time.sleep(0.3)
            os.kill(session.pid, signal.SIGTERM)
            time.sleep(0.2)
            check("it ends after a short pause", session.wait() == -signal.SIGTERM, session.status)
            given_back(f"a short pause after {amount} bytes", session)
    # Stopped in the same way, it goes on in the alternate screen.
    with Session("-u0", shell=True) as session:
        take(session, 4096)
        time.sleep(0.5)
        session.press(b"\x1a")
        report = session.report()
        check("Ctrl-Z after 4096 bytes stops it", report[:1] == [b"stopped"], report)
        session.drain()
        given_back("Ctrl-Z after 4096 bytes", session, empty=False)
        session.screen.clear()
        session.order(b"f")
        check("it goes on after that", session.until(raining))
        check("it has the terminal again after that",
              session.screen.modes == {25: False, 1049: True}, session.screen.modes)
        session.press(b"q")
        check("q ends it after that", session.wait() == 0, session.status)
        given_back("q after that", session)


def test_stopping():
    with Session(shell=True) as session:
        session.until(raining)
        session.press(b"\x1a")
        report = session.report()
        session.drain()
        check("Ctrl-Z stops it", report[:1] == [b"stopped"], report)
        given_back("Ctrl-Z", session)
        job = int(report[2])
        session.order(b"f")
        check("it goes on", session.until(raining))
        check("it has the terminal again", session.screen.modes == {25: False, 1049: True})
        # Stopped from outside it cannot tidy up, but it still draws everything again.
        os.kill(job, signal.SIGSTOP)
        session.report()
        session.drain()
        session.screen.clear()
        termios.tcsetattr(session.master, termios.TCSANOW, session.before)
        session.order(b"f")
        check("it draws again after SIGSTOP", session.until(raining))
        session.press(b"q")
        check("q still ends it", session.wait() == 0, session.status)
        given_back("q after a stop", session)


def test_killing_a_stopped_job():
    """The shell has the terminal then. After Ctrl-Z it is as before, so the job must not touch it.
    After SIGSTOP the job has to give the cursor and the normal screen back, but nothing else."""
    give_back = len(b"\x1b[0m\x1b[?25h\x1b[?1049l")
    for name, stop, background, tostop, expected in (
            ("Ctrl-Z", b"\x1a", False, False, 0), ("Ctrl-Z and bg", b"\x1a", True, False, 0),
            ("SIGSTOP", None, False, False, give_back),
            ("SIGSTOP with tostop", None, False, True, give_back)):
        with Session("-u1", shell=True) as session:
            session.until(raining)
            if stop:
                session.press(stop)
            else:
                # The job is the terminal's foreground process group.
                os.kill(os.tcgetpgrp(session.master), signal.SIGSTOP)
            session.report()
            session.drain()
            shell = termios.tcgetattr(session.master)
            shell[:] = session.before
            if tostop:
                shell[3] |= termios.TOSTOP
            termios.tcsetattr(session.master, termios.TCSANOW, shell)
            received = session.screen.received
            if background:
                session.order(b"b")
                report = session.report()
                check(f"{name}: it stops again, as it needs the terminal",
                      report[:2] == [b"stopped", b"%d" % signal.SIGTTOU], report)
            session.order(b"k")
            check(f"{name}: kill ends it", session.report()[:1] == [b"ended"])
            check(f"{name}: as SIGTERM", session.wait() == -signal.SIGTERM & 255, session.status)
            session.drain()
            check(f"{name}: it writes only what is needed",
                  session.screen.received == received + expected,
                  session.screen.received - received)
            check(f"{name}: cursor and alternate screen",
                  session.screen.modes == {25: True, 1049: False}, session.screen.modes)
            now = termios.tcgetattr(session.master)
            check(f"{name}: terminal attributes", now == shell, now)


def test_input_from_another_terminal():
    """In the background, with another terminal as its input, it runs and has to end at once."""
    master, slave = pty.openpty()
    before = termios.tcgetattr(slave)
    with Session("-u1", shell=True, source=os.ttyname(slave)) as session:
        job = int(session.report()[1])
        check("it runs in the background", session.until(raining))
        os.kill(job, signal.SIGTERM)
        report = session.report()
        check("SIGTERM ends it in the background", report[:1] == [b"ended"], report)
        session.drain()
        check("the background job gives the screen back",
              session.screen.modes == {25: True, 1049: False}, session.screen.modes)
        check("its input has its attributes again", termios.tcgetattr(slave) == before)
    os.close(master)
    os.close(slave)


def test_sizes():
    with Session("-u1") as session:
        session.until(raining)
        for rows, cols in ((40, 121), (5, 7), (1, 1), (1, 80), (30, 1), (24, 80)):
            session.resize(rows, cols)
            check(f"{rows}x{cols} is taken over",
                  session.until(lambda screen: screen.next_size is None))
            session.screen.changes.clear()
            session.run_for(1.5)
            used = {row for row, *_ in session.screen.changes}, \
                   {col for _, col, *_ in session.screen.changes}
            check(f"{rows}x{cols} is used", used == (set(range(rows)), set(range(0, cols, 2))),
                  used)
    with Session("-u1", rows=0, cols=0) as session:
        check("a terminal without a size is 24x80", session.until(raining))
        session.run_for(1)
        check("all of 24x80 is used", max(session.screen.changes)[0] == 23 and
              max(col for _, col, *_ in session.screen.changes) == 78)


def test_tty():
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 10, 20, 0, 0))
    screen = Terminal(10, 20)
    process = subprocess.Popen([PROGRAM, "-t", name, "-u1"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    end = time.monotonic() + DEADLINE
    while not raining(screen) and time.monotonic() < end:
        if select.select([master], [], [], 0.1)[0]:
            screen.feed(os.read(master, 65536))
    check("-t uses the terminal", raining(screen))
    os.write(master, b"q")
    # Something has to read, but the test's own descriptor keeps the terminal open.
    while process.poll() is None and time.monotonic() < end:
        if select.select([master], [], [], 0.1)[0]:
            screen.feed(os.read(master, 65536))
    check("-t takes keys from there", process.poll() == 0, process.poll())
    check("-t writes nothing elsewhere", process.communicate() == (b"", b""))
    os.close(master)
    os.close(slave)


def run_test(test):
    test()
    return checks, failures


# The tests mostly wait, so they run at the same time, each in a process of its own. The one that
# needs the processor comes afterwards, because others measure the time between two frames.
if __name__ == "__main__":
    tests = [value for name, value in list(globals().items())
             if name.startswith("test_") and value != test_signal_between_writes]
    with ProcessPoolExecutor(len(tests), max_tasks_per_child=1) as pool:
        results = list(pool.map(run_test, tests))
        results.append(pool.submit(run_test, test_signal_between_writes).result())
    checks, failures = map(sum, zip(*results))
    print(f"{NAME}-test: {checks - failures} of {checks} checks passed")
    sys.exit(failures != 0)
