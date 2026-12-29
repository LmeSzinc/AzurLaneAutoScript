from dataclasses import dataclass
from typing import (FrozenSet, Generic, List, Mapping, Optional,
                    Sequence, Tuple, TypeVar)

Order = str
T = TypeVar("T")

# 6 surface fleets (3 Main Fleet + 3 Vanguard Fleet ships each) and 2 submarine fleets (3 each).
# Include 1 NPC and the first OTHER ship to keep the last possible break inside DP.
DEFAULT_PREFIX_LENGTH = 1 + 6 * (3 + 3) + 2 * 3 + 1


@dataclass(frozen=True)
class OrderPrior:
    """Break index i lies between positions i and i + 1.

    Required boundaries always consume one break and impose no ordering.
    Allowed boundaries restrict where order violations may consume a break;
    None allows them anywhere. Required boundaries take precedence.
    """
    required_breaks: FrozenSet[int] = frozenset()
    allowed_breaks: Optional[FrozenSet[int]] = None


@dataclass
class SegmentedOrderResult(Generic[T]):
    feasible: bool
    min_breaks: Optional[int]
    feasible_values: List[Tuple[T, ...]]


def _validate_constraints(size: int, order: Order, max_breaks: int,
                          prior: Optional[OrderPrior]) -> None:
    if order not in ("asc", "desc"):
        raise ValueError(f"Unknown order: {order}")
    if max_breaks < 0:
        raise ValueError("max_breaks must be non-negative")
    if prior is not None:
        indices = prior.required_breaks | (prior.allowed_breaks or frozenset())
        if any(index < 0 or index >= size - 1 for index in indices):
            raise ValueError("Break indices must lie between adjacent values")


def _ordered(left: T, right: T, order: Order) -> bool:
    return left >= right if order == "desc" else left <= right


def _transition_cost(left: T, right: T, index: int, order: Order,
                     prior: Optional[OrderPrior]) -> Optional[int]:
    if prior is not None and index in prior.required_breaks:
        return 1
    if _ordered(left, right, order):
        return 0
    if (prior is not None and prior.allowed_breaks is not None
            and index not in prior.allowed_breaks):
        return None
    return 1


def _resolve_prefix_order(
    candidates: Sequence[Sequence[T]],
    order: Order,
    max_breaks: int,
    prior: Optional[OrderPrior] = None,
) -> SegmentedOrderResult[T]:
    """Find candidates occurring in any globally valid segmented sequence.

    min_breaks is the minimum required cost, even if it exceeds max_breaks;
    None means no assignment satisfies the hard constraints. An infeasible
    result has empty candidate tuples at every position.
    """
    values = [tuple(item) for item in candidates]
    size = len(values)
    _validate_constraints(size, order, max_breaks, prior)
    if not size:
        return SegmentedOrderResult(True, 0, [])
    if any(not item for item in values):
        return SegmentedOrderResult(False, None, [tuple() for _ in values])

    inf = size + 1
    forward = [[inf] * len(item) for item in values]
    forward[0] = [0] * len(values[0])
    for index in range(1, size):
        for current_index, current in enumerate(values[index]):
            for previous_index, previous in enumerate(values[index - 1]):
                previous_cost = forward[index - 1][previous_index]
                if previous_cost >= inf:
                    continue
                cost = _transition_cost(previous, current, index - 1, order, prior)
                if cost is not None:
                    forward[index][current_index] = min(
                        forward[index][current_index], previous_cost + cost,
                    )

    min_breaks = min(forward[-1])
    if min_breaks >= inf or min_breaks > max_breaks:
        return SegmentedOrderResult(
            False, None if min_breaks >= inf else min_breaks,
            [tuple() for _ in values],
        )

    backward = [[inf] * len(item) for item in values]
    backward[-1] = [0] * len(values[-1])
    for index in range(size - 2, -1, -1):
        for current_index, current in enumerate(values[index]):
            for next_index, next_value in enumerate(values[index + 1]):
                next_cost = backward[index + 1][next_index]
                if next_cost >= inf:
                    continue
                cost = _transition_cost(current, next_value, index, order, prior)
                if cost is not None:
                    backward[index][current_index] = min(
                        backward[index][current_index], cost + next_cost,
                    )

    feasible_values = [
        tuple(value for j, value in enumerate(item)
              if forward[i][j] < inf and backward[i][j] < inf
              and forward[i][j] + backward[i][j] <= max_breaks)
        for i, item in enumerate(values)
    ]
    return SegmentedOrderResult(True, min_breaks, feasible_values)


def _prefix_prior(size: int, prefix_length: int,
                  prior: Optional[OrderPrior]) -> OrderPrior:
    if not isinstance(prefix_length, int) or isinstance(prefix_length, bool) or prefix_length < 1:
        raise ValueError("prefix_length must be a positive integer")
    allowed = frozenset(range(max(0, min(size, prefix_length) - 1)))
    required = prior.required_breaks if prior is not None else frozenset()
    if not required <= allowed:
        raise ValueError("Required breaks must lie inside the segmented prefix")
    if prior is not None and prior.allowed_breaks is not None:
        allowed &= prior.allowed_breaks
    return OrderPrior(required_breaks=required, allowed_breaks=allowed)


