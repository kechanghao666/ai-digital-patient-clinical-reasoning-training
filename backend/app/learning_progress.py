"""Student practice trends. Aggregate only sealed results, never raw case data."""
from collections import defaultdict
from statistics import mean

from .models import ScoreSnapshot


def learning_progress(states, owner, reviews, is_practice):
    series = defaultdict(list)
    count = reviewed = 0
    for state in states:
        if state.owner_id != owner or not state.sealed or not state.score_snapshot:
            continue
        if not is_practice(state):
            continue
        original = state.score_snapshot
        revisions = reviews.list(state.session_id, owner)
        score = ScoreSnapshot.model_validate(revisions[-1]["snapshot"]) if revisions else original
        if score.status == "failed" or score.session_id != state.session_id:
            continue
        totals = defaultdict(lambda: [0., 0.])
        for item in score.items:
            if item.max_score > 0:
                totals[item.stage][0] += item.score
                totals[item.stage][1] += item.max_score
        if totals:
            count += 1
            reviewed += bool(revisions)
        for stage, (points, maximum) in totals.items():
            series[stage].append((original.generated_at.timestamp(), state.session_id, points / maximum))

    def average(rows):
        return round(mean(r[2] for r in rows), 4) if rows else None

    stages = []
    for stage, rows in series.items():
        rows.sort(reverse=True)
        size = min(5, max(1, len(rows) // 2))
        recent, earlier = rows[:size], rows[size:size * 2]
        stages.append(dict(stage=stage, count=len(rows), recent=average(recent), previous=average(earlier),
                           window=size, overall=average(rows),
                           review_id=next((sid for _, sid, ratio in recent if ratio < 1), None)))
    return dict(count=count, reviewed=reviewed, stages=sorted(stages, key=lambda s: (s["recent"], s["stage"])))
