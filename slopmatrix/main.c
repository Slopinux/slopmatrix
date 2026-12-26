/*
 * slopmatrix: falling characters in a terminal, for Slopinux. It has the options and keys that
 * the manual page of cmatrix describes, and is an implementation of its own: no code of cmatrix
 * was read or used.
 */
#include "rain.h"
#include "screen.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <time.h>
#include <unistd.h>

#define VERSION "0.1.0"

enum { SLOWEST = 10, DELAY_MS = 10 };
enum { BOLD_NONE, BOLD_RANDOM, BOLD_ALL };
enum sequence { NO_SEQUENCE, AFTER_ESC, AFTER_BRACKET, PARAMETERS, LAST };

struct options {
    struct rain_mode rain;
    int bold;
    int color;
    int rainbow;
    int lambda;
    int japanese;
    int screensaver;
    int lock;
    int delay;
    const char *message; /* NULL or printable ASCII */
    const char *tty;
};

static const struct {
    const char *name;
    char key;
} colors[] = {
    [BLACK] = {"black", ')'}, [RED] = {"red", '!'},         [GREEN] = {"green", '@'},
    [YELLOW] = {"yellow", '#'}, [BLUE] = {"blue", '$'},     [MAGENTA] = {"magenta", '%'},
    [CYAN] = {"cyan", '^'},   [WHITE] = {"white", '&'},
};
enum { COLORS = sizeof colors / sizeof colors[0] };

static volatile sig_atomic_t ended;     /* the signal to end that came, or 0 */
static volatile sig_atomic_t suspended; /* Ctrl-Z */
static volatile sig_atomic_t continued; /* it runs again after a stop */

static void on_signal(int number)
{
    if (number == SIGTSTP)
        suspended = 1;
    else if (number == SIGCONT)
        continued = 1;
    else
        ended = number;
}

static void handle(int number, void (*handler)(int))
{
    struct sigaction action;

    memset(&action, 0, sizeof action);
    action.sa_handler = handler;
    /* No SA_RESTART: a signal has to interrupt a write that the terminal blocks. */
    (void)sigaction(number, &action, NULL);
}

static void usage(FILE *stream)
{
    (void)fprintf(stream,
                  "usage: slopmatrix [-abBchkLmnorsV] [-C color] [-M message] [-t tty] [-u delay]\n"
                  "Falling characters, as on the screens in The Matrix. q ends it.\n"
                  "  -a          columns move at different speeds\n"
                  "  -b          some characters are bold\n"
                  "  -B          all characters are bold\n"
                  "  -n          no character is bold (default)\n"
                  "  -c          Japanese characters; the terminal's font must have them\n"
                  "  -C color    green (default), red, blue, white, yellow, cyan, magenta, black\n"
                  "  -r          rainbow: every character has its own color\n"
                  "  -m          every character is a lambda\n"
                  "  -k          characters change while they are visible\n"
                  "  -o          old style: the characters themselves move down\n"
                  "  -u delay    0 (fastest) to 10, default 4\n"
                  "  -s          screensaver: any key ends it\n"
                  "  -L          lock: no key ends it, only a signal from another terminal\n"
                  "  -M message  show a message in the middle\n"
                  "  -t tty      use this terminal\n"
                  "  -h, -?, --help     show this help\n"
                  "  -V, --version      show the version\n"
                  "Keys: a b B n m r and 0-9 as the options (0-9: delay), q to quit,\n"
                  "! red  @ green  # yellow  $ blue  %% magenta  ^ cyan  & white  ) black\n");
}

static int bad_usage(const char *problem, const char *value)
{
    (void)fprintf(stderr, "slopmatrix: %s %s\n", problem, value);
    usage(stderr);
    return 2;
}

/* The value of an option: the rest of its argument, or the next argument. */
static char *value_of(char *rest, int argc, char **argv, int *index)
{
    if (rest[0] != '\0')
        return rest;
    if (*index + 1 < argc)
        return argv[++*index];
    return NULL;
}

/* Returns -1 to go on, or the exit status. */
static int option_with_value(struct options *options, char option, char *value)
{
    int i;

    switch (option) {
    case 'C':
        for (i = 0; i < COLORS; i++)
            if (strcmp(value, colors[i].name) == 0) {
                options->color = i;
                return -1;
            }
        return bad_usage("unknown color", value);
    case 'u':
        if (value[0] >= '0' && value[0] <= '9' && value[1] == '\0')
            options->delay = value[0] - '0';
        else if (strcmp(value, "10") == 0)
            options->delay = SLOWEST;
        else
            return bad_usage("the delay is not 0 to 10:", value);
        return -1;
    case 'M':
        /* It could contain sequences for the terminal, and only ASCII has a known width. */
        for (i = 0; value[i] != '\0'; i++)
            if (value[i] < ' ' || value[i] > '~')
                value[i] = '?';
        options->message = value;
        return -1;
    default:
        options->tty = value;
        return -1;
    }
}

