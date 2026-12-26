#ifndef SLOPMATRIX_RAIN_H
#define SLOPMATRIX_RAIN_H

#include <stdint.h>

/*
 * The falling characters, without any terminal: a grid of cells that rain_step moves by one
 * frame. What a cell looks like (its character set, colour and weight) is decided when it is
 * drawn, so those can change while it falls.
 */

struct cell {
    uint16_t left;  /* steps until it goes dark; 0 is dark */
    uint8_t glyph;  /* a random number, which the drawing turns into a character */
    uint8_t hue;    /* a random number for rainbow mode */
    uint8_t bold;   /* 0 or 1, for random bold characters */
    uint8_t head;   /* 1 for the first character of a stream */
};

struct column {
    unsigned wait;  /* steps until the next stream starts */
    unsigned emit;  /* old style: characters of the stream that are still to come */
    unsigned rate;  /* asynchronous: it moves only in every rate-th frame */
};

struct rain {
    unsigned rows, columns;
    struct cell *cells; /* rows * columns, row by row */
    struct column *column;
    uint64_t random;
    unsigned frame;
};

struct rain_mode {
    int async;    /* columns move at different speeds */
    int scroll;   /* old style: the characters move, instead of appearing one below the other */
    int changing; /* characters change while they are visible */
};

/* Start an empty grid of the given size, at least 1 by 1, in place of the current one.
 * Returns 0, or -1 without memory; the grid is then unchanged. */
int rain_resize(struct rain *rain, unsigned rows, unsigned columns);
void rain_step(struct rain *rain, const struct rain_mode *mode);

#endif
