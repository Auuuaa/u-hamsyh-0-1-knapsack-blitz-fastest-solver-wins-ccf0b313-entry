"""Exact 0/1 knapsack batch solver.

Reads the single batch file in /input and writes answers to /output.
Per case it picks, by a deterministic cost estimate, the cheapest exact
method: a Pareto-frontier merge under a work budget, DP over capacities,
DP over values, or meet-in-the-middle with Pareto-pruned subset lists.
Cases where every usable item fits are answered by a plain sum.
"""

import os
from _bisect import bisect_right
from operator import itemgetter

_BIG = 1 << 62


def cap_dp(items, cap):
    """DP over capacities: dp[x] = best value with weight at most x."""
    items.sort()
    dp = [0] * (cap + 1)
    for w, v in items:
        dp[w:] = [a if a >= b + v else b + v for a, b in zip(dp[w:], dp)]
    return dp[cap]


def val_dp(items, cap, total_value):
    """DP over exact values: dp[x] = lightest weight worth exactly x.

    Weights above the capacity are all equivalent, so cap + 1 serves as
    the unreachable sentinel.
    """
    items.sort(key=itemgetter(1), reverse=True)  # valuable first
    dp = [cap + 1] * (total_value + 1)
    dp[0] = 0
    reach = 0
    for w, v in items:
        reach += v
        lim = total_value if reach > total_value else reach
        dp[v:lim + 1] = [a if a <= b + w else b + w
                         for a, b in zip(dp[v:lim + 1], dp)]
    for value in range(total_value, -1, -1):
        if dp[value] <= cap:
            return value
    return 0


def _subsets(items, cap):
    """Pareto frontier of subset (weight, value) pairs, weight <= cap."""
    weights = [0]
    values = [0]
    for w, v in items:
        weights += [x + w for x in weights]
        values += [x + v for x in values]
    kept = []
    best = -1
    for w, v in sorted(zip(weights, values)):
        if w > cap:
            break
        if v > best:
            kept.append((w, v))
            best = v
    return kept


def mitm(items, cap):
    half = len(items) // 2
    left = _subsets(items[:half], cap)
    right = _subsets(items[half:], cap)
    if len(left) > len(right):
        left, right = right, left
    r_weights = [w for w, _ in right]
    r_values = [v for _, v in right]
    best = 0
    for w, v in left:
        cand = v + r_values[bisect_right(r_weights, cap - w) - 1]
        if cand > best:
            best = cand
    return best


def frontier(items, cap, budget):
    """Pareto-frontier merge, heaviest items first.

    Returns the exact answer, or None if the projected merge work
    exceeds budget (the caller then falls back to a DP / MITM method).
    The projection charges the current frontier size for every item
    still to come, so a frontier that is growing too fast is abandoned
    early, after only a fraction of the budget has been spent.
    """
    front = [(0, 0)]
    spent = 0
    remaining = len(items)
    for w, v in items:
        shifted = [(x + w, y + v) for x, y in front if x + w <= cap]
        merged = sorted(front + shifted)
        spent += len(merged)
        front = []
        best = -1
        for x, y in merged:
            if y > best:
                front.append((x, y))
                best = y
        remaining -= 1
        if remaining and spent + 2 * len(front) * remaining > budget:
            return None
    return front[-1][1]


def _group_by_weight(items, cap):
    """Keep only the top cap//w values of each weight (rest unusable)."""
    groups = {}
    for w, v in items:
        group = groups.get(w)
        if group is None:
            groups[w] = [v]
        else:
            group.append(v)
    if len(groups) * 2 > len(items):
        return items
    kept = []
    for w, values in groups.items():
        values.sort(reverse=True)
        kept.extend((w, v) for v in values[:cap // w])
    return kept


def _group_by_value(items, cap):
    """Keep only the lightest items of each value that could ever fit."""
    groups = {}
    for w, v in items:
        group = groups.get(v)
        if group is None:
            groups[v] = [w]
        else:
            group.append(w)
    if len(groups) * 2 > len(items):
        return items
    kept = []
    for v, weights in groups.items():
        weights.sort()
        room = cap
        for w in weights:
            room -= w
            if room < 0:
                break
            kept.append((w, v))
    return kept


def solve_case(weights, values, cap):
    if cap <= 0 or not weights:
        return 0
    if sum(weights) <= cap:
        return sum(values)
    items = [(w, v) for w, v in zip(weights, values) if v and w <= cap]
    if not items:
        return 0
    total_weight = sum(map(itemgetter(0), items))
    total_value = sum(map(itemgetter(1), items))
    if total_weight <= cap:
        return total_value
    n = len(items)
    cap_cost = n * cap - total_weight if cap <= 3000000 else _BIG
    val_cost = (n - 1) * total_value if total_value <= 3000000 else _BIG
    mitm_cost = (1 << ((n + 1) // 2)) * 20 if n <= 34 else _BIG
    # Grouping reductions, applied only when they shrink the winning
    # method's input: repeated weights for a capacity DP, repeated
    # values for a value DP.
    grouped = True
    if cap_cost <= val_cost and cap_cost <= mitm_cost and n > 6 * (cap + 1):
        items = _group_by_weight(items, cap)
    elif val_cost <= cap_cost and val_cost <= mitm_cost and n >= 200:
        items = _group_by_value(items, cap)
    else:
        grouped = False
    if grouped:
        n = len(items)
        total_weight = sum(map(itemgetter(0), items))
        total_value = sum(map(itemgetter(1), items))
        if total_weight <= cap:
            return total_value
        cap_cost = n * cap - total_weight if cap <= 3000000 else _BIG
        val_cost = (n - 1) * total_value if total_value <= 3000000 else _BIG
        mitm_cost = (1 << ((n + 1) // 2)) * 20 if n <= 34 else _BIG
    # A frontier merge costs roughly three DP cells per merged pair, so
    # it is worth trying under a budget of a third of the best DP/MITM
    # estimate; it wins outright on most random shapes.
    items.sort(reverse=True)
    best_cost = min(cap_cost, val_cost, mitm_cost)
    if best_cost < _BIG:
        # Against a meet-in-the-middle fallback the frontier either wins
        # by a wide margin or explodes, so give it a tighter budget.
        budget = best_cost // 6 if mitm_cost == best_cost else best_cost // 3
        answer = frontier(items, cap, budget)
        if answer is not None:
            return answer
    if mitm_cost <= cap_cost and mitm_cost <= val_cost:
        return mitm(items, cap)
    if cap_cost <= val_cost:
        if cap_cost >= _BIG:
            return frontier(items, cap, _BIG)
        return cap_dp(items, cap)
    if val_cost >= _BIG:
        return frontier(items, cap, _BIG)
    return val_dp(items, cap, total_value)


def solve_bytes(data):
    nums = list(map(int, data.split()))
    if not nums:
        return ""
    out = []
    append = out.append
    pos = 1
    for _ in range(nums[0]):
        n = nums[pos]
        cap = nums[pos + 1]
        pos += 2
        end = pos + n + n
        append(str(solve_case(nums[pos:end:2], nums[pos + 1:end:2], cap)))
        pos = end
    return "\n".join(out) + "\n" if out else ""


def main():
    name = os.listdir("/input")[0]
    with open("/input/" + name, "rb") as handle:
        data = handle.read()
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    with open("/output/" + out_name, "wb") as handle:
        handle.write(solve_bytes(data).encode())


if __name__ == "__main__":
    main()
