"""The Ludo board: colours, the shared track, safe squares and home lanes.

A token's position is one number, its progress along its own colour's path:

    -1        in the starting yard
     0        its starting square
     1 - 50   the rest of its lap of the shared track
    51 - 55   its private home lane
    56        home (finished)

The shared track has 52 squares numbered clockwise from red's starting square.
Colours are listed clockwise from the top-left yard, 13 squares apart, so green
at progress 0 stands on square 13. A token stops one square short of a full lap
(progress 50) and turns into its home lane.

`cell` maps progress to the 15 x 15 drawing. The frontend keeps the same mapping
in src/lib/games/ludoBoard.js; tests on both sides check the same fixed points.
"""
COLOURS = ("red", "green", "blue", "yellow")
TOKENS = 4
TRACK_SQUARES = 52
YARD, START, LAST_ON_TRACK, HOME = -1, 0, 50, 56
# The four coloured starting squares and the four starred squares.
SAFE_SQUARES = frozenset({0, 8, 13, 21, 26, 34, 39, 47})

# A quarter of the track from red's start; the others are rotations of it.
_QUARTER = ((6, 1), (6, 2), (6, 3), (6, 4), (6, 5), (5, 6), (4, 6), (3, 6), (2, 6), (1, 6), (0, 6), (0, 7), (0, 8))


def _rotate(cell: tuple[int, int], turns: int) -> tuple[int, int]:
    row, col = cell
    for _ in range(turns):
        row, col = col, 14 - row
    return row, col


TRACK_CELLS = tuple(_rotate(cell, turns) for turns in range(4) for cell in _QUARTER)


def seat_colours(colour: str, seats: int) -> tuple[str, ...]:
    """Colours in clockwise turn order from the user's. Two players sit opposite each other."""
    first, step = COLOURS.index(colour), 2 if seats == 2 else 1
    return tuple(COLOURS[(first + step * seat) % len(COLOURS)] for seat in range(seats))


def square(colour: str, progress: int) -> int | None:
    """The shared-track square, or None in the yard, the home lane and home."""
    if not START <= progress <= LAST_ON_TRACK:
        return None
    return (COLOURS.index(colour) * 13 + progress) % TRACK_SQUARES


def is_safe(colour: str, progress: int) -> bool:
    """Whether a token here can't be captured."""
    on_track = square(colour, progress)
    return on_track is None or on_track in SAFE_SQUARES


def cell(colour: str, progress: int) -> tuple[int, int]:
    """Row and column on the 15 x 15 board for progress 0 to 56."""
    on_track = square(colour, progress)
    if on_track is not None:
        return TRACK_CELLS[on_track]
    if not LAST_ON_TRACK < progress <= HOME:
        raise ValueError("Tokens in the yard have no square.")
    return _rotate((7, progress - LAST_ON_TRACK), COLOURS.index(colour))
