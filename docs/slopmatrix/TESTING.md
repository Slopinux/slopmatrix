# slopmatrix tests

Shared rules, deadlines and quality gates:
[TESTING.md](https://github.com/Slopinux/slopinux/blob/main/docs/TESTING.md).

- `make slopmatrix-test` and `make slopmatrix-ubsan-test` (part of `make check`) — 466 checks each,
  of the normal build and of one with undefined-behaviour traps. `scripts/tests/slopmatrix-test.py`
  runs the program in pseudo-terminals and reads its output with a small terminal that refuses
  every unknown sequence. It records each change of a cell, so it checks how the rain moves: a
  character stays in place, streams go down row by row, `-o` moves whole columns, `-a` gives them
  different speeds. It also covers every option, key and wrong argument, the colors and weights,
  the message, sizes from 1x1 to 121x40 and their change, job control, and that every way to end
  gives the terminal back as it was, also when the terminal takes no output: then every signal, also
  from Ctrl-C and Ctrl-Z, still has to work at once, also when it comes again and again, as with a held
  key, and what was typed before these keys must not reach the shell. (`q` works only when the
  terminal takes output again.) A stopped job that is killed must leave the shell a usable terminal,
  keys that send a sequence are no commands in one piece or byte by byte, a signal between two writes must not be lost, and what the terminal showed
  before must stay, however soon the program ends. No session may switch the alternate screen on
  twice, which breaks the shell in Vim's terminal, wherever in the output the terminal stops
  reading. Some checks measure time, so they can fail on a
  machine that is busy with something else.
- Not tested automatically: that the program waits until a slow serial line has sent the output of
  earlier programs. A pseudo-terminal cannot show that, and the SDK's boot test has no slow line.
  Also not that the terminal takes only a part of the switch to the alternate screen.
- `tests/slopmatrix/boot.sl` (`make run-tests`) — runs it in a booted Slopinux in QEMU on the
  kernel's text console and reads `/dev/vcs1`: the message and the rain are there, SIGTERM ends it
  with status 143, and the console is empty afterwards.
