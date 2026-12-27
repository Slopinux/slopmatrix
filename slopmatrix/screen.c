#include "screen.h"

#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

/* A serial line has no size (0 by 0). The other end is taken for a classic terminal. */
enum { DEFAULT_ROWS = 24, DEFAULT_COLS = 80, MOST = 1000 };
/* TCFLSH, TCIFLUSH and TCOFLUSH of ioctl_tty(2), which sloplibc does not have. */
enum { DROP = 0x540b, DROP_INPUT = 0, DROP_OUTPUT = 1 };

static const struct look blank = {' ', WHITE, 0};

/* The alternate screen, where there is one, brings back what was shown before. To switch it on
 * twice is wrong: some terminals, as Vim's, then save the cursor and its colour a second time, over
 * those of the shell. */
#define ALTERNATE_ON "\033[?1049h"
#define ALTERNATE_OFF "\033[?1049l"
#define RESTORE "\033[0m\033[2J\033[H\033[?25h" ALTERNATE_OFF
/* Without clearing: for when the normal screen may be the one that is shown. */
#define RESTORE_ONLY "\033[0m\033[?25h" ALTERNATE_OFF
/* More than what a pseudo-terminal (20 KB, measured) or a serial line (4 KB) keeps waiting: when
 * this much was sent, the beginning has arrived. */
enum { MOST_WAITING = 32768 };

