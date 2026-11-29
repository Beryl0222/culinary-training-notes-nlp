"""读取并核对交接资料（materials/*.jsonl）。

每行一个 UTF-8 JSON 对象；记录编号只在所在文件内唯一。
字段或引用不符合约定时抛出 MaterialError，不把问题留到后面。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

COLUMNS = {
    "competencies": ["id", "label", "must", "prerequisite", "standard"],
    "sessions": ["id", "learner", "minutes", "station", "slots"],
    "drills": ["id", "label", "minutes", "station", "before", "covers", "how"],
    "notes": ["id", "learner", "kind", "at", "ref", "prose"],
    "assignments": ["id", "learner", "phase", "at", "drills", "detail"],
}

REFERENCES = [
    ("competencies", "prerequisite", "competencies", True),
    ("notes", "ref", "notes", False),
    ("drills", "before", "competencies", True),
    ("drills", "covers", "competencies", True),
    ("assignments", "drills", "drills", True),
]

FILES = tuple(COLUMNS)


class MaterialError(ValueError):
    """资料字段、记录编号或引用不符合约定。"""


def _load_rows(path: Path) -> list[dict]:
    rows = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise MaterialError(f"{path.name} 第{lineno}行不是合法 JSON：{exc}") from exc
    return rows


@dataclass
class Materials:
    root: Path
    rows: dict

    def table(self, name: str) -> list[dict]:
        return self.rows[name]

    def by_id(self, name: str) -> dict:
        return {row["id"]: row for row in self.rows[name]}

    @property
    def learners(self) -> list[str]:
        """出现过的学员，按笔记时间再按课单的顺序。"""
        seen: list[str] = []
        for note in sorted(self.rows["notes"], key=lambda r: (r["at"], r["id"])):
            if note["learner"] not in seen:
                seen.append(note["learner"])
        for session in self.rows["sessions"]:
            if session["learner"] not in seen:
                seen.append(session["learner"])
        return seen


def load(root: str | Path) -> Materials:
    root = Path(root)
    rows = {}
    for name in FILES:
        path = root / f"{name}.jsonl"
        if not path.exists():
            raise MaterialError(f"缺少资料文件：{path}")
        rows[name] = _load_rows(path)
    _check(rows)
    return Materials(root=root, rows=rows)


def _check(rows: dict) -> None:
    for name, columns in COLUMNS.items():
        keys = []
        for row in rows[name]:
            if set(row) != set(columns):
                raise MaterialError(
                    f"{name} 的字段应为 {sorted(columns)}，实际为 {sorted(row)}"
                )
            keys.append(row["id"])
        if len(keys) != len(set(keys)):
            raise MaterialError(f"{name} 的记录编号有重复")
    for name, column, other, multiple in REFERENCES:
        valid = {row["id"] for row in rows[other]}
        for row in rows[name]:
            value = row[column]
            if value is None:
                continue
            for ref in value if multiple else [value]:
                if ref not in valid:
                    raise MaterialError(
                        f"{name}.{row['id']} 引用了不存在的 {other}.{ref}"
                    )
