"""Re-locate the file:line of every entry of data/instances/switch_points.yaml from one tenferro-sci-rs
commit to another by a line-level diff of each source file, and list the entries whose line lies
in a changed block (those need reading by hand).

    uv run --python 3.12 python -I scripts/relocate_switch_points.py OLD NEW \\
        [--checkout DIR] [--write]

Without `--write` it only prints the mapping. With `--write` it rewrites the `line:` fields of the
entries that moved (in place, keeping the rest of the file byte for byte) and `pinned_commit`;
entries in a changed block are left as they are and reported, so the run fails (exit 1) until
they are resolved. An entry's line is mapped when it lies in an `equal` block of
`difflib.SequenceMatcher` over the two versions of its file (autojunk off).
"""

from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchlib import layout  # noqa: E402

YAML = layout.SWITCH_POINTS
# A tenferro-sci-rs checkout that has both commits (the clone made by scripts/setup_extern_deps.sh
# has the history of its source).
DEFAULT_CHECKOUT = str(layout.TENFERRO_SCI_RS)


def show(checkout: str, rev: str, path: str) -> list[str]:
    return subprocess.run(["git", "-C", checkout, "show", f"{rev}:{path}"], capture_output=True, text=True,
                          check=True).stdout.splitlines()


def line_map(old: list[str], new: list[str]) -> dict[int, int]:
    """1-based old line -> new line, for the lines in unchanged blocks."""
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    out = {}
    for tag, i1, i2, j1, _ in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[i1 + k + 1] = j1 + k + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--checkout", default=DEFAULT_CHECKOUT)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    new_rev = subprocess.run(["git", "-C", args.checkout, "rev-parse", args.new], capture_output=True, text=True,
                             check=True).stdout.strip()
    text = YAML.read_text().splitlines(keepends=True)
    # (index of the `file:` line, file, index of the `line:` line, line number) per entry
    entries = []
    for i, l in enumerate(text):
        m = re.match(r"    file: (\S+)\n", l)
        if m:
            j = i + 1
            ml = re.match(r"    line: (\d+)\n", text[j])
            assert ml, (i, text[j])
            entries.append((m.group(1), j, int(ml.group(1))))
    maps, moved, same, unresolved = {}, 0, 0, []
    for f, j, ln in entries:
        if f not in maps:
            maps[f] = line_map(show(args.checkout, args.old, f), show(args.checkout, args.new, f))
        nl = maps[f].get(ln)
        if nl is None:
            unresolved.append((f, ln))
            continue
        if nl != ln:
            moved += 1
            text[j] = f"    line: {nl}\n"
        else:
            same += 1
    per_file: dict[str, set] = {}
    for f, j, ln in entries:
        nl = maps[f].get(ln)
        if nl is not None and nl != ln:
            per_file.setdefault(f, set()).add(nl - ln)
    print(f"{len(entries)} entries: {moved} moved, {same} unchanged, {len(unresolved)} in changed blocks")
    for f, d in sorted(per_file.items()):
        print(f"  {f}: shifts {sorted(d)}")
    for f, ln in unresolved:
        print(f"  UNRESOLVED {f}:{ln}")
    if args.write:
        out = "".join(text)
        out = re.sub(r"^pinned_commit: \S+$", f"pinned_commit: {new_rev}", out, count=1, flags=re.M)
        YAML.write_text(out)
        print(f"wrote {YAML}")
    return 1 if unresolved else 0


if __name__ == "__main__":
    sys.exit(main())
