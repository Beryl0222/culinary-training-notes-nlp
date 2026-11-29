"""生成给老师看的核对单、给学员的补练单，以及复核影响分析。

所有结论都带记录编号，能回到 materials/notes.jsonl 的原文。
给学员的文字把"还没看到"与"做错了"分开：有争议的自述只写待确认，不写成过失。
"""
from __future__ import annotations

from . import assess as assess_mod
from . import extract as extract_mod
from . import schedule as schedule_mod

STATE_LABEL = {
    "ok": "可执行",
    "redundant": "已掌握，可撤下替换",
    "blocked": "前置未确认，不能照单继续",
}

ACTION_LABEL = {
    "mark": "批次标记", "declare": "批次声明", "swap": "批次对调",
    "track": "按标签回指", "season_initial": "初调", "taste": "复尝",
    "season_second": "再调", "add_slurry": "添浆", "thicken": "挂勺",
    "plate": "装盘", "prepare_premade": "备现成稠汁", "use_premade": "用成品稠汁",
    "explain_spice": "香料处理说明", "unobserved": "未观察到", "mention": "提及",
}


def render_assessment(materials, asm) -> str:
    lines = ["能力核对（结论可回到 materials/notes.jsonl 的记录编号）", ""]
    for learner, per in asm.results.items():
        lines.append(f"【{learner}】")
        for cid, res in per.items():
            comp = res.comp
            must = "必备" if comp["must"] else "选学"
            line = f"  {cid} {comp['label']}（{must}）：{res.status}"
            if res.blocked_by:
                line += f"；前置未齐：{'、'.join(res.blocked_by)}"
            lines.append(line)
            for f in res.facets:
                if f.status == assess_mod.MET:
                    ev = "、".join(sorted({e.note for e in f.evidence}))
                    lines.append(f"    ✓ {f.expect}（{ev}）")
                else:
                    tail = f"：{f.note}" if f.note else ""
                    lines.append(f"    ✗ {f.expect}{tail}")
            for n in res.notes:
                lines.append(f"    · {n}")
            for q in res.followups:
                lines.append(f"    → {q}")
        lines.append("")
    if asm.conflicts:
        lines.append("相互矛盾、需要追问：")
        lines += [f"  · {c}" for c in asm.conflicts]
        lines.append("")
    if asm.unparsed:
        lines.append("未能自动归类的句子（请人工核对，未做猜测）：")
        lines += [f"  · {nid}「{text}」" for nid, text in asm.unparsed]
        lines.append("")
    if asm.warnings:
        lines.append("需要人工处理的记录：")
        lines += [f"  · {w}" for w in asm.warnings]
        lines.append("")
    lines.append("已发出安排的复核：")
    for eff in asm.effects:
        a = eff["assignment"]
        bits = [f"{i['drill']} {STATE_LABEL[i['state']]}" for i in eff["items"]]
        lines.append(f"  {a['id']}（{a['learner']}，{a['phase']}）：" + "；".join(bits))
        for m in eff["messages"]:
            lines.append(f"    → {m}")
    return "\n".join(lines)


def render_plan(materials, asm, result) -> str:
    lines = ["补练排课（同一堂课，工位全班共用，时间从共同开课算起）", ""]
    if not result.alternatives:
        lines.append(result.note or "没有能排下的组合。")
        lines.append("")
    for idx, alt in enumerate(result.alternatives):
        lines.append(f"== {'推荐方案' if idx == 0 else f'同档方案 {idx + 1}'} ==")
        for learner, lp in alt.items():
            lines.append(f"【{learner}】")
            if not lp.items:
                lines.append("  （本次没有排练习）")
            for p in lp.items:
                cond = (f"；前提：{'、'.join(p.conditional_on)} 当堂通过，"
                        f"若现场确认未通过则本项重新判断") if p.conditional_on else ""
                lines.append(
                    f"  {p.start}–{p.end} 分钟 · {p.drill['station']} · "
                    f"{p.drill['id']} {p.drill['label']}{cond}"
                )
            cov = "、".join(sorted(lp.new_covers)) or "无"
            lines.append(f"  本方案覆盖：{cov}")
        lines.append("")
    lines.append("推荐方案下仍未排上的欠缺：")
    any_left = False
    for learner, left in result.gaps_left.items():
        if left:
            any_left = True
            lines.append(f"  {learner}：{'、'.join(left)}")
    if not any_left:
        lines.append("  无。")
    return "\n".join(lines)