/* Returns -1 to go on, or the exit status. */
static int parse(struct options *options, int argc, char **argv)
{
    int random_bold = 0, all_bold = 0, no_bold = 0;
    int index;

    for (index = 1; index < argc; index++) {
        char *argument = argv[index];
        char name[3] = "-?";
        int i;

        if (strcmp(argument, "--help") == 0)
            argument = "-h";
        else if (strcmp(argument, "--version") == 0)
            argument = "-V";
        if (argument[0] != '-' || argument[1] == '\0' || argument[1] == '-')
            return bad_usage("unknown argument", argument);
        for (i = 1; argument[i] != '\0'; i++) {
            char option = argument[i];

            switch (option) {
            case 'a': options->rain.async = 1; break;
            case 'b': random_bold = 1; break;
            case 'B': all_bold = 1; break;
            case 'n': no_bold = 1; break;
            case 'c': options->japanese = 1; break;
            case 'r': options->rainbow = 1; break;
            case 'm': options->lambda = 1; break;
            case 'k': options->rain.changing = 1; break;
            case 'o': options->rain.scroll = 1; break;
            case 's': options->screensaver = 1; break;
            case 'L': options->lock = 1; break;
            case 'h':
            case '?':
                usage(stdout);
                return fflush(stdout) == 0 ? 0 : 1;
            case 'V':
                (void)printf("slopmatrix %s\n", VERSION);
                return fflush(stdout) == 0 ? 0 : 1;
            case 'C':
            case 'u':
            case 'M':
            case 't': {
                char *value = value_of(argument + i + 1, argc, argv, &index);
                int status;

                name[1] = option;
                if (value == NULL)
                    return bad_usage("a value is missing after", name);
                status = option_with_value(options, option, value);
                if (status >= 0)
                    return status;
                break;
            }
            default:
                return bad_usage("unknown option in", argument);
            }
            if (strchr("CuMt", option) != NULL)
                break; /* the value was the rest */
        }
    }
    /* In any order: -n overrides the other two, and -B overrides -b. */
    if (no_bold)
        options->bold = BOLD_NONE;
    else if (all_bold)
        options->bold = BOLD_ALL;
    else if (random_bold)
        options->bold = BOLD_RANDOM;
    if (options->lock && options->message == NULL)
        options->message = "Computer locked.";
    return -1;
}

/* Returns 1 to quit. */
static int press(struct options *options, char key)
{
    int i;

    if (options->lock)
        return 0;
    if (options->screensaver)
        return 1;
    if (key >= '0' && key <= '9')
        options->delay = key - '0';
    for (i = 0; i < COLORS; i++)
        if (key == colors[i].key) {
            options->color = i;
            options->rainbow = 0;
        }
    switch (key) {
    case 'a': options->rain.async = !options->rain.async; break;
    case 'b': options->bold = BOLD_RANDOM; break;
    case 'B': options->bold = BOLD_ALL; break;
    case 'n': options->bold = BOLD_NONE; break;
    case 'm': options->lambda = !options->lambda; break;
    case 'r': options->rainbow = !options->rainbow; break;
    case 'q': return 1;
    default: break;
    }
    return 0;
}

/*
 * Arrow and function keys send ESC and more characters, which are no commands. They can come in
 * several reads, so this keeps where in such a sequence the input is. Returns 1 if the key is a
 * part of one. ESC itself is not. A character after it that begins no sequence is Alt with that
 * key, and no command, if both came together; otherwise someone pressed Escape before.
 */
static int in_sequence(enum sequence *state, char key, int together)
{
    enum sequence before = *state;

    if (key == '\033') {
        *state = AFTER_ESC;
        return 0;
    }
    *state = NO_SEQUENCE;
    if (before == AFTER_ESC && key == '[')
        *state = AFTER_BRACKET;
    else if ((before == AFTER_ESC && key == 'O') || (before == AFTER_BRACKET && key == '['))
        *state = LAST; /* ESC O and, on the Linux console, ESC [ [ have one more */
    else if ((before == AFTER_BRACKET || before == PARAMETERS) && (key < '@' || key > '~'))
        *state = PARAMETERS;
    else
        return before != NO_SEQUENCE && (before != AFTER_ESC || together);
    return 1;
}

static struct look look_of(const struct options *options, const struct cell *cell)
{
    struct look look = {' ', WHITE, 0};

    if (cell->left == 0)
        return look;
    if (options->lambda)
        look.ch = 0x3bb;
    else if (options->japanese)
        look.ch = 0xff66 + cell->glyph % 56; /* half-width katakana, up to U+FF9D */
    else
        look.ch = '!' + cell->glyph % 94;
    if (options->rainbow)
        look.color = RED + cell->hue % 6;
    else if (!cell->head)
        look.color = (uint8_t)options->color;
    look.bold = options->bold == BOLD_ALL || (options->bold == BOLD_RANDOM && cell->bold);
    return look;
}

