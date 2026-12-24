# slopmatrix tests

Shared rules, deadlines and quality gates:
[TESTING.md](https://github.com/Slopinux/slopinux/blob/main/docs/TESTING.md).

- `make slopmatrix-test` and `make slopmatrix-ubsan-test` (part of `make check`) — 169 checks each,
  of the normal build and of one with undefined-behaviour traps. `scripts/tests/slopmatrix-test.py`
  runs the program in pseudo-terminals and reads its output with a small terminal that refuses
  every unknown sequence. It records each change of a cell, so it checks how the rain moves: a
  character stays in place, streams go down row by row, `-o` moves whole columns, `-a` gives them
  different speeds. It also covers every option, key and wrong argument, the colors and weights,
  the message, sizes from 1x1 to 121x40 and their change, job control, and that every way to end
  gives the terminal back as it was, also when the terminal takes no output.
- `tests/slopmatrix/boot.sl` (`make run-tests`) — runs it in a booted Slopinux in QEMU on the
  kernel's text console and reads `/dev/vcs1`: the message and the rain are there, SIGTERM ends it
  with status 143, and the console is empty afterwards.
