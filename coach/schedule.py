"""同一堂补练的联合排课。

工位每种只有一个、全班共用；每位学员的可用窗口不同（共同开课后的分钟，半开区间）。
因此必须联合求解：两份各自排得下的安排，放在一起可能冲突，不能一起发出。

课内的前置练习可以让后续练习排上（conditional_on 标出依赖）；
若老师现场确认前置未通过，用 replan_after_failure 撤下后续项并重排，不照单继续。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations, product


@dataclass
class Placed:
    drill: dict
    start: int
    end: int
    conditional_on: tuple = ()  # 依赖的课内前置练习编号

    @property
    def label(self) -> str:
        return f"{self.drill['id']} {self.drill['label']}"


@dataclass
class LearnerPlan:
    learner: str
    items: list
    new_covers: frozenset
    new_must: frozenset


@dataclass
class PlanResult:
    alternatives: list   # 同档可行方案，各自说明覆盖内容
    gaps_left: dict      # 推荐方案下仍未覆盖的能力（learner -> [comp_id]）
    note: str = ""


def _conditions(seq, passed, drills) -> dict:
    """序列中每个练习依赖哪些课内前置练习。

    前置若已由过往证据具备则不标；只有靠本序列中更早的练习补上的，
    才标为课内前置（现场确认未通过时后续项要重判）。
    """
    cond = {}
    done = []
    for did in seq:
        need = {b for b in drills[did]["before"] if b not in passed}
        cond[did] = tuple(d for d in done if set(drills[d]["covers"]) & need)
        done.append(did)
    return cond


def candidate_sequences(passed: set, gaps: set, drills: list, max_len: int = 3) -> list:
    """每位学员的候选练习序列：至少补一项欠缺，前置可在课内链式满足。"""
    useful = [d for d in drills if set(d["covers"]) & gaps]
    best = {}
    for length in range(1, max_len + 1):
        for perm in permutations(useful, length):
            avail = set(passed)
            ok = True
            for d in perm:
                if not set(d["before"]) <= avail:
                    ok = False
                    break
                avail |= set(d["covers"])
            if not ok:
                continue
            new = frozenset((avail - passed) & gaps)
            if not new:
                continue
            minutes = sum(d["minutes"] for d in perm)
            key = (frozenset(d["id"] for d in perm), new)
            if key not in best or minutes < best[key][1]:
                best[key] = (perm, minutes, new)
    seqs = list(best.values())
    keep = []
    for i, (perm, minutes, new) in enumerate(seqs):
        dominated = any(
            j != i and other_new >= new and other_min <= minutes
            and (other_new > new or other_min < minutes)
            for j, (_, other_min, other_new) in enumerate(seqs)
        )
        if not dominated:
            keep.append((perm, minutes, new))
    return keep


def schedule_joint(seqs: dict, sessions: list, drills: dict):
    """联合排课。seqs: learner -> 练习编号序列。返回 learner -> [Placed] 或 None。"""
    by_learner = {s["learner"]: s for s in sessions}
    best = None
    for order in permutations(list(seqs)):
        placed = _try_order(order, seqs, by_learner, drills, {})
        if placed is None:
            continue
        makespan = max((e for items in placed.values() for _, _, e in items), default=0)
        if best is None or makespan < best[0]:
            best = (makespan, placed)
    if best is None:
        return None
    return best[1]


def _try_order(order, seqs, sessions, drills, seed_station):
    items = []
    for idx in range(max((len(s) for s in seqs.values()), default=0)):
        for learner in order:
            if idx < len(seqs[learner]):
                items.append((learner, idx, seqs[learner][idx]))
    busy_station = {st: list(iv) for st, iv in seed_station.items()}
    busy_learner = {l: [] for l in seqs}
    prev_end = {l: 0 for l in seqs}
    placed = {l: [] for l in seqs}

    def free(intervals, s, e, capacity):
        return sum(1 for a, b in intervals if a < e and s < b) < capacity

    def rec(k):
        if k == len(items):
            return True
        learner, idx, did = items[k]
        dr = drills[did]
        sess = sessions[learner]
        dur, st = dr["minutes"], dr["station"]
        cap = sess["station"].get(st, 1)
        for w0, w1 in sess["slots"].get(st, []):
            s = max(w0, prev_end[learner])
            while s + dur <= min(w1, sess["minutes"]):
                e = s + dur
                if (free(busy_station.setdefault(st, []), s, e, cap)
                        and free(busy_learner[learner], s, e, 1)):
                    busy_station[st].append((s, e))
                    busy_learner[learner].append((s, e))
                    prev = prev_end[learner]
                    prev_end[learner] = e
                    placed[learner].append((did, s, e))
                    if rec(k + 1):
                        return True
                    placed[learner].pop()
                    prev_end[learner] = prev
                    busy_learner[learner].pop()
                    busy_station[st].pop()
                s += 1
        return False

    return placed if rec(0) else None


def build_plans(materials, passed: dict) -> PlanResult:
    """先保必备能力，再尽量多覆盖；同档方案各自说明覆盖内容。"""
    drills = materials.by_id("drills")
    comps = materials.table("competencies")
    must_ids = {c["id"] for c in comps if c["must"]}
    all_ids = {c["id"] for c in comps}
    sessions = materials.table("sessions")
    learners = [s["learner"] for s in sessions]
    gaps = {l: set(all_ids) - set(passed.get(l, ())) for l in learners}
    cand = {}
    for l in learners:
        seqs = candidate_sequences(set(passed.get(l, ())), gaps[l], list(drills.values()))
        cand[l] = [()] + [tuple(d["id"] for d in perm) for perm, _, _ in seqs]
    tier: dict = {}
    best_key = None
    for combo in product(*(cand[l] for l in learners)):
        seqs = dict(zip(learners, combo))
        if not any(seqs.values()):
            continue
        placed = schedule_joint(seqs, sessions, drills)
        if placed is None:
            continue
        new_covers = {}
        for l in learners:
            cov: set = set()
            for did in seqs[l]:
                cov |= set(drills[did]["covers"])
            new_covers[l] = frozenset((cov - set(passed.get(l, ()))) & gaps[l])
        must_new = sum(len(new_covers[l] & must_ids) for l in learners)
        total_new = sum(len(new_covers[l]) for l in learners)
        minutes = sum(drills[d]["minutes"] for l in learners for d in seqs[l])
        key = (must_new, total_new)
        if best_key is None or key > best_key:
            best_key = key
            tier = {}
        if key == best_key:
            signature = tuple(sorted((l, tuple(sorted(new_covers[l]))) for l in learners))
            if signature not in tier or minutes < tier[signature][0]:
                tier[signature] = (minutes, seqs, placed, new_covers)
    if not tier:
        return PlanResult([], {l: sorted(gaps[l]) for l in learners},
                          note="没有能排下的组合，以下欠缺需在课外或下次课另行安排")
    alternatives = []
    for _, (minutes, seqs, placed, new_covers) in sorted(tier.items(), key=lambda kv: kv[1][0]):
        alt = {}
        for l in learners:
            cond = _conditions(seqs[l], set(passed.get(l, ())), drills)
            items = [
                Placed(drills[did], s, e, cond.get(did, ()))
                for did, s, e in placed[l]
            ]
            alt[l] = LearnerPlan(l, items, new_covers[l],
                                 frozenset(new_covers[l] & must_ids))
        alternatives.append(alt)
    gaps_left = {l: sorted(gaps[l] - alternatives[0][l].new_covers) for l in learners}
    return PlanResult(alternatives, gaps_left)


def replan_after_failure(materials, learner_plans: dict, learner: str, failed_drill: str) -> dict:
    """课堂现场确认前置练习未通过：撤下依赖它的后续练习，该学员在剩余空档重排。"""
    drills = materials.by_id("drills")
    sessions = materials.table("sessions")
    items = learner_plans[learner].items
    if not any(p.drill["id"] == failed_drill for p in items):
        raise ValueError(f"{learner} 的安排里没有 {failed_drill}")
    drop = {failed_drill}
    changed = True
    while changed:
        changed = False
        for p in items:
            if p.drill["id"] not in drop and set(p.conditional_on) & drop:
                drop.add(p.drill["id"])
                changed = True
    keep = [p.drill["id"] for p in items if p.drill["id"] not in drop]
    seed = {}
    for other, lp in learner_plans.items():
        if other == learner:
            continue
        for p in lp.items:
            seed.setdefault(p.drill["station"], []).append((p.start, p.end))
    seqs = {l: () for l in learner_plans}
    seqs[learner] = tuple(keep)
    by_learner = {s["learner"]: s for s in sessions}
    placed = _try_order((learner,), seqs, by_learner, drills, seed)
    dropped = [p for p in items if p.drill["id"] in drop]
    lost = sorted({c for p in dropped for c in p.drill["covers"]})
    result = {"dropped": [(p.drill["id"], p.drill["label"]) for p in dropped],
              "lost_covers": lost, "kept": []}
    if placed is None:
        result["note"] = "剩余练习在当前空档排不下，需另行安排"
        return result
    result["kept"] = [
        {"drill": did, "label": drills[did]["label"], "start": s, "end": e,
         "station": drills[did]["station"]}
        for did, s, e in placed[learner]
    ]
    return result
