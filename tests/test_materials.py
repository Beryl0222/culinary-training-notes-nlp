"""检查交接资料能否按约定读取。"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    """逐行读取 UTF-8 资料，避免把行号同业务主键混用。"""
    return [
        json.loads(line)
        for line in (ROOT / "materials" / f"{name}.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]


class MaterialTest(unittest.TestCase):
    def test_columns_and_ids(self):
        for name, columns in EXPECTED.items():
            with self.subTest(file=name):
                rows = load(name)
                self.assertTrue(rows)
                self.assertTrue(all(set(row) == set(columns) for row in rows))
                keys = [row["id"] for row in rows]
                self.assertTrue(all(isinstance(key, str) and key for key in keys))
                self.assertEqual(len(keys), len(set(keys)))

    def test_references(self):
        for name, column, other, multiple, index in REFERENCES:
            with self.subTest(file=name, column=column, target=other):
                valid = {row["id"] for row in load(other)}
                for row in load(name):
                    value = row[column]
                    if value is None:
                        continue
                    for reference in value if multiple else [value]:
                        self.assertIn(reference if index is None else reference[index], valid)

    def test_available_stations_match_course_records(self):
        stations = {row["station"] for row in load("drills")}
        for session in load("sessions"):
            self.assertEqual(stations, set(session["slots"]))
            for windows in session["slots"].values():
                for begin, end in windows:
                    self.assertTrue(0 <= begin < end <= session["minutes"])


EXPECTED = {'competencies': ['id', 'label', 'must', 'prerequisite', 'standard'], 'sessions': ['id', 'learner', 'minutes', 'station', 'slots'], 'drills': ['id', 'label', 'minutes', 'station', 'before', 'covers', 'how'], 'notes': ['id', 'learner', 'kind', 'at', 'ref', 'prose'], 'assignments': ['id', 'learner', 'phase', 'at', 'drills', 'detail']}

REFERENCES = [('competencies', 'prerequisite', 'competencies', True, None), ('notes', 'ref', 'notes', False, None), ('drills', 'before', 'competencies', True, None), ('drills', 'covers', 'competencies', True, None), ('assignments', 'drills', 'drills', True, None)]
