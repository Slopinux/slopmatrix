#ifndef SLOPMATRIX_SCREEN_H
#define SLOPMATRIX_SCREEN_H

#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <termios.h>

/*
 * The terminal: raw input, and output that sends only what changed since the last frame. It
 * uses few ECMA-48 sequences, all of which the Linux console and slopgfx's terminal know.
 */

enum { BLACK, RED, GREEN, YELLOW, BLUE, MAGENTA, CYAN, WHITE };

struct look {
    uint32_t ch; /* a Unicode character that is one column wide */
    uint8_t color;
    uint8_t bold;
};

struct screen {
    int in, out;
    unsigned rows, cols;
    struct look *shown;    /* what the terminal shows, rows * cols */
    struct termios before; /* how the terminal was */
    const volatile sig_atomic_t *stop;  /* not 0: the program ends */
    const volatile sig_atomic_t *pause; /* not 0: it gives the terminal back for some time */
    int entered;           /* between screen_enter and screen_leave */
    int alternate;         /* the alternate screen was already on at screen_enter */
    size_t sent;           /* bytes written since screen_enter */
    size_t switching;      /* how many of these it takes to switch to the alternate screen */
    int failed;            /* a write failed, or was given up because of stop or pause */
    unsigned row, col;     /* where the terminal's cursor is; row == rows if unknown */
    struct look pen;       /* the colour and weight that are set; ch == 0 if unknown */
    size_t used;
    char buffer[4096];
};

/* The time since some moment, for measuring. */
long milliseconds(void);
/* Read the terminal's attributes. Returns 0, or -1 with errno set if it is none. */
int screen_open(struct screen *screen, int in, int out, const volatile sig_atomic_t *stop,
                const volatile sig_atomic_t *pause);
/* Take the terminal over, with an empty screen. Also after something else has used it.
 * With lock, the keys that send signals do not. Returns 0, or -1 with errno set, also if a signal
 * that ends the program came first: the terminal is then unchanged. */
int screen_enter(struct screen *screen, int lock);
/* Give the terminal back as it was, unless that was done. If another job has it now, only what
 * that job needs: the cursor and the normal screen. With drop_keys, what was typed and not read is
 * dropped, as the kernel does by default for the keys that send signals. */
void screen_leave(struct screen *screen, int drop_keys);
/* Take the terminal's size. Returns 1 if it changed: the screen is then empty. 0 if not,
 * -1 without memory. */
int screen_resize(struct screen *screen);
void screen_put(struct screen *screen, unsigned row, unsigned col, struct look look);
/* Send everything that was put. Returns 0, or -1 if a write failed or was given up since
 * screen_enter. */
int screen_flush(struct screen *screen);

#endif
