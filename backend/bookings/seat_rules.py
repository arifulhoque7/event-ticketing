"""The lonely-seat rule as pure functions: no database, no clock."""

from collections.abc import Collection, Iterable, Sequence


def free_runs(row: Sequence[str], taken: Collection[str]) -> list[list[str]]:
    """Split a row into groups of free seats that stand next to each other."""
    runs: list[list[str]] = [[]]
    for seat in row:
        if seat in taken:
            runs.append([])
        else:
            runs[-1].append(seat)
    return [run for run in runs if run]


def new_lonely_seats(
    row: Sequence[str], taken: Collection[str], selected: Collection[str], allow_pair_split: bool
) -> list[str]:
    """Seats that this selection would leave alone. `row` is in seat order, wall to wall."""
    lonely: list[str] = []
    for run in free_runs(row, taken):
        if len(run) == 1:
            continue  # it was alone before this selection
        if len(run) == 2 and allow_pair_split:
            continue  # D2: no choice inside a pair avoids it; the caller decides when that is acceptable
        lonely += [left[0] for left in free_runs(run, selected) if len(left) == 1]
    return lonely


def single_seat_without_harm(
    rows: Iterable[Sequence[str]], taken: Collection[str], selected: Collection[str]
) -> str | None:
    """A free seat, outside the selection, that one person could book without leaving another seat alone."""
    return next(
        (
            seat
            for row in rows
            for seat in row
            if seat not in taken
            and seat not in selected
            and not new_lonely_seats(row, taken, {seat}, allow_pair_split=False)
        ),
        None,
    )


def best_together(
    rows: Sequence[Sequence[str]], taken: Collection[str], count: int, allow_pair_split: bool
) -> list[str]:
    """The first row, from the front, with `count` free seats together; in that row the group nearest the middle."""
    for row in rows:
        groups = [
            (abs(2 * start + count - len(row)), row[start : start + count])
            for start in range(len(row) - count + 1)
            if not set(row[start : start + count]) & set(taken)
            and not new_lonely_seats(row, taken, row[start : start + count], allow_pair_split)
        ]
        if groups:
            return list(min(groups)[1])
    return []
