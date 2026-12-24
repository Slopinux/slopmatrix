# Boot test of slopmatrix: the SDK's test image runs it as root in a booted Slopinux (D-240).
# It runs on the kernel's own text console, and /dev/vcs1 says what is on that screen.
set -eu

fail() {
    echo "boot.sl: $*"
    exit 1
}

slopmatrix --version

# A service has no terminal as its standard input.
status=0
output=$(slopmatrix 2>&1 </dev/null) || status=$?
[ "$status" -eq 1 ] || fail "without a terminal the status is $status, not 1"
case "$output" in
    *"must be a terminal"*) ;;
    *) fail "without a terminal it says: $output" ;;
esac

# Without the text of the boot, which comes back afterwards if the kernel's console has an
# alternate screen.
printf '\033[2J' >/dev/tty1
slopmatrix -t /dev/tty1 -u 1 -M "Wake up, Neo" &
pid=$!
sleep 3
kill -0 "$pid" || fail "it did not stay on the console"
grep -q "Wake up, Neo" /dev/vcs1 || fail "the message is not on the console"
# There is a space beside every falling character, so each counts as a word.
count=$(wc -w </dev/vcs1)
[ "$count" -gt 100 ] || fail "only $count characters are on the console"

kill -TERM "$pid"
status=0
wait "$pid" || status=$?
[ "$status" -eq 143 ] || fail "SIGTERM gives status $status, not 143"
count=$(wc -w </dev/vcs1)
[ "$count" -eq 0 ] || fail "$count words are left on the console"
