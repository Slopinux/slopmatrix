# slopmatrix status

Only verified facts, current state only: replace outdated text, do not add a log.

## In progress

| Agent / model | Since | Task |
|---|---|---|

## State

- **State:** SYSTEM-TESTED
- **Implemented:** everything in [README.md](README.md)
- **Published:** 0.1.1 in the channel `dev` since 2026-12-28, also as a recipe. An ordinary user updated 0.1.0 to
  it in QEMU and built it from the recipe.
- **Tests:** 2026-12-26, with the published SDK `sdk-2`, in
  [CI](https://github.com/Slopinux/slopmatrix/actions/runs/52020588882) (x86_64, KVM) on `905fe80`:
  `make check` PASS (352 checks, normal and UBSan; analyzer; second build identical),
  `make run-tests` PASS, `make release` PASS. The recipe's commands, run on the host with the
  published `slopcc` 0.1.1, give a program that passes the same 352 checks.
- 0.1.1: 2026-12-28, locally on x86_64 with KVM and the published SDK `sdk-3`: the
  same three targets PASS, now with 466 checks. In QEMU its recipe was built in SPAM's sandbox with
  `slopcc` 0.1.2 from `dev`, the published 0.1.0 was updated to it and rolled back, and
  `tests/slopmatrix/boot.sl` passed with the program from the recipe.

## Known issues

- `-c` and `-m` are unreadable on Slopinux's own screens, whose fonts lack these characters
  ([README.md](README.md#differences-from-cmatrix)).
- After SIGSTOP, another full-screen program, `fg` and `q`, the prompt is in the wrong row
  ([#2](https://github.com/Slopinux/slopmatrix/issues/2)). No simple fix is known.

## Next tasks

1. The release 0.1.2. Its recipe takes the C library from the package `sloplibc`, and it is made with
   SDK 5 ([D-288](https://github.com/Slopinux/slopinux/blob/main/docs/DECISIONS.md)). An owner sets the tag, signs the package and
   publishes it in `dev`, which has 0.1.1.
2. Then `extra` ([slopmatrix-002](DECISIONS.md)). `slopcc`, which the recipe needs, is in `core`.
