"""Find two differences that explain a bug no single difference explains."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from backend.models import Difference, FlipResult, Pair, PairRow, Setup
from backend.proof.flips import RunsTests, same_failure, summarize, with_value

Group = tuple[int, ...]


def shrink(size: int, holds: Callable[[list[Group]], list[bool]]) -> Group:
    """Split everything into groups and keep the smallest group for which `holds` is still true.

    This is delta debugging. `holds` must be true for all items together. It gets several groups at
    once, so they can be tested at the same time. Removing any one item from the answer breaks it.
    """
    items, parts = tuple(range(size)), 2
    while len(items) > 1:
        parts = min(parts, len(items))
        edges = [len(items) * i // parts for i in range(parts + 1)]
        groups = [items[a:b] for a, b in zip(edges, edges[1:])]
        rests = [tuple(i for i in items if i not in group) for group in groups] if parts > 2 else []
        found = next((g for g, ok in zip(groups, holds(groups)) if ok), None)
        if found is not None:
            items, parts = found, 2
            continue
        found = next((r for r, ok in zip(rests, holds(rests)) if ok), None) if rests else None
        if found is not None:
            items, parts = found, max(parts - 1, 2)
            continue
        if parts == len(items):
            break
        parts *= 2
    return items


def find_pair(runner: RunsTests, working: Setup, reporter: Setup, suspects: list[Difference],
              result: FlipResult, tell: Callable[[str], None] = lambda text: None) -> None:
    """Fill in `result.pair`, or `result.pair_note` when there is no proven pair."""
    if len(suspects) < 2:
        return
    reference = result.reporter_runs[0]
    tell("No single switch. Testing groups of differences")

    def change(setup: Setup, group: Group, side: str) -> Setup:
        for index in group:
            setup = with_value(setup, suspects[index], getattr(suspects[index], side))
        return setup

    def tester(base: Setup, side: str, wanted: str) -> Callable[[list[Group]], list[bool]]:
        known: dict[Group, bool] = {}

        def check(group: Group) -> bool:
            runs = runner.repeat(change(base, group, side), 1)
            # A group that cannot be installed proves nothing, so it does not count.
            return same_failure(runs, reference) if wanted == "FAIL" else summarize(runs) == wanted

        def holds(groups: list[Group]) -> list[bool]:
            new = [group for group in groups if group not in known]
            with ThreadPoolExecutor(3) as pool:
                for group, answer in zip(new, pool.map(check, new)):
                    known[group] = answer
                    names = ", ".join(suspects[index].name for index in group)
                    action = "Added" if side == "reporter" else "Removed"
                    tell(f"{action} {names}: {wanted if answer else 'not ' + wanted}")
            return [known[group] for group in groups]
        return holds

    # Which differences, added to the working setup, are enough to cause the bug?
    group = shrink(len(suspects), tester(working, "reporter", "FAIL"))
    kind = "together"
    if len(group) == 1:
        # One is enough, but removing it did not help, so something else causes the bug as well.
        # Which differences must all be removed from the reporter's setup to stop it?
        group = shrink(len(suspects), tester(reporter, "working", "PASS"))
        kind = "either"
    if len(group) != 2:
        result.pair_note = (f"The bug needs {len(group)} differences together: "
                            f"{', '.join(suspects[i].name for i in group)}. FlipPoint proves at most two."
                            if len(group) > 2 else "The groups gave no clear pair.")
        return

    # The search used single runs. The proof uses three new runs for each line.
    first, second = group
    table = [PairRow(first_on=False, second_on=False, runs=result.working_runs)]
    for on in ((first,), (second,), (first, second)):
        table.append(PairRow(first_on=first in on, second_on=second in on,
                             runs=runner.repeat(change(working, on, "reporter"), 3)))
    removed = runner.repeat(change(reporter, group, "working"), 3)
    fails = [same_failure(row.runs, reference) for row in table]
    passes = [summarize(row.runs) == "PASS" for row in table]
    alone = passes if kind == "together" else fails
    if passes[0] and alone[1] and alone[2] and fails[3] and summarize(removed) == "PASS":
        result.pair = Pair(first=suspects[first], second=suspects[second], kind=kind,
                           table=table, removed=removed)
        tell(f"Pair proven: {suspects[first].name} and {suspects[second].name}")
    else:
        result.pair_note = (f"{suspects[first].name} and {suspects[second].name} look related, "
                            "but three repeats of each combination did not prove it.")
