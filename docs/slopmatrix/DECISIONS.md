# slopmatrix decisions

## slopmatrix-001 — A recreation of cmatrix from its manual page

- **Date:** 2026-12-24 · **Status:** implemented. The owner asked for the program and its own
  repository; the choices below are the agent's.
- **Problem:** Slopinux may not port or paste `cmatrix`, which also needs a curses library.
- **Choice:** a C17 program linked only with `sloplibc`, in three files: `rain.c` moves the
  characters and knows no terminal, `screen.c` sends the cells that changed, `main.c` has the
  options, keys and signals. Nobody read or used the source of `cmatrix`. The specification is its
  manual page (cmatrix(1): `-a -b -B -n -o -s -m -u -C -h -V` and the keys), and the usage of its
  version 2 for `-c -k -r -L -M -t` and the keys `m` and `r`.
- **How the rain works:** a cell counts down the steps until it goes dark. The head of a stream
  hands its count to the next cell below, so no list of streams is needed. How a cell looks is
  decided when it is drawn, so every key works at once on the whole screen.
- **Left out:** `-f`, `-l` and `-x`, because there is no terminal database and no special font.
- **Different on purpose:** a signal ends the program as that signal, after the terminal is
  restored, so that a script notices Ctrl-C.
- **Why C:** the only input are arguments and single keys; C is the project's default.

## slopmatrix-002 — Published in `dev`, then in `extra`

- **Date:** 2026-12-26 · **Status:** decided; `diffiii` answered the agent's questions. 0.1.0 is
  in `dev` since 2026-12-27.
- **Choice:**
  1. The first release goes to the channel `dev`. Later the same signed files go to `extra`, not to
     `core`, because no image has the program. That is the way of `slopfetch` (D-268 in
     Slopinux/slopinux), so it also has its conditions: two releases were tested, with an update and
     a rollback, and `slopcc`, which the recipe needs, is in `extra`.
  2. `-f`, `-l` and `-x` stay left out (slopmatrix-001): they are errors, not options without effect.

## slopmatrix-003 — The recipe asks for `slopcc` from 0.1.1 to before 0.2.0

- **Date:** 2026-12-27 · **Status:** proposed for review.
- **Problem:** the recipe of 0.1.0 asks for any `slopcc`. It takes the C library from that package, and
  0.2.0 will not have it any more (D-261 in Slopinux/slopinux). The recipe would then fail in the
  middle of the build.
- **Choice:** `slopcc@>=0.1.1,<0.2.0`. The upper limit is that of D-277 there. Its lower limit is 0.1.2,
  because those programs need `slop_write_all`; this one does not use it, and 0.1.1 is the oldest
  version with which the recipe was tested. SPAM refuses any other before it fetches or runs anything.
- **Limits:** the recipe of 0.1.0 stays as it is, because a published version is never changed. When
  the library has its own package `sloplibc`, the recipe takes it from there in a later release, and
  the upper limit goes.
- **Since 0.1.2** the recipe asks for `slopcc@>=0.1.1` and `sloplibc`, so it works with every `slopcc`, also
  with 0.2.0 without the library.
