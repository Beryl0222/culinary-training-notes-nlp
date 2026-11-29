"""按课程标准核对每位学员的能力。

CURRICULUM 把 competencies.jsonl 里 standard 的文字落成可检查的"必观察项"：
每一项要求最低证据来源（本人陈述即可，还是必须有课堂观察）。
课程标准里写明的等价条件也落在这里，例如 c2：小锅同样可增稠，
但须有添浆和结果两类观察；提前配好的成品不体现添浆。

新增能力时需要在 CURRICULUM 里补一条核对规则，否则按"未配置"提示老师人工判断。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .extract import ACTION, CITATION, NEGATION, PLAN, SELF, extract

MET, WEAK, MISSING = "met", "weak", "missing"

STATUS_OK = "掌握"
STATUS_WEAK = "未确认"
STATUS_CONFLICT = "矛盾"
STATUS_GAP = "欠缺"


@dataclass
class FacetResult:
    expect: str                    # 须观察到的过程或结果
    status: str = MISSING          # met / weak / missing
    evidence: list = field(default_factory=list)
    note: str = ""


@dataclass
class CompResult:
    comp: dict
    status: str                    # 掌握 / 未确认 / 矛盾 / 欠缺
    facets: list
    notes: list = field(default_factory=list)     # 反证、只有计划等说明
    followups: list = field(default_factory=list)  # 该追问或再观察什么
    related: list = field(default_factory=list)    # 相关记录（含反证、计划）
    blocked_by: list = field(default_factory=list)  # 未满足的前置能力


@dataclass
class Assessment:
    results: dict    # learner -> {comp_id: CompResult}
    passed: dict     # learner -> set(comp_id)
    conflicts: list
    unparsed: list
    warnings: list
    effects: list    # 已发出安排的复核结论


def _labels(events) -> str:
    return "、".join(sorted({e.note for e in events}))


def _unobserved(events, keywords):
    return [e for e in events if e.action == "unobserved"
            and any(k in q for q in e.qualifiers for k in keywords)]


def _eval_c1(events, learner):
    decl = [e for e in events if e.action in ("declare", "mark") and e.stype == ACTION]
    batches = sorted({e.batch for e in decl if e.batch})
    f1 = FacetResult("标记备用批和已处理批")
    if len(batches) >= 2:
        f1.status, f1.evidence = MET, [e for e in decl if e.batch]
    elif batches:
        f1.status, f1.evidence = WEAK, [e for e in decl if e.batch]
        f1.note = "只见到一批的标记"
    track = [e for e in events if e.action == "track" and e.strength >= 2]
    if not track:
        # 对调之外的等价证据：课堂观察中同一批被连续操作（如同一杯添浆并挂勺）
        sl = {e.batch for e in events if e.action == "add_slurry" and e.strength >= 2 and e.batch}
        th = {e.batch for e in events if e.action == "thicken" and e.strength >= 2 and e.batch}
        same = sl & th
        track = [e for e in events if e.strength >= 2 and e.batch in same
                 and e.action in ("add_slurry", "thicken")]
    f2 = FacetResult("移动或连续操作后仍能指向同一批（须课堂观察）")
    if track:
        f2.status, f2.evidence = MET, track
    else:
        weak = [e for e in events if e.action == "track"]
        if weak:
            f2.status, f2.evidence, f2.note = WEAK, weak, "只有本人陈述"
    return [f1, f2], [], [], []


def _eval_c2(events, learner):
    teacher = [e for e in events if e.stype == ACTION and e.strength >= 2]
    slurry = [e for e in teacher if e.action == "add_slurry" and "分次" in e.qualifiers]
    if not slurry:
        # 没有"分次"字样时，同批多次添浆也算分次
        by_batch: dict[str, list] = {}
        for e in teacher:
            if e.action == "add_slurry" and e.batch:
                by_batch.setdefault(e.batch, []).append(e)
        slurry = [e for batch_events in by_batch.values() if len(batch_events) >= 2
                  for e in batch_events]
    f1 = FacetResult("选定同一份酱汁分次添浆（小锅可以，须课堂观察）")
    if slurry:
        f1.status, f1.evidence = MET, slurry
    thick = [e for e in teacher if e.action == "thicken"]
    f2 = FacetResult("观察到挂勺的结果（须课堂观察）")
    if thick:
        f2.status, f2.evidence = MET, thick
    notes, related = [], []
    premade = [e for e in events if e.action in ("prepare_premade", "use_premade")]
    if premade:
        notes.append(f"用到现成/成品稠汁（{_labels(premade)}），按课程标准不体现添浆")
        related += premade
    planned = [e for e in events if e.stype in (PLAN, CITATION)
               and e.action in ("add_slurry", "mention")]
    if planned:
        notes.append(f"只有教材引用或下一步打算（{_labels(planned)}），不等于做过")
        related += planned
    neg = _unobserved(events, ("添浆", "芡汁", "挂勺"))
    if neg:
        notes.append(f"课堂记录明确未观察到：{_labels(neg)}")
        related += neg
    return [f1, f2], notes, [], related


def _eval_c3(events, learner):
    acts = [e for e in events if e.stype == ACTION and e.batch
            and e.action in ("season_initial", "taste", "season_second")]
    batches = sorted({e.batch for e in acts})

    def pick(action, batch, min_strength=1):
        return [e for e in acts if e.action == action and e.batch == batch
                and e.strength >= min_strength]

    met = [b for b in batches if pick("season_initial", b)
           and pick("taste", b, 2) and pick("season_second", b, 2)]
    weak = [b for b in batches if b not in met and pick("season_initial", b)
            and pick("taste", b) and pick("season_second", b)]
    conflicts = []
    t_batches = {e.batch for e in acts if e.action == "taste" and e.strength >= 2}
    s_batches = {e.batch for e in acts if e.action == "taste" and e.source == SELF}
    if t_batches and s_batches and not (t_batches & s_batches):
        t_notes = _labels([e for e in acts if e.action == "taste" and e.strength >= 2])
        s_notes = _labels([e for e in acts if e.action == "taste" and e.source == SELF])
        conflicts.append(
            f"{learner} 复尝对象不一致：自述为 {'、'.join(sorted(s_batches))}（{s_notes}），"
            f"观察为 {'、'.join(sorted(t_batches))}（{t_notes}）；"
            f"请回看记录或请学员当堂重做第二次调味"
        )
    facets = []
    chosen = (met or weak or batches or [None])[0]
    for action, expect, need in (
        ("season_initial", "对同一批完成初调", 1),
        ("taste", "复尝同一批（须课堂观察）", 2),
        ("season_second", "再调同一批（须课堂观察）", 2),
    ):
        f = FacetResult(expect)
        if chosen is not None:
            good = pick(action, chosen, need)
            any_ev = pick(action, chosen)
            if good:
                f.status, f.evidence = MET, good
            elif any_ev:
                f.status, f.evidence, f.note = WEAK, any_ev, "只有本人陈述"
        facets.append(f)
    if chosen:
        for f in facets:
            f.expect = f"{f.expect}（批 {chosen}）"
    notes, related = [], []
    neg = _unobserved(events, ("调味", "复尝"))
    if neg:
        notes.append(f"课堂记录明确缺口：{_labels(neg)}")
        related += neg
    return facets, notes, conflicts, related


def _eval_c4(events, learner):
    # 课程标准允许"能用笔记说明"，本人陈述即可
    ev = [e for e in events if e.action == "explain_spice"]
    f = FacetResult("用笔记说清研磨与整粒回收如何影响出味及观察")
    if ev:
        f.status, f.evidence = MET, ev
    return [f], [], [], []


def _eval_c5(events, learner):
    plates = [e for e in events if e.action == "plate"]
    acted = [e for e in plates if e.stype == ACTION]
    good = [e for e in acted if e.strength >= 2
            and ("同批" in e.qualifiers or "两盘" in e.qualifiers)]
    f1 = FacetResult("同批装盘成两盘（须课堂观察）")
    if good:
        f1.status, f1.evidence = MET, good
    elif acted:
        f1.note = f"见过装盘但不是同批对照：{_labels(acted)}"
    f2 = FacetResult("说明两次试样的差异")
    notes, related = [], []
    planned = [e for e in plates if e.stype == PLAN]
    if planned:
        notes.append(f"只有装盘计划（{_labels(planned)}），尚未执行")
        related += planned
    if acted and not good:
        related += acted
    return [f1, f2], notes, [], related


CURRICULUM = {
    "c1": _eval_c1,
    "c2": _eval_c2,
    "c3": _eval_c3,
    "c4": _eval_c4,
    "c5": _eval_c5,
}


def _combine(facets, conflicts) -> str:
    if conflicts:
        return STATUS_CONFLICT
    if all(f.status == MET for f in facets):
        return STATUS_OK
    if any(f.status == WEAK for f in facets):
        return STATUS_WEAK
    return STATUS_GAP


def assess(materials, apply_reviews: bool = True) -> Assessment:
    ext = extract(materials, apply_reviews=apply_reviews)
    comps = materials.table("competencies")
    results: dict[str, dict] = {}
    all_conflicts: list[str] = []
    for learner in materials.learners:
        ev = [e for e in ext.events if e.learner == learner and e.superseded_by is None]
        per: dict[str, CompResult] = {}
        for comp in comps:
            evaluator = CURRICULUM.get(comp["id"])
            if evaluator is None:
                per[comp["id"]] = CompResult(
                    comp=comp, status=STATUS_GAP, facets=[],
                    followups=[f"{comp['id']} 还没有自动核对规则，请老师人工判断"],
                )
                continue
            facets, notes, conflicts, related = evaluator(ev, learner)
            status = _combine(facets, conflicts)
            followups = list(conflicts)
            for f in facets:
                if f.status == WEAK:
                    followups.append(
                        f"请当堂观察「{f.expect}」（{_labels(f.evidence)} 为本人陈述，不足以确认）"
                    )
                elif f.status == MISSING:
                    followups.append(f"还没有「{f.expect}」的记录，下次课需观察")
            per[comp["id"]] = CompResult(
                comp=comp, status=status, facets=facets, notes=notes,
                followups=followups, related=related,
            )
            all_conflicts.extend(conflicts)
        results[learner] = per
    passed = {l: {cid for cid, r in per.items() if r.status == STATUS_OK}
              for l, per in results.items()}
    by_id = {c["id"]: c for c in comps}
    for learner, per in results.items():
        for cid, res in per.items():
            if res.status != STATUS_OK:
                res.blocked_by = [p for p in by_id[cid]["prerequisite"]
                                  if p not in passed[learner]]
    effects = assignment_effects(materials, passed)
    return Assessment(results, passed, all_conflicts, ext.unparsed, ext.warnings, effects)


def assignment_effects(materials, passed: dict) -> list:
    """复核已发出的补练记录：前置是否具备、内容是否已被掌握。"""
    drills = materials.by_id("drills")
    out = []
    for a in materials.table("assignments"):
        items = []
        messages = []
        for did in a["drills"]:
            dr = drills[did]
            missing = [b for b in dr["before"] if b not in passed.get(a["learner"], set())]
            new = [c for c in dr["covers"] if c not in passed.get(a["learner"], set())]
            if missing:
                state = "blocked"
                messages.append(
                    f"{did} 的前置 {'、'.join(missing)} 尚未确认，不能照单继续，需先补前置再重新判断"
                )
            elif not new:
                state = "redundant"
                messages.append(f"{did} 覆盖的能力已确认掌握，可撤下或替换")
            else:
                state = "ok"
            items.append({"drill": did, "state": state, "missing": missing, "new": new})
        out.append({"assignment": a, "items": items, "messages": messages})
    return out