def render_sheet(materials, asm, result, learner) -> str:
    comps = {c["id"]: c for c in materials.table("competencies")}
    per = asm.results[learner]
    lines = [f"补练单：{learner}", ""]
    if not result.alternatives:
        lines.append("本次课排不下练习，请先看下面的欠缺，等老师另行安排。")
        lines.append("")
        lp = None
    else:
        lp = result.alternatives[0][learner]
    if lp is not None:
        if not lp.items:
            lines.append("本次没有安排练习。")
        for i, p in enumerate(lp.items, 1):
            dr = p.drill
            lines.append(f"{i}. {p.start}–{p.end} 分钟 · {dr['station']} · {dr['label']}")
            lines.append(f"   做法：{dr['how']}")
            for cid in dr["covers"]:
                lines.append(f"   下次要观察（{cid}）：{comps[cid]['standard']}")
            refs = sorted({
                e.note
                for cid in dr["covers"]
                for e in _evidence_of(per[cid])
            })
            if refs:
                lines.append(f"   依据记录：{'、'.join(refs)}")
            if p.conditional_on:
                lines.append(
                    f"   前提：{'、'.join(p.conditional_on)} 当堂通过后再做；"
                    f"若老师现场确认未通过，本项另行安排。"
                )
        lines.append("")
    for cid, res in per.items():
        if res.status == assess_mod.STATUS_WEAK:
            notes = sorted({e.note for f in res.facets for e in f.evidence})
            lines.append(
                f"说明：{cid} 你在 {'、'.join(notes)} 写到已经完成；"
                f"课堂上还没有看到，这次当堂做一遍即可确认，不是记过。"
            )
    left = result.gaps_left.get(learner, [])
    lines.append("")
    if left:
        lines.append("本次未排上、仍欠缺：" + "、".join(f"{c} {comps[c]['label']}" for c in left))
    else:
        lines.append("本次未排上、仍欠缺：无。")
    done = sorted(asm.passed.get(learner, ()))
    if done:
        lines.append("已确认掌握、不用重练：" + "、".join(f"{c} {comps[c]['label']}" for c in done))
    return "\n".join(lines)


def _evidence_of(res) -> list:
    ev = []
    for f in res.facets:
        ev.extend(f.evidence)
    ev.extend(res.related)
    return ev


def render_review(materials, note_id: str) -> str:
    notes = materials.by_id("notes")
    if note_id not in notes:
        raise ValueError(f"没有记录 {note_id}")
    note = notes[note_id]
    if note["kind"] != "教师复核":
        return f"{note_id} 不是教师复核记录，复核影响分析只针对教师复核。"
    before = assess_mod.assess(materials, apply_reviews=False)
    after = assess_mod.assess(materials, apply_reviews=True)
    ext = extract_mod.extract(materials, apply_reviews=True)
    ref = note["ref"]
    learner = note["learner"]
    lines = [f"复核 {note_id}（{learner}，针对 {ref}）的影响", ""]
    superseded = [e for e in ext.events if e.superseded_by == note_id]
    lines.append("改写的事实：")
    if superseded:
        for e in superseded:
            old = f"批 {e.batch}" if e.batch else "、".join(e.qualifiers)
            lines.append(f"  {e.note}「{e.text}」（原记：{old}）→ 以 {note_id} 为准")
    else:
        lines.append("  （没有识别出被改写的旧事实，请人工核对）")
    new_facts = [e for e in ext.events if e.note == note_id]
    for e in new_facts:
        lines.append(f"  新事实：{ACTION_LABEL.get(e.action, e.action)} 批 {e.batch}（{note_id}）")
    lines.append("")
    kept = [e for e in ext.events if e.note == ref and e.superseded_by is None]
    lines.append(f"{ref} 中仍可作为证据的记录：")
    for e in kept:
        lines.append(f"  「{e.text}」（{ACTION_LABEL.get(e.action, e.action)}）")
    lines.append("")
    lines.append("能力结论变化：")
    changed = False
    for cid in before.results[learner]:
        b, a = before.results[learner][cid].status, after.results[learner][cid].status
        if b != a:
            changed = True
            lines.append(f"  {cid}：{b} → {a}")
    if not changed:
        lines.append("  （能力结论没有变化）")
    lines.append("")
    lines.append("已发出安排的影响：")
    any_eff = False
    for eff_b, eff_a in zip(before.effects, after.effects):
        a = eff_a["assignment"]
        if a["learner"] != learner:
            continue
        for ib, ia in zip(eff_b["items"], eff_a["items"]):
            if ib["state"] != ia["state"]:
                any_eff = True
                lines.append(
                    f"  {a['id']} 的 {ia['drill']}：{STATE_LABEL[ib['state']]} → {STATE_LABEL[ia['state']]}"
                )
    if not any_eff:
        lines.append("  （已发出安排不受影响）")
    lines.append("")
    lines.append("建议：用 plan 重新生成补练单，替换受影响的旧安排。")
    return "\n".join(lines)


def render_replan(materials, asm, result, learner, drill_id) -> str:
    if not result.alternatives:
        return "当前没有已排的方案可调整。"
    alt = result.alternatives[0]
    out = schedule_mod.replan_after_failure(materials, alt, learner, drill_id)
    lines = [f"{learner} 的 {drill_id} 现场确认未通过，重排结果：", ""]
    if out["dropped"]:
        lines.append("撤下的练习：" + "、".join(f"{d}（{t}）" for d, t in out["dropped"]))
        lines.append("随之落空的覆盖：" + ("、".join(out["lost_covers"]) or "无"))
    if out["kept"]:
        lines.append("保留并重排的练习：")
        for k in out["kept"]:
            lines.append(f"  {k['start']}–{k['end']} 分钟 · {k['station']} · {k['drill']} {k['label']}")
    if out.get("note"):
        lines.append(out["note"])
    lines.append("")
    lines.append("请用 plan 重新确认全班安排后再发出新的补练单。")
    return "\n".join(lines)
