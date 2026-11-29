"""把笔记原文拆成可核对的事件，并标明陈述来源。

每条事件都回答四个问题：谁做的动作、处理的是哪一批、
是实际完成还是打算/引用、依据哪一条记录（note 编号）。

只识别本课程常用的课堂用语；认不出的句子进入 unparsed 交老师人工核对，
不猜测、不丢弃。批次别名按学员各记一本（BatchBook），
"锅里那份""备用的"只在本学员的上下文里回指，绝不跨学员借用。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SELF = "self"        # 本人陈述（自述/笔记）
TEACHER = "teacher"  # 老师观察
REVIEW = "review"    # 老师复核

KIND_SOURCE = {"自述": SELF, "笔记": SELF, "教师观察": TEACHER, "教师复核": REVIEW}

ACTION = "action"      # 实际完成的动作
PLAN = "plan"          # 下一次计划
CITATION = "citation"  # 引用教材
NEGATION = "negation"  # 明确未做或未被观察到

BATCH_CHARS = "甲乙丙丁"
STRENGTH = {SELF: 1, TEACHER: 2, REVIEW: 2}


@dataclass
class Event:
    note: str          # 来源记录编号
    learner: str
    source: str        # self / teacher / review
    stype: str         # action / plan / citation / negation
    action: str        # mark / declare / swap / track / season_initial / taste /
                       # season_second / add_slurry / thicken / plate /
                       # prepare_premade / use_premade / explain_spice /
                       # unobserved / mention
    batch: str | None  # 已解析到本学员上下文里的批次
    text: str          # 原句，便于回到原文
    qualifiers: tuple = ()
    superseded_by: str | None = None  # 被哪条复核改写

    @property
    def strength(self) -> int:
        return STRENGTH[self.source]


@dataclass
class Extraction:
    events: list
    unparsed: list   # (note_id, 句子)，需人工核对
    warnings: list   # 复核等无法自动应用的内容
    books: dict      # learner -> BatchBook


class BatchBook:
    """单个学员的批次别名表；学员之间各记各的，互不相通。"""

    def __init__(self, learner: str):
        self.learner = learner
        self.alias: dict[str, str] = {}
        self.focus: str | None = None
        self.batches: set[str] = set()

    def declare(self, phrase: str, batch: str) -> None:
        self.batches.add(batch)
        self.focus = batch
        for token in _alias_tokens(phrase):
            self.alias.setdefault(token, batch)

    def resolve(self, phrase: str | None) -> str | None:
        if not phrase:
            return self.focus
        if phrase in BATCH_CHARS:
            self.focus = phrase
            return phrase
        if phrase in self.alias:
            self.focus = self.alias[phrase]
            return self.focus
        for token, batch in self.alias.items():
            if token in phrase:
                self.focus = batch
                return batch
        if phrase in ("同一份", "同一杯", "同一锅", "同批", "它", "锅里那份"):
            return self.focus
        return None


_GENERIC_TOKENS = {"那份", "这份", "的", ""}


def _alias_tokens(phrase: str) -> list[str]:
    phrase = phrase.strip()
    for head in ("桌上", "锅旁", "锅里", "台上"):
        phrase = phrase.replace(head, "")
    tokens = {phrase}
    for tok in ("左边", "右边", "备用的", "备用"):
        if tok in phrase:
            tokens.add(tok)
    return [t for t in tokens if t not in _GENERIC_TOKENS]


def _sentences(prose: str) -> list[str]:
    return [s.strip() for s in re.split(r"[。！？]", prose) if s.strip()]


def _clauses(sentence: str) -> list[str]:
    return [c.strip() for c in re.split(r"[，；：]", sentence) if c.strip()]


_IGNORABLE = re.compile(r"^(观察到|后续观察中|本次|最后|我|学员)$")
_NEGATION = re.compile(
    r"(?:没有观察到|未能观察|没有拍到|未确认|尚未|不能确认)(?P<what>.+)"
)


def extract(materials, apply_reviews: bool = True) -> Extraction:
    """按 at 顺序处理全部笔记；apply_reviews=False 时跳过教师复核。"""
    notes = sorted(materials.table("notes"), key=lambda n: (n["at"], n["id"]))
    books: dict[str, BatchBook] = {}
    events: list[Event] = []
    unparsed: list[tuple[str, str]] = []
    warnings: list[str] = []
    for note in notes:
        learner = note["learner"]
        book = books.setdefault(learner, BatchBook(learner))
        kind = note["kind"]
        if kind == "教师复核":
            if not apply_reviews:
                continue
            evs, warn = _review_events(note, events)
            events.extend(evs)
            warnings.extend(warn)
            continue
        source = KIND_SOURCE.get(kind)
        if source is None:
            warnings.append(f"{note['id']} 的 kind={kind} 未识别，按本人陈述处理")
            source = SELF
        for sentence in _sentences(note["prose"]):
            stype = ACTION
            if "教材" in sentence:
                stype = CITATION
            if re.search(r"打算|准备|下一次|下一锅|计划", sentence):
                stype = PLAN
            if "整粒" in sentence and re.search(r"磨碎|研磨", sentence):
                events.append(
                    Event(note["id"], learner, source, stype, "explain_spice", None, sentence)
                )
                continue
            for clause in _clauses(sentence):
                evs = _clause_events(clause, note, source, stype, book)
                if not evs and stype != ACTION and not _IGNORABLE.match(clause):
                    evs = [Event(note["id"], learner, source, stype, "mention", None, clause)]
                if not evs and stype == ACTION and not _IGNORABLE.match(clause):
                    unparsed.append((note["id"], clause))
                events.extend(evs)
    return Extraction(events, unparsed, warnings, books)


def _clause_events(clause: str, note: dict, source: str, stype: str, book: BatchBook) -> list[Event]:
    out: list[Event] = []
    nid, learner = note["id"], note["learner"]

    def add(action, batch=None, qualifiers=(), st=None):
        ev = Event(nid, learner, source, st or stype, action, batch, clause,
                   tuple(sorted(qualifiers)))
        if batch is not None:
            book.focus = batch  # 显式提到的批次成为后续"同一份/它"的所指
        if not any(e.action == ev.action and e.batch == ev.batch and e.stype == ev.stype
                   for e in out):
            out.append(ev)

    neg = _NEGATION.search(clause)
    if neg:
        add("unobserved", qualifiers=(neg.group("what"),), st=NEGATION)
        return out

    # 批次标记与移动
    m = re.search(rf"(?P<batch>[{BATCH_CHARS}])杯贴(?P<color>\S+?)标记", clause)
    if m:
        book.declare(f"{m.group('batch')}杯", m.group("batch"))
        add("mark", m.group("batch"), ("贴标记",))
    elif re.search(r"贴(?:签|\S{0,4}?标记)", clause):
        add("mark", None, ("贴签",))
    m = re.search(rf"(?P<labels>[{BATCH_CHARS}]{{2,}})有标记", clause)
    if m:
        for b in m.group("labels"):
            book.declare(b, b)
            add("mark", b, ("有标记",))
    if re.search(r"各贴一张标签", clause):
        add("mark", None, ("贴标签",))
    if re.search(r"对调|交换位置", clause):
        add("swap")
    m = re.search(rf"按(?P<labels>[{BATCH_CHARS}]{{2,}})回指", clause)
    if m:
        add("track", None, (f"按{m.group('labels')}回指",))

    # 调味的先后：初调 → 复尝 → 再调
    m = re.search(rf"最初调的是(?P<batch>[{BATCH_CHARS}])", clause)
    if m:
        add("season_initial", m.group("batch"))
    else:
        m = re.search(r"先(?:在)?(?P<obj>左边|右边|锅里那份|备用的)?加盐", clause)
        if m:
            add("season_initial", book.resolve(m.group("obj")))
    m = re.search(rf"尝的是(?P<batch>[{BATCH_CHARS}])", clause)
    if m:
        add("taste", m.group("batch"))
    m = re.search(rf"尝过(?P<batch>[{BATCH_CHARS}])", clause)
    if m:
        add("taste", m.group("batch"))
    m = re.search(r"尝了(?P<obj>同一份|同一杯|它)?", clause)
    if m:
        add("taste", book.resolve(m.group("obj")))
    if re.search(r"补了一撮", clause):
        add("season_second", book.resolve(None))
    if re.search(r"加半勺", clause):
        add("season_second", book.resolve(None))
    if re.search(r"随后加盐", clause):
        add("season_second", book.resolve(None))

    # 芡汁与装盘
    m = re.search(r"(?P<times>分次|分两次|分三次)?(?:添浆|加浆)", clause)
    if m:
        quals = []
        if m.group("times"):
            quals.append("分次")
        if "小锅" in clause:
            quals.append("小锅")
        obj = re.search(rf"(?P<obj>它|同一份|同一杯|[{BATCH_CHARS}]杯|[{BATCH_CHARS}])"
                        rf"(?:分次|分两次|分三次)?(?:添浆|加浆)", clause)
        batch = book.resolve(obj.group("obj")) if obj else book.resolve(None)
        add("add_slurry", batch, quals)
    if re.search(r"挂住勺|挂勺", clause):
        quals = ["同一锅"] if "同一锅" in clause else []
        batch = book.resolve("同一锅") if "同一锅" in clause else book.resolve(None)
        add("thicken", batch, quals)
    if re.search(r"现成稠汁|成品稠汁|提前配好", clause):
        act = "use_premade" if re.search(r"[用拿]", clause) else "prepare_premade"
        add(act, None, ("成品",))
    if re.search(r"装成两盘|装盘", clause):
        quals = []
        if "两盘" in clause:
            quals.append("两盘")
        if "同批" in clause:
            quals.append("同批")
        # 只有明说"同批"才把装盘归到当前批次，否则不猜
        batch = book.resolve("同批") if "同批" in clause else None
        add("plate", batch, quals)

    # 批次声明（只在本句没有其他事件时按声明处理）
    if not out:
        m = re.match(rf"(?P<phrase>[一-鿿]{{2,8}}?)是(?P<batch>[{BATCH_CHARS}])$", clause)
        if m:
            book.declare(m.group("phrase"), m.group("batch"))
            add("declare", m.group("batch"))
    return out


def _review_events(note: dict, events: list[Event]):
    """教师复核：只改写文字指明的事实，其余记录保持有效。

    能识别"……仍是甲/乙"这类对象改写；识别不了就交给老师人工核对。
    """
    prose = note["prose"]
    ref = note["ref"]
    m = re.search(rf"仍是(?P<batch>[{BATCH_CHARS}])", prose)
    if not m:
        return [], [f"{note['id']} 复核未识别可自动应用的改写，请人工核对：{prose}"]
    batch = m.group("batch")
    actions = []
    if "尝" in prose:
        actions.append("taste")
    if "加盐" in prose:
        actions.append("season_second")
    if not actions:
        return [], [f"{note['id']} 复核未指明可自动改写的动作，请人工核对：{prose}"]
    out = [
        Event(note["id"], note["learner"], REVIEW, ACTION, act, batch, prose)
        for act in actions
    ]
    # 作废旧记录中与复核相矛盾的事件；未涉及的（如标签观察）保持有效
    for e in events:
        if e.note == ref and e.action in actions and e.batch and e.batch != batch:
            e.superseded_by = note["id"]
    # 同一事实的"未确认/未观察到"记录也一并作废（如"未确认甲的复尝"）
    keywords = [k for k in ("尝", "调味", "加盐") if k in prose]
    for e in events:
        if (e.note == ref and e.action == "unobserved"
                and any(any(k in q for k in keywords) for q in e.qualifiers)):
            e.superseded_by = note["id"]
    return out, []