def resolve_segmented_order(
    candidates: Sequence[Sequence[T]],
    order: Order,
    max_breaks: int,
    prior: Optional[OrderPrior] = None,
    prefix_length: int = DEFAULT_PREFIX_LENGTH,
) -> SegmentedOrderResult[T]:
    """Use DP only inside the prefix; propagate monotonic constraints after it.

    The last prefix element is shared with the monotonic suffix. First the
    suffix constrains this anchor, then DP constrains it, then those constraints
    propagate back through the suffix. No break is allowed outside the prefix.
    Complexity is O(prefix_length * k**2 + n * k).

    Retain candidates from all assignments within max_breaks, as before.
    Infeasible inputs return empty tuples throughout. min_breaks is the minimum
    cost when hard constraints are satisfiable, even if above max_breaks.
    """
    values = [tuple(item) for item in candidates]
    size = len(values)
    _validate_constraints(size, order, max_breaks, prior)
    prior = _prefix_prior(size, prefix_length, prior)
    if size <= prefix_length:
        return _resolve_prefix_order(values, order, max_breaks, prior)

    anchor = prefix_length - 1
    suffix = resolve_monotonic_order(values[anchor:], order)
    if not suffix.feasible:
        return SegmentedOrderResult(False, None, [tuple() for _ in values])

    prefix = _resolve_prefix_order(
        values[:anchor] + [suffix.feasible_values[0]],
        order, max_breaks, prior,
    )
    if not prefix.feasible:
        return SegmentedOrderResult(False, prefix.min_breaks, [tuple() for _ in values])

    suffix = resolve_monotonic_order(
        [prefix.feasible_values[-1]] + suffix.feasible_values[1:], order,
    )
    return SegmentedOrderResult(
        True, prefix.min_breaks,
        prefix.feasible_values[:-1] + suffix.feasible_values,
    )


def build_candidates(
    values: Sequence[T],
    candidate_map: Mapping[T, Sequence[T]],
) -> List[Tuple[T, ...]]:
    """Expand hashable observations using complete candidate sets.

    Unmapped values retain themselves. Include the observed value explicitly
    in a mapping entry when it should remain a candidate. Empty entries mean
    the observation has no admissible interpretation.
    """
    return [
        tuple(dict.fromkeys(candidate_map.get(value, (value,))))
        for value in values
    ]


def _infer_equal_bounds(candidates: Sequence[Sequence[T]]) -> List[Tuple[T, ...]]:
    """Equal singleton anchors determine every value between them.

    Call only within a segment where no break is allowed. Empty candidate
    sets remain hard failures and cannot be repaired by inference.
    """
    values = [tuple(item) for item in candidates]
    anchors = {}
    for right, item in enumerate(values):
        if not item:
            anchors.clear()
            continue
        if len(item) != 1:
            continue
        value = item[0]
        left = anchors.get(value)
        if left is not None and values[left] == (value,):
            for index in range(left + 1, right):
                values[index] = (value,)
        anchors[value] = right
    return values


def resolve_monotonic_order(
    candidates: Sequence[Sequence[T]],
    order: Order,
) -> SegmentedOrderResult[T]:
    """Infer equal-bounded gaps, then propagate reachable extrema.

    Candidates must have a total ordering. With no permitted breaks, an
    infeasible segment has min_breaks=None and empty candidate tuples.
    """
    _validate_constraints(len(candidates), order, 0, None)
    values = _infer_equal_bounds(candidates)
    forward = []
    for item in values:
        if forward:
            bound = max(forward[-1]) if order == "desc" else min(forward[-1])
            item = tuple(value for value in item if _ordered(bound, value, order))
        if not item:
            return SegmentedOrderResult(False, None, [tuple() for _ in values])
        forward.append(item)

    for index in range(len(forward) - 2, -1, -1):
        following = forward[index + 1]
        bound = min(following) if order == "desc" else max(following)
        forward[index] = tuple(
            value for value in forward[index] if _ordered(value, bound, order)
        )
    return SegmentedOrderResult(True, 0, forward)


def resolve_order(
    values: Sequence[T],
    candidate_map: Mapping[T, Sequence[T]],
    order: Order,
    max_breaks: int = 0,
    prior: Optional[OrderPrior] = None,
    prefix_length: int = DEFAULT_PREFIX_LENGTH,
) -> SegmentedOrderResult[T]:
    """Resolve observations using caller-provided candidates and constraints.

    Exact boundaries are solved independently. An infeasible segment has empty
    candidate tuples, while other segments retain their results even if overall
    feasible is False. Callers may apply singleton candidates independently.
    min_breaks is the boundary count on success, otherwise None.

    Breaks are restricted to the first prefix_length elements. With unknown
    boundaries, use prefix DP and a monotonic suffix. Inputs are not mutated.
    """
    _validate_constraints(len(values), order, max_breaks, prior)
    prior = _prefix_prior(len(values), prefix_length, prior)
    candidates = build_candidates(values, candidate_map)
    required = prior.required_breaks if prior is not None else frozenset()
    exact_boundaries = (
        max_breaks == len(required)
        or (prior is not None and prior.allowed_breaks == required)
    )
    if not exact_boundaries or max_breaks < len(required):
        return resolve_segmented_order(
            candidates, order, max_breaks, prior, prefix_length,
        )

    feasible = True
    feasible_values = []
    start = 0
    stops = [index + 1 for index in sorted(required)] + [len(values)]
    for stop in stops:
        segment = resolve_monotonic_order(candidates[start:stop], order)
        feasible = feasible and segment.feasible
        feasible_values.extend(segment.feasible_values)
        start = stop

    return SegmentedOrderResult(
        feasible=feasible,
        min_breaks=len(required) if feasible else None,
        feasible_values=feasible_values,
    )
