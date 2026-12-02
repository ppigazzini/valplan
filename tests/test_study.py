import json
from pathlib import Path

import pytest

from valplan.study import StudyError, dumps, load_bench, load_case

STUDIES = Path(__file__).parent.parent / "docs" / "studies"


class TestDumps:
    """A study `--json` writes is one `--check` reads."""

    def test_a_published_study_is_written_as_its_loader_reads_it(self):
        text = (STUDIES / "helpdesk.json").read_text(encoding="utf-8")
        study = load_case(text)
        assert load_case(dumps(study, load_case)) == study

    def test_a_case_row_whose_cells_do_not_add_up_is_refused_before_it_is_written(self):
        study = load_case((STUDIES / "helpdesk.json").read_text(encoding="utf-8"))
        study["tasks"][0]["undecided"] += 1
        with pytest.raises(StudyError, match="inhabited \\+ undecided != cells"):
            dumps(study, load_case)

    def test_a_bench_row_with_more_proofs_than_checks_is_refused_before_it_is_written(self):
        study = load_bench((STUDIES / "bench.json").read_text(encoding="utf-8"))
        study["rows"][0]["proven"] = study["rows"][0]["checks"] + 1
        with pytest.raises(StudyError, match="contradicts itself"):
            dumps(study, load_bench)

    def test_a_key_the_format_does_not_name_is_refused_before_it_is_written(self):
        study = json.loads((STUDIES / "helpdesk.json").read_text(encoding="utf-8"))
        study["seconds"] = 1
        with pytest.raises(StudyError):
            dumps(study, load_case)
