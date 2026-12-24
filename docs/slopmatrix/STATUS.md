# slopmatrix status

Only verified facts, current state only: replace outdated text, do not add a log.

## In progress

| Agent / model | Since | Task |
|---|---|---|

## State

- **State:** SYSTEM-TESTED
- **Implemented:** everything in [README.md](README.md)
- **Missing:** no release and no published package
- **Tests:** 2026-12-24, in the project's Arch container on an arm64 Mac (Rosetta, QEMU without
  KVM), with an SDK built from `Slopinux/slopinux` at `c6769268`: `make check` PASS (169 checks,
  normal and UBSan; analyzer; second build identical), `make run-tests` PASS, `make release` PASS.
  The recipe's commands, run on the host with the `slopcc` package built from the same commit, give
  a program that passes the same 169 checks. The recipe has not run in SPAM's sandbox.

## Known issues

- CI fails until the SDK `sdk-2` is published: `sdk.lock` names its address with the SHA-256 of
  the archive that was built locally.
- `-c` and `-m` are unreadable on Slopinux's own screens, whose fonts lack these characters
  ([README.md](README.md#differences-from-cmatrix)).

## Next tasks

1. When `sdk-2` is published: put its SHA-256 into `sdk.lock` and a commit on `main` of
   `Slopinux/slopinux` into `.github/workflows/ci.yml`, and let CI pass.
2. Add slopmatrix to the
   [table of repositories](https://github.com/Slopinux/slopinux/blob/main/docs/DECENTRALIZATION.md#the-repository-of-each-program).
3. The first release, 0.1.0 (an owner; [CONTRIBUTING.md](../../CONTRIBUTING.md#release)).
