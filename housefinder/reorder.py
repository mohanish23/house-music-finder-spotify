"""Re-sort a set for smooth key/BPM mixing while keeping an energy build.

Keeps every track — only the order changes. Uses simulated annealing over
three move types (swap, move one track, reverse a run), which reliably finds
a near-best order for set-sized playlists (20-40 tracks) in a second or two.
"""

import math
import random

from housefinder.trackdata import camelot_distance

# Cost weights. Key clashes dominate; BPM and energy shape the flow.
_KEY_COST = {0: 0.0, 1: 1.0, 2: 4.0}  # 3+ steps: 10 + steps
_UNKNOWN_KEY_COST = 3.0


def transition_cost(a, b):
    """Cost of mixing a into b (lower is smoother)."""
    d = camelot_distance(a["camelot"], b["camelot"])
    cost = _UNKNOWN_KEY_COST if d is None else _KEY_COST.get(d, 10.0 + d)
    if a["bpm"] and b["bpm"]:
        pct = abs(b["bpm"] - a["bpm"]) / a["bpm"] * 100
        cost += max(pct - 1.0, 0) * 1.5
        if b["bpm"] < a["bpm"]:
            cost += pct * 0.5  # sets should drift up in tempo, not down
    if a["energy"] is not None and b["energy"] is not None:
        cost += max(abs(b["energy"] - a["energy"]) - 0.2, 0) * 20
    return cost


_BLOCKS = 4  # the arc is judged per quarter of the set


def _arc_targets(data, shape):
    """Target mean energy and BPM for each quarter of the set.

    'build': each quarter is assigned the next quarter of the set's own
    energies/BPMs sorted low to high, so the set climbs from its calmest
    material to its strongest, using only what's in it.
    """
    if shape == "none":
        return None
    energies = sorted(d["energy"] for d in data if d["energy"] is not None)
    bpms = sorted(d["bpm"] for d in data if d["bpm"])
    if len(energies) < _BLOCKS or len(bpms) < _BLOCKS:
        return None

    def block_means(vals):
        n = len(vals)
        cuts = [round(k * n / _BLOCKS) for k in range(_BLOCKS + 1)]
        return [sum(vals[cuts[k]:cuts[k + 1]]) / (cuts[k + 1] - cuts[k]) for k in range(_BLOCKS)]

    # Opening track should come from the calmest quarter, the closer from
    # the strongest — the first and last impression matter most.
    q = max(len(energies) // _BLOCKS, 1)
    return block_means(energies), block_means(bpms), energies[q - 1], energies[-q]


def order_cost(order, data, targets, arc_weight, matrix=None):
    if matrix is None:
        matrix = [[transition_cost(a, b) for b in data] for a in data]
    cost = sum(matrix[order[i]][order[i + 1]] for i in range(len(order) - 1))
    if targets:
        e_t, b_t, open_max, close_min = targets
        first, last = data[order[0]]["energy"], data[order[-1]]["energy"]
        if first is not None:
            cost += arc_weight * max(first - open_max, 0) * 100
        if last is not None:
            cost += arc_weight * max(close_min - last, 0) * 100
        n = len(order)
        cuts = [round(k * n / _BLOCKS) for k in range(_BLOCKS + 1)]
        for k in range(_BLOCKS):
            block = [data[i] for i in order[cuts[k]:cuts[k + 1]]]
            es = [d["energy"] for d in block if d["energy"] is not None]
            bs = [d["bpm"] for d in block if d["bpm"]]
            if es:
                cost += arc_weight * abs(sum(es) / len(es) - e_t[k]) * 100 * len(block) / 4
            if bs:
                cost += arc_weight * abs(sum(bs) / len(bs) - b_t[k]) * len(block) / 2
    return cost


def best_order(data, shape="build", keep_first=False, keep_last=False,
               arc_weight=1.0, restarts=12, steps=50000, seed=7):
    """Return a list of indices into data giving the smoothest order found."""
    n = len(data)
    if n < 3:
        return list(range(n))
    targets = _arc_targets(data, shape)
    lo = 1 if keep_first else 0
    hi = n - 2 if keep_last else n - 1
    if hi - lo < 1:
        return list(range(n))
    rng = random.Random(seed)
    matrix = [[transition_cost(a, b) for b in data] for a in data]

    def cost(o):
        return order_cost(o, data, targets, arc_weight, matrix)

    best, best_c = list(range(n)), cost(list(range(n)))
    for r in range(restarts):
        cur = list(range(n))
        if r:  # first run starts from the current order, the rest from shuffles
            middle = cur[lo:hi + 1]
            rng.shuffle(middle)
            cur[lo:hi + 1] = middle
        cur_c = cost(cur)
        temp = 20.0
        for step in range(steps):
            temp = 20.0 * (0.02 / 20.0) ** (step / steps)  # cool from 20 to 0.02
            i, j = sorted(rng.sample(range(lo, hi + 1), 2))
            cand = cur[:]
            move = rng.random()
            if move < 0.4:
                cand[i], cand[j] = cand[j], cand[i]
            elif move < 0.7:
                cand.insert(j, cand.pop(i))
            else:
                cand[i:j + 1] = reversed(cand[i:j + 1])
            c = cost(cand)
            if c <= cur_c or rng.random() < math.exp((cur_c - c) / temp):
                cur, cur_c = cand, c
                if c < best_c:
                    best, best_c = cand[:], c
    return best
