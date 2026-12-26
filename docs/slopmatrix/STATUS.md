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
  [CI](https://github.com/Slopinux/slopmatrix/actions/runs/51975682180) (x86_64, KVM) on `6d14201`:
  `make check` PASS (169 checks, normal and UBSan; analyzer; second build identical),
  `make run-tests` PASS, `make release` PASS. On 2026-12-24 the recipe's commands, run on the host
  with a `slopcc` package built from `Slopinux/slopinux` at `c6769268`, gave a program that passes
  the same 169 checks. The recipe has not run in SPAM's sandbox.

## Known issues

- `-c` and `-m` are unreadable on Slopinux's own screens, whose fonts lack these characters
  ([README.md](README.md#differences-from-cmatrix)).

## Next tasks

1. The first release, 0.1.0 (an owner; [CONTRIBUTING.md](../../CONTRIBUTING.md#release)).
2. Then, in QEMU, install the package from the channel `dev` and build it from the recipe.
3. A second release, tested with an update and a rollback, and then `extra`
   ([slopmatrix-002](DECISIONS.md)).
4. Add slopmatrix to the
   [table of repositories](https://github.com/Slopinux/slopinux/blob/main/docs/DECENTRALIZATION.md#the-repository-of-each-program).