long milliseconds(void)
{
    struct timespec now = {0, 0};

    (void)clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

int screen_open(struct screen *screen, int in, int out, const volatile sig_atomic_t *stop,
                const volatile sig_atomic_t *pause)
{
    memset(screen, 0, sizeof *screen);
    screen->in = in;
    screen->out = out;
    screen->stop = stop;
    screen->pause = pause;
    if (!isatty(out))
        return -1;
    return tcgetattr(in, &screen->before);
}

int screen_flush(struct screen *screen)
{
    size_t done = 0;

    while (!screen->failed && done < screen->used) {
        ssize_t count;

        /* Before every write: the terminal may take nothing, and nothing would end the write if
         * the signal came before it. During a write, the signal makes it return. */
        if (*screen->stop != 0 || *screen->pause != 0) {
            screen->failed = 1;
            break;
        }
        count = write(screen->out, screen->buffer + done, screen->used - done);
        if (count >= 0) {
            done += (size_t)count;
            screen->sent += (size_t)count;
        } else if (errno == EAGAIN) {
            /* Another program made the terminal non-blocking. */
            struct pollfd wait = {screen->out, POLLOUT, 0};

            (void)poll(&wait, 1, -1);
        } else if (errno != EINTR) {
            screen->failed = 1;
        }
    }
    screen->used = 0;
    return screen->failed ? -1 : 0;
}

static void send(struct screen *screen, const char *text, size_t length)
{
    if (length > sizeof screen->buffer - screen->used)
        (void)screen_flush(screen);
    memcpy(screen->buffer + screen->used, text, length);
    screen->used += length;
}

static void send_text(struct screen *screen, const char *text)
{
    send(screen, text, strlen(text));
}

static void forget(struct screen *screen)
{
    size_t count = (size_t)screen->rows * screen->cols;
    size_t i;

    for (i = 0; i < count; i++)
        screen->shown[i] = blank;
    screen->row = screen->rows;
    screen->pen.ch = 0;
    send_text(screen, "\033[0m\033[2J");
}

int screen_enter(struct screen *screen, int lock)
{
    /* Still on if the program was stopped by a signal that it cannot handle. */
    int alternate = screen->entered && (screen->alternate || screen->sent > 0);
    const char *text = alternate ? ALTERNATE_OFF ALTERNATE_ON : ALTERNATE_ON;
    struct termios raw = screen->before;

    raw.c_iflag &= ~(tcflag_t)(IXON | ISTRIP);
    raw.c_lflag &= ~(tcflag_t)(ICANON | ECHO | IEXTEN);
    /* Otherwise the kernel drops what waits when Ctrl-C or Ctrl-Z is typed, and leave_output could
     * not know that the switch to the alternate screen may be lost. It would drop the typed keys
     * too: screen_leave does that. */
    raw.c_lflag |= NOFLSH;
    if (lock)
        raw.c_lflag &= ~(tcflag_t)ISIG;
    raw.c_cc[VMIN] = 1;
    raw.c_cc[VTIME] = 0;
    /* If another job has the terminal, this stops the program until it is in the foreground, or
     * until a signal ends it. TCSADRAIN: what was written before is then out of the way of
     * screen_leave, which may drop what waits. */
    while (tcsetattr(screen->in, TCSADRAIN, &raw) != 0)
        if (errno != EINTR || *screen->stop != 0)
            return -1;
    screen->entered = 1;
    screen->alternate = alternate;
    screen->sent = 0;
    screen->switching = strlen(text);
    screen->failed = 0;
    screen->used = 0;
    send_text(screen, text);
    send_text(screen, "\033[?25l");
    forget(screen);
    return 0;
}

/* Whether another job of the shell has the terminal. Not if it is not the one that controls this
 * program's jobs, as with -t: then there is no foreground group to ask for. */
static int in_background(int terminal)
{
    pid_t group = tcgetpgrp(terminal);

    return group >= 0 && group != getpgrp();
}

/* Whether the terminal takes output before `end`. A signal does not put that off: Ctrl-C may be
 * held down. */
static int takes_output(int out, long end)
{
    struct pollfd wait = {out, POLLOUT, 0};
    long left;
    int ready;

    do {
        left = end - milliseconds();
        ready = poll(&wait, 1, left > 0 ? (int)left : 0);
    } while (ready < 0 && errno == EINTR && left > 0);
    return ready > 0;
}

/* Send this, but do not wait long: a terminal that takes nothing must not keep the program from
 * ending. */
static void send_last(int out, const char *text)
{
    long end = milliseconds() + 2000;
    size_t left = strlen(text);

    while (left > 0 && takes_output(out, end)) {
        ssize_t count = write(out, text, left);

        if (count > 0) {
            text += count;
            left -= (size_t)count;
        } else if (count < 0 && errno != EINTR && errno != EAGAIN) {
            return;
        }
    }
}

/* Give back what the terminal shows. */
static void leave_output(const struct screen *screen)
{
    /* Whether it is unknown if the alternate screen is on. */
    int unknown = screen->sent < screen->switching;

    if (screen->sent == 0 && !screen->alternate)
        return; /* it still shows what it did before */
    if (in_background(screen->out)) {
        /* Another job writes there, so clear and drop nothing. */
        send_last(screen->out, RESTORE_ONLY);
        return;
    }
    /* What waits could keep the terminal from being ready for a long time, so it is dropped. But
     * not at once: after a short pause nothing has to be lost. */
    if (!takes_output(screen->out, milliseconds() + 500)) {
        (void)ioctl_int(screen->out, DROP, DROP_OUTPUT);
        unknown |= screen->sent < MOST_WAITING;
    }
    /* To switch to the alternate screen first, so that this is the one that is cleared, would be
     * wrong if it is on already. */
    send_last(screen->out, unknown ? RESTORE_ONLY : RESTORE);
}

void screen_leave(struct screen *screen, int drop_keys)
{
    struct sigaction ignore, before;

    if (!screen->entered)
        return;
    screen->entered = 0;
    /* In the background even the little that is done there would stop the program. */
    memset(&ignore, 0, sizeof ignore);
    ignore.sa_handler = SIG_IGN;
    (void)sigaction(SIGTTOU, &ignore, &before);
    /* First, so that what is typed from now on is kept. */
    if (drop_keys && !in_background(screen->in))
        (void)ioctl_int(screen->in, DROP, DROP_INPUT);
    leave_output(screen);
    /* Not TCSAFLUSH, which waits for a terminal that takes nothing. */
    if (!in_background(screen->in))
        while (tcsetattr(screen->in, TCSANOW, &screen->before) != 0 && errno == EINTR)
            ;
    (void)sigaction(SIGTTOU, &before, NULL);
}

static unsigned limit(unsigned value, unsigned otherwise)
{
    if (value == 0)
        return otherwise;
    return value < MOST ? value : MOST;
}

int screen_resize(struct screen *screen)
{
    struct winsize size = {0, 0, 0, 0};
    struct look *shown;
    unsigned rows, cols;

    (void)ioctl(screen->out, TIOCGWINSZ, &size);
    rows = limit(size.ws_row, DEFAULT_ROWS);
    cols = limit(size.ws_col, DEFAULT_COLS);
    if (rows == screen->rows && cols == screen->cols)
        return 0;
    shown = calloc((size_t)rows * cols, sizeof *shown);
    if (shown == NULL)
        return -1;
    free(screen->shown);
    screen->shown = shown;
    screen->rows = rows;
    screen->cols = cols;
    forget(screen);
    return 1;
}

static size_t utf8(uint32_t ch, char *out)
{
    if (ch < 0x80) {
        out[0] = (char)ch;
        return 1;
    }
    if (ch < 0x800) {
        out[0] = (char)(0xc0 | (ch >> 6));
        out[1] = (char)(0x80 | (ch & 63));
        return 2;
    }
    out[0] = (char)(0xe0 | (ch >> 12));
    out[1] = (char)(0x80 | ((ch >> 6) & 63));
    out[2] = (char)(0x80 | (ch & 63));
    return 3;
}

void screen_put(struct screen *screen, unsigned row, unsigned col, struct look look)
{
    struct look *shown = &screen->shown[(size_t)row * screen->cols + col];
    char text[32] = "";

    if (look.ch == ' ')
        look = blank;
    if (look.ch == shown->ch && look.color == shown->color && look.bold == shown->bold)
        return;
    *shown = look;
    if (row != screen->row || col != screen->col)
        send(screen, text,
             (size_t)snprintf(text, sizeof text, "\033[%u;%uH", row + 1, col + 1));
    /* A space looks the same in every colour. */
    if (look.ch != ' ' && (screen->pen.ch == 0 || look.color != screen->pen.color ||
                           look.bold != screen->pen.bold)) {
        send(screen, text, (size_t)snprintf(text, sizeof text, "\033[0;%s3%um",
                                            look.bold ? "1;" : "", look.color));
        screen->pen = look;
    }
    send(screen, text, utf8(look.ch, text));
    screen->row = row;
    screen->col = col + 1;
    /* Behind the last column terminals differ in where the cursor is. */
    if (screen->col == screen->cols)
        screen->row = screen->rows;
}
