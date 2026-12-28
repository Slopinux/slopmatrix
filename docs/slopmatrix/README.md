# slopmatrix

`slopmatrix` fills the terminal with falling characters until a key or a signal ends it. It is a
recreation of `cmatrix`: options and keys follow its manual page, the code is original (decision
[slopmatrix-001](DECISIONS.md)).

## Usage

```sh
slopmatrix [-abBchkLmnorsV] [-C color] [-M message] [-t tty] [-u delay]
```

| Option | Effect |
|---|---|
| `-a` | the columns move at different speeds |
| `-b` | some characters are bold, at random |
| `-B` | all characters are bold, also with `-b` |
| `-n` | no character is bold (default), also with `-b` or `-B` |
| `-c` | Japanese characters (half-width katakana); the terminal's font must have them |
| `-C color` | `green` (default), `red`, `blue`, `white`, `yellow`, `cyan`, `magenta` or `black` |
| `-r` | rainbow: every character has its own color |
| `-m` | every character is a lambda (λ); the font must have it too |
| `-k` | characters change while they are visible |
| `-o` | old style: the characters themselves move down, instead of appearing one below the other |
| `-u delay` | time between two frames in units of 10 ms, 0 (as fast as possible) to 10, default 4 |
| `-s` | screensaver: any key ends it |
| `-L` | no key ends it, only a signal from another terminal; shows "Computer locked." |
| `-M message` | shows the message in the middle of the screen |
| `-t tty` | uses this terminal instead of its standard input and output |
| `-h`, `-?`, `--help` | usage |
| `-V`, `--version` | `slopmatrix` and the version |

**`-L` protects nothing.** It ignores the keyboard, but anyone who can reach another terminal of
the user, or switch the console, can end it.

While it runs, except with `-s` or `-L`:

| Key | Effect |
|---|---|
| `a`, `m`, `r` | turn `-a`, `-m`, `-r` on or off |
| `b`, `B`, `n` | as the option |
| `0` to `9` | the delay |
| `!` `@` `#` `$` `%` `^` `&` `)` | red, green, yellow, blue, magenta, cyan, white, black; ends the rainbow |
| `q` | quit |
| Ctrl-C, Ctrl-Z | interrupt, stop as a job of the shell |

The exit status is 0 after a key, 1 for an error such as a missing terminal, and 2 for wrong
arguments. A signal ends it as that signal after the terminal is restored, so a shell sees 130 for
Ctrl-C.

## The terminal

- It needs a terminal that knows cursor positioning, clearing, the 8 basic colors with bold, and
  UTF-8 for `-c` and `-m`. `TERM` is not read. The Linux console and slopgfx's terminal know all
  sequences it needs, and ignore the one for the alternate screen if they have none; the screen
  is then empty afterwards.
- If the terminal stops reading soon after the start and the program is ended then, it cannot know
  whether the alternate screen is on. After half a second it gives the cursor, the color and the
  normal screen back and clears nothing. A terminal without an alternate screen then still shows
  the rain, and if output from before the start was also still waiting, the prompt can be in the
  wrong row.
- Every frame sends only the cells that changed.
- It follows a change of the window's size and starts with an empty screen then. A terminal that
  reports no size, such as a serial line, is taken for 80 by 24. At most 1000 rows and columns
  are used.
- In a message every byte outside printable ASCII becomes `?`. A message longer than a row is cut.

## Differences from cmatrix

- `-f`, `-l` and `-x` do not exist. They choose the terminal type and the special console and X
  fonts of `cmatrix`, which Slopinux does not have.
- `-c` and `-m` need a terminal with such a font, for example one that is connected over the serial
  line. Slopinux's own screens have none: slopgfx's terminal shows `?` for both, and the kernel's
  text console shows `l` for a lambda and mostly blocks for katakana.
