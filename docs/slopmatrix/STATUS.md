# slopmatrix status

Only verified facts, current state only: replace outdated text, do not add a log.

## In progress

| Agent / model | Since | Task |
|---|---|---|

## State

- **State:** SYSTEM-TESTED
- **Implemented:** everything in [README.md](README.md)
- **Missing:** no release and no published package
- **Tests:** 2026-12-26, with the published SDK `sdk-2`, in
  [CI](https://github.com/Slopinux/slopmatrix/actions/runs/52020588882) (x86_64, KVM) on `905fe80`:
  `make check` PASS (352 checks, normal and UBSan; analyzer; second build identical),
  `make run-tests` PASS, `make release` PASS. The recipe's commands, run on the host with the
  published `slopcc` 0.1.1, give a program that passes the same 352 checks. The recipe has not run in SPAM's sandbox.

## Known issues

- `-c` and `-m` are unreadable on Slopinux's own screens, whose fonts lack these characters
  ([README.md](README.md#differences-from-cmatrix)).
- After SIGSTOP, another full-screen program, `fg` and `q`, the prompt is in the wrong row
  ([#2](https://github.com/Slopinux/slopmatrix/issues/2)). No simple fix is known.

## Next tasks

1. The first release, 0.1.0 (an owner; [CONTRIBUTING.md](../../CONTRIBUTING.md#release)).
2. Then, in QEMU, install the package from the channel `dev` and build it from the recipe.
3. A second release, tested with an update and a rollback, and then `extra`
   ([slopmatrix-002](DECISIONS.md)).
4. Add slopmatrix to the
   [table of repositories](https://github.com/Slopinux/slopinux/blob/main/docs/DECENTRALIZATION.md#the-repository-of-each-program).
