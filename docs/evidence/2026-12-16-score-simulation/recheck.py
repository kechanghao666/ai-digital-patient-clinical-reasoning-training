"""Check the two role-play runs without importing the scoring engine."""
import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGES = {"病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"}


def read(folder, name):
    with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def verify(folder):
    def key(r):
        return r["同学"], r["病例版本"], r["环节"]

    grades = read(folder, "量表评分")
    system = read(folder, "系统评分")
    pairs = read(folder, "分项对照")
    report = read(folder, "评分汇总")
    a = {key(r): (r["训练编号"], Decimal(r["量表分"])) for r in grades}
    b = {key(r): (r["训练编号"], Decimal(r["系统分"])) for r in system}
    assert len(grades) == len(system) == len(pairs) == len(a) == 15
    assert a.keys() == b.keys() == {key(r) for r in pairs}
    assert len(report) == 4 and len({r["同学"] for r in report[:-1]}) == 3
    sessions = set()
    for row in report[:-1]:
        subset = [p for p in pairs if key(p)[:2] == (row["同学"], row["病例版本"])]
        assert {p["环节"] for p in subset} == STAGES
        session, = {a[key(p)][0] for p in subset}
        assert session and session not in sessions
        sessions.add(session)
        for p in subset:
            x, y = Decimal(p["老师一"]), Decimal(p["系统分"])
            assert (session, x) == a[key(p)] and (session, y) == b[key(p)]
            assert 0 <= min(x, y) <= max(x, y) <= Decimal(p["满分"])
            assert p["是否一致"] == ("是" if x == y else "否")
        check_totals(row, subset)
    check_totals(report[-1], pairs)
    print(folder.name, report[-1]["一致项数"], "/", len(pairs), report[-1]["一致率"])
    return sessions


def check_totals(row, pairs):
    agreed = sum(p["是否一致"] == "是" for p in pairs)
    for col in ("老师一", "系统分", "满分"):
        assert Decimal(row[col]) == sum(Decimal(p[col]) for p in pairs)
    assert int(row["一致项数"]) == agreed and int(row["分项数"]) == len(pairs)
    assert row["一致率"] == f"{agreed / len(pairs):.2%}"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    first = verify(ROOT / "第一轮")
    second = verify(ROOT / "第二轮")
    assert first.isdisjoint(second)