/* The rain is in every second column of the terminal. */
static void draw(struct screen *screen, const struct rain *rain, const struct options *options)
{
    unsigned middle = screen->rows / 2;
    unsigned length = options->message == NULL ? 0 : (unsigned)strlen(options->message);
    unsigned begin, row, col;

    if (length > screen->cols)
        length = screen->cols;
    begin = (screen->cols - length) / 2;
    for (row = 0; row < screen->rows; row++)
        for (col = 0; col < screen->cols; col++) {
            struct look look = {' ', WHITE, 0};

            /* The message has an empty border of one row and two columns. */
            if (length > 0 && row + 1 >= middle && row <= middle + 1 && col + 2 >= begin &&
                col < begin + length + 2) {
                if (row == middle && col >= begin && col < begin + length)
                    look.ch = (unsigned char)options->message[col - begin];
            } else if (col % 2 == 0) {
                look = look_of(options,
                               &rain->cells[(size_t)row * rain->columns + col / 2]);
            }
            screen_put(screen, row, col, look);
        }
}

static long milliseconds(void)
{
    struct timespec now = {0, 0};

    (void)clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

/* Wait for the next frame and handle the keys that are pressed until then. Returns 1 to quit. */
static int wait_frame(const struct screen *screen, struct options *options,
                      enum sequence *sequence)
{
    long end = milliseconds() + options->delay * DELAY_MS;
    long left = options->delay * DELAY_MS;

    do {
        struct pollfd input = {screen->in, POLLIN, 0};
        char keys[64];
        ssize_t count, i;
        int ready = poll(&input, 1, (int)left);

        if (ready < 0)
            return errno != EINTR;
        if (ready > 0) {
            count = read(screen->in, keys, sizeof keys);
            if (count < 0 && errno != EINTR && errno != EAGAIN)
                return 1;
            if (count == 0)
                return 1; /* the terminal is gone */
            for (i = 0; i < count; i++)
                if (!in_sequence(sequence, keys[i], i > 0) && press(options, keys[i]))
                    return 1;
        }
        left = end - milliseconds();
    } while (left > 0 && ended == 0 && !suspended && !continued);
    return 0;
}

/* Returns 0 when it was asked to end, or -1 with errno set. */
static int run(struct screen *screen, struct rain *rain, struct options *options)
{
    enum sequence sequence = NO_SEQUENCE;

    if (screen_enter(screen, options->lock) != 0)
        return ended != 0 ? 0 : -1;
    while (ended == 0) {
        int resized;

        if (suspended) {
            suspended = 0;
            screen_leave(screen, 1);
            handle(SIGTSTP, SIG_DFL);
            (void)raise(SIGTSTP); /* stops here until SIGCONT */
            handle(SIGTSTP, on_signal);
            continued = 1;
            if (ended != 0)
                break; /* it was only woken to end, and the shell has the terminal */
        }
        if (continued) {
            continued = 0;
            if (screen_enter(screen, options->lock) != 0)
                return ended != 0 ? 0 : -1;
        }
        resized = screen_resize(screen);
        if (resized < 0 ||
            (resized > 0 && rain_resize(rain, screen->rows, (screen->cols + 1) / 2) != 0)) {
            errno = ENOMEM;
            return -1;
        }
        rain_step(rain, &options->rain);
        draw(screen, rain, options);
        if (screen_flush(screen) != 0) {
            if (ended != 0)
                break;
            if (suspended)
                continue;
            errno = EIO;
            return -1;
        }
        if (wait_frame(screen, options, &sequence))
            break;
    }
    return 0;
}

int main(int argc, char **argv)
{
    static const int ending[] = {SIGHUP, SIGINT, SIGQUIT, SIGTERM};
    static struct screen screen;
    struct options options = {.color = GREEN, .delay = 4};
    struct rain rain;
    int in = 0, out = 1;
    int status = parse(&options, argc, argv);
    int problem;
    size_t i;

    if (status >= 0)
        return status;
    if (options.tty != NULL) {
        in = out = open(options.tty, O_RDWR | O_NOCTTY | O_CLOEXEC);
        if (in < 0) {
            (void)fprintf(stderr, "slopmatrix: %s: %s\n", options.tty, strerror(errno));
            return 1;
        }
    }
    if (screen_open(&screen, in, out, &ended, &suspended) != 0) {
        (void)fprintf(stderr, "slopmatrix: %s\n",
                      options.tty != NULL ? "this is not a terminal"
                                          : "standard input and output must be a terminal");
        return 1;
    }
    memset(&rain, 0, sizeof rain);
    if (getrandom(&rain.random, sizeof rain.random, GRND_NONBLOCK) !=
        (ssize_t)sizeof rain.random)
        rain.random = (uint64_t)milliseconds();
    rain.random |= 1; /* xorshift stays at 0 */

    for (i = 0; i < sizeof ending / sizeof ending[0]; i++)
        handle(ending[i], on_signal);
    handle(SIGTSTP, on_signal);
    handle(SIGCONT, on_signal);

    status = run(&screen, &rain, &options);
    problem = errno;
    /* What was typed before Ctrl-C or Ctrl-\ was for this program, not for the shell. */
    screen_leave(&screen, ended == SIGINT || ended == SIGQUIT);
    if (status != 0) {
        (void)fprintf(stderr, "slopmatrix: %s\n", strerror(problem));
        return 1;
    }
    if (ended != 0) {
        /* End by the signal, so that a script sees it. */
        int number = ended;

        handle(number, SIG_DFL);
        (void)raise(number);
    }
    return 0;
}
