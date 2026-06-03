import json
from src.utils.logger import Journal


def test_archive_appends_jsonl(tmp_path):
    j = Journal(journal_dir=str(tmp_path))
    j.archive("decisions.jsonl", {"target_exposure": 0.6})
    j.archive("decisions.jsonl", {"target_exposure": 1.0})
    lines = (tmp_path / "decisions.jsonl").read_text().strip().splitlines()
    assert len(lines) == 2
    rec = json.loads(lines[0])
    assert rec["target_exposure"] == 0.6 and "ts" in rec
