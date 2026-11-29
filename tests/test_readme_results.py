"""The README results table is generated from the published pages and checked for drift; the
published pages are re-derived from the runs they name (scripts/publish_results.py --check)."""

import io
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate_readme_results as readme  # noqa: E402

README = """# x

<!-- results:begin -->
<!-- results:end -->

More prose.
"""


def make(tmp_path):
    (tmp_path / "benchmarks" / "cpu").mkdir(parents=True)
    (tmp_path / "benchmarks" / "profiles.yaml").write_text("maintained:\n  - p-cpu\noptional:\n  - q-cpu\n")
    (tmp_path / "benchmarks" / "cpu" / "accuracy.yaml").write_text("regime: accuracy\n")
    (tmp_path / "benchmarks" / "cpu" / "timing.yaml").write_text("regime: throughput\n")
    for prof in ("p-cpu", "q-cpu"):
        d = tmp_path / "result" / prof / "cpu"
        d.mkdir(parents=True)
        for page in ("specials_gate", "timing", "accuracy", "a_diagnostic"):
            (d / f"{page}.md").write_text("# page\n")
    (tmp_path / "README.md").write_text(README)
    return tmp_path


def test_rows_follow_kind_then_name_and_only_maintained_profiles(tmp_path):
    root = make(tmp_path)
    rows = [(p, s, readme.KIND[r]) for p, s, r, _ in readme.published_pages(root)]
    assert rows == [("p-cpu", "cpu/accuracy", "accuracy"), ("p-cpu", "cpu/timing", "timing"),
                    ("p-cpu", "cpu/a_diagnostic", "diagnostic"), ("p-cpu", "cpu/specials_gate", "diagnostic")]


def test_check_detects_a_stale_table_and_update_fixes_it(tmp_path):
    root = make(tmp_path)
    out = io.StringIO()
    assert readme.check(root, out) == 1 and "stale" in out.getvalue()
    readme.update(root)
    assert readme.check(root, io.StringIO()) == 0
    text = (root / "README.md").read_text()
    assert text.startswith("# x\n") and text.endswith("More prose.\n")
    assert "[result/p-cpu/cpu/accuracy.md](result/p-cpu/cpu/accuracy.md)" in text and "q-cpu" not in text


def test_markers_must_be_unique(tmp_path):
    with pytest.raises(readme.ReadmeError):
        readme.replace_section("no markers", "x")


def test_the_repository_readme_is_current():
    assert readme.check(ROOT, io.StringIO()) == 0


def test_published_pages_match_their_runs():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "publish_results.py"), "--check"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
