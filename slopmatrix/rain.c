/*
 * The rain. A stream is a head that moves down one row per step. Every character it leaves
 * behind goes dark after as many steps as the stream is long, so the stream needs no list of
 * its characters: the cells count down by themselves.
 */
#include "rain.h"

#include <stdlib.h>

enum { SHORTEST = 3, RATES = 3, CHANGE_ONE_IN = 8 };

/* xorshift64*: looks random and is fast; nothing here needs more. */
static unsigned next(struct rain *rain)
{
    rain->random ^= rain->random >> 12;
    rain->random ^= rain->random << 25;
    rain->random ^= rain->random >> 27;
    return (unsigned)((rain->random * 0x2545f4914f6cdd1dULL) >> 32);
}

int rain_resize(struct rain *rain, unsigned rows, unsigned columns)
{
    struct cell *cells = calloc((size_t)rows * columns, sizeof *cells);
    struct column *column = calloc(columns, sizeof *column);
    unsigned x;

    if (cells == NULL || column == NULL) {
        free(cells);
        free(column);
        return -1;
    }
    free(rain->cells);
    free(rain->column);
    rain->rows = rows;
    rain->columns = columns;
    rain->cells = cells;
    rain->column = column;
    for (x = 0; x < columns; x++) {
        column[x].wait = next(rain) % rows;
        column[x].rate = 1 + next(rain) % RATES;
    }
    return 0;
}

static struct cell light(struct rain *rain, unsigned left, int head)
{
    unsigned random = next(rain);
    struct cell cell = {
        .left = (uint16_t)left,
        .glyph = (uint8_t)random,
        .hue = (uint8_t)(random >> 8),
        .bold = (random >> 16) & 1,
        .head = head != 0,
    };

    return cell;
}

/* Whether a new stream starts in this step, and its length. The next one waits until this one
 * has left the first row, so two streams never touch. */
static unsigned start(struct rain *rain, struct column *column)
{
    unsigned length;

    if (column->wait > 0) {
        column->wait--;
        return 0;
    }
    length = SHORTEST + next(rain) % rain->rows;
    column->wait = length + next(rain) % rain->rows;
    return length;
}

/* The characters stay where they are; the head appears one row below. */
static void grow(struct rain *rain, unsigned x)
{
    struct cell *top = &rain->cells[x];
    unsigned length;
    unsigned y;

    for (y = rain->rows; y-- > 0;) {
        struct cell *cell = &rain->cells[(size_t)y * rain->columns + x];
        const struct cell *above = cell - rain->columns;

        cell->head = 0;
        if (cell->left > 0)
            cell->left--;
        if (y > 0 && above->head)
            *cell = light(rain, above->left, 1);
    }
    length = start(rain, &rain->column[x]);
    if (length > 0)
        *top = light(rain, length, 1);
}

/* Old style: the whole column moves down, and a new character comes in at the top. */
static void scroll(struct rain *rain, unsigned x)
{
    struct column *column = &rain->column[x];
    struct cell *top = &rain->cells[x];
    unsigned length;
    unsigned y;

    for (y = rain->rows; y-- > 1;) {
        struct cell *cell = &rain->cells[(size_t)y * rain->columns + x];

        *cell = *(cell - rain->columns);
    }
    length = start(rain, column);
    if (length > 0)
        column->emit = length;
    if (column->emit > 0) {
        *top = light(rain, 1, length > 0);
        column->emit--;
    } else {
        top->left = 0;
        top->head = 0;
    }
}

void rain_step(struct rain *rain, const struct rain_mode *mode)
{
    size_t count = (size_t)rain->rows * rain->columns;
    size_t i;
    unsigned x;

    rain->frame++;
    for (x = 0; x < rain->columns; x++) {
        if (mode->async && rain->frame % rain->column[x].rate != 0)
            continue;
        if (mode->scroll)
            scroll(rain, x);
        else
            grow(rain, x);
    }
    if (!mode->changing)
        return;
    for (i = 0; i < count; i++)
        if (rain->cells[i].left > 0 && !rain->cells[i].head &&
            next(rain) % CHANGE_ONE_IN == 0)
            rain->cells[i].glyph = (uint8_t)next(rain);
}
