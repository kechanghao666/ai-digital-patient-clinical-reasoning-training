"""Exchange synthetic teaching backups in both directions with a trusted local release."""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(root, *args):
    subprocess.run([sys.executable, "-X", "utf8", "scripts/restore_drill.py", *args],
                   cwd=root, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--baseline", default="0b7c7ac")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    ref = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                   args.baseline + "^{commit}"], cwd=ROOT, text=True).strip()
    results = {"baseline": ref, "synthetic": True}
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp)
        archive = old / "release.zip"
        subprocess.run(["git", "archive", "-o", archive, ref, "backend", "cases", "knowledge",
                        "scripts/restore_drill.py", "web/dist"], cwd=ROOT, check=True)
        with zipfile.ZipFile(archive) as source:
            source.extractall(old)
        for direction, producer, consumer in [("upgrade", old, ROOT), ("rollback", ROOT, old)]:
            build = out / (direction + "-build")
            check = out / direction
            run(producer, "build", build)
            run(consumer, "verify", check, "--backup", build / "backup", "--compare", build / "compare.json")
            report = json.loads((check / "report.json").read_text(encoding="utf8"))
            results[direction] = [{k: row[k] for k in ("name", "ok")} for row in report["http_checks"]]
    (out / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
