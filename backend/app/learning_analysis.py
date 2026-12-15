"""Derived from already scoped trainings. No roster expansion or changes to grades."""
from collections import defaultdict

from .practice_pairing import comparison_rows


def practice_progress(states, lookup):
    by_id = {(s.owner_id, s.session_id): s for s in states if s.sealed and s.score_snapshot}
    groups = defaultdict(list)
    excluded = 0
    for child in by_id.values():
        if not child.practice_origin:
            continue
        parent = by_id.get((child.owner_id, child.practice_origin))
        if not parent or parent.case_id == child.case_id:
            continue
        try:
            rows = comparison_rows(lookup(parent.case_id, parent.case_version), parent.score_snapshot,
                                   lookup(child.case_id, child.case_version), child.score_snapshot)
        except KeyError:
            excluded += 1
            continue
        match = next((r for r in rows['comparable_items'] if r['item_id'] == child.practice_item), None)
        if not match or not match['current_max'] or not match['other_max']:
            excluded += 1
            continue
        groups[match['stage'], match['description']].append((child.owner_id,
            match['current_score'] / match['current_max'], match['other_score'] / match['other_max']))
    result = []
    for (stage, skill), pairs in sorted(groups.items()):
        result.append(dict(stage=stage, skill=skill, students=len({p[0] for p in pairs}), pairs=len(pairs),
                           before=round(sum(p[1] for p in pairs) / len(pairs), 4),
                           after=round(sum(p[2] for p in pairs) / len(pairs), 4),
                           improved=sum(p[2] > p[1] for p in pairs)))
    return dict(items=result, incomparable=excluded)
