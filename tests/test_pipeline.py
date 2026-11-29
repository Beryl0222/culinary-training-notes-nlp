"""端到端检查：证据抽取、能力核对、联合排课、复核影响。"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from coach import assess, extract, loader, report, schedule  # noqa: E402

MAT = loader.load(ROOT / "materials")


class ExtractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ext = extract.extract(MAT)

    def test_plan_and_citation_are_not_done(self):
        n3 = [e for e in self.ext.events if e.note == "n3"]
        self.assertTrue(any(e.stype == extract.CITATION for e in n3))
        self.assertTrue(any(e.stype == extract.PLAN for e in n3))
        # 打算照做和教材引用都不能算成实际完成的添浆
        self.assertFalse(any(e.action == "add_slurry" and e.stype == extract.ACTION
                             for e in n3))

    def test_batch_reference_within_learner(self):
        tastes = [e for e in self.ext.events if e.note == "n1" and e.action == "taste"]
        self.assertEqual(tastes[0].batch, "甲")  # “同一份”回指左边那份（甲）

    def test_review_supersedes_only_named_facts(self):
        n2 = [e for e in self.ext.events if e.note == "n2"]
        taste = [e for e in n2 if e.action == "taste"][0]
        self.assertEqual(taste.superseded_by, "n6")
        track = [e for e in n2 if e.action == "track"][0]
        self.assertIsNone(track.superseded_by)  # 标签观察仍按原笔记

    def test_bundled_notes_fully_parsed(self):
        self.assertEqual(self.ext.unparsed, [])
        self.assertEqual(self.ext.warnings, [])


class AssessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = assess.assess(MAT)

    def test_xiaocheng(self):
        r = self.asm.results["小程"]
        self.assertEqual(r["c1"].status, assess.STATUS_OK)
        self.assertEqual(r["c2"].status, assess.STATUS_GAP)   # 成品稠汁不算添浆
        self.assertEqual(r["c3"].status, assess.STATUS_OK)    # 经 n6 复核确认
        self.assertEqual(r["c4"].status, assess.STATUS_GAP)
        self.assertEqual(r["c5"].blocked_by, ["c2"])

    def test_ayao(self):
        r = self.asm.results["阿瑶"]
        self.assertEqual(r["c1"].status, assess.STATUS_OK)
        self.assertEqual(r["c2"].status, assess.STATUS_OK)
        self.assertEqual(r["c3"].status, assess.STATUS_WEAK)  # 仅自述，待当堂观察
        self.assertEqual(r["c4"].status, assess.STATUS_OK)
        self.assertEqual(r["c5"].blocked_by, ["c3"])

    def test_before_review_was_conflict(self):
        before = assess.assess(MAT, apply_reviews=False)
        self.assertEqual(before.results["小程"]["c3"].status, assess.STATUS_CONFLICT)
        self.assertTrue(before.conflicts)

    def test_no_cross_learner_borrowing(self):
        # 阿瑶的添浆观察不能记到小程头上
        self.assertNotIn("c2", self.asm.passed["小程"])
        self.assertIn("c2", self.asm.passed["阿瑶"])

    def test_assignment_effects(self):
        eff = {e["assignment"]["id"]: e for e in self.asm.effects}
        p1 = {i["drill"]: i["state"] for i in eff["p1"]["items"]}
        self.assertEqual(p1["d2"], "ok")
        self.assertEqual(p1["d3"], "redundant")   # c3 已确认，可撤下
        p2 = {i["drill"]: i["state"] for i in eff["p2"]["items"]}
        self.assertEqual(p2["d6"], "blocked")     # 前置 c3 未确认，不能照单继续


class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = assess.assess(MAT)
        cls.result = schedule.build_plans(MAT, cls.asm.passed)
        cls.best = cls.result.alternatives[0]

    def test_must_gaps_covered_first(self):
        self.assertIn("c2", self.best["小程"].new_must)
        self.assertIn("c3", self.best["阿瑶"].new_must)

    def test_no_station_conflict_and_windows(self):
        sessions = {s["learner"]: s for s in MAT.table("sessions")}
        for station in ("小锅", "后厨台"):
            slots = [(p.start, p.end) for lp in self.best.values()
                     for p in lp.items if p.drill["station"] == station]
            slots.sort()
            for (a0, a1), (b0, b1) in zip(slots, slots[1:]):
                self.assertLessEqual(a1, b0, f"{station} 工位冲突")
        for learner, lp in self.best.items():
            sess = sessions[learner]
            for p in lp.items:
                self.assertLessEqual(p.end, sess["minutes"])
                windows = sess["slots"][p.drill["station"]]
                self.assertTrue(any(w0 <= p.start and p.end <= w1 for w0, w1 in windows))

    def test_conditional_chain_flagged(self):
        ayao_d6 = [p for p in self.best["阿瑶"].items if p.drill["id"] == "d6"][0]
        self.assertEqual(ayao_d6.conditional_on, ("d3",))
        xc_d6 = [p for p in self.best["小程"].items if p.drill["id"] == "d6"][0]
        self.assertEqual(xc_d6.conditional_on, ("d2",))

    def test_joint_infeasible_not_issued_together(self):
        # 两份各自排得下的安排，工位冲突时不能一起发出
        fake = _fake_materials(
            competencies=[{"id": "c1", "label": "", "must": True,
                           "prerequisite": [], "standard": ""}],
            sessions=[
                {"id": "s1", "learner": "甲生", "minutes": 10,
                 "station": {"小锅": 1}, "slots": {"小锅": [[0, 10]]}},
                {"id": "s2", "learner": "乙生", "minutes": 10,
                 "station": {"小锅": 1}, "slots": {"小锅": [[0, 10]]}},
            ],
            drills=[{"id": "d1", "label": "", "minutes": 10, "station": "小锅",
                     "before": [], "covers": ["c1"], "how": ""}],
        )
        result = schedule.build_plans(fake, {"甲生": set(), "乙生": set()})
        best = result.alternatives[0]
        covered = sum(1 for lp in best.values() if "c1" in lp.new_must)
        self.assertEqual(covered, 1)  # 同一窗口只有一个工位，只能保障一人
        left = result.gaps_left
        self.assertTrue(any("c1" in left[l] for l in left))

    def test_replan_after_failure(self):
        out = schedule.replan_after_failure(MAT, self.best, "阿瑶", "d3")
        self.assertEqual([d for d, _ in out["dropped"]], ["d3", "d6"])
        self.assertIn("c3", out["lost_covers"])


class _FakeMaterials:
    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return self.rows[name]

    def by_id(self, name):
        return {row["id"]: row for row in self.rows[name]}


def _fake_materials(**rows):
    return _FakeMaterials(rows)


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = assess.assess(MAT)
        cls.result = schedule.build_plans(MAT, cls.asm.passed)

    def test_sheet_is_neutral_about_self_report(self):
        text = report.render_sheet(MAT, self.asm, self.result, "阿瑶")
        self.assertIn("n5", text)          # 能回到原始证据
        self.assertIn("不是记过", text)     # 有争议的自述不写成过失
        self.assertNotIn("未完成", text)

    def test_review_report(self):
        text = report.render_review(MAT, "n6")
        self.assertIn("p1", text)
        self.assertIn("d3", text)
        self.assertIn("仍可作为证据", text)

    def test_cli_smoke(self):
        for args in (["assess"], ["plan"], ["sheet", "小程"], ["review", "n6"]):
            proc = subprocess.run(
                [sys.executable, "-m", "coach", "--materials", str(ROOT / "materials"),
                 *args],
                capture_output=True, text=True, cwd=ROOT,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
