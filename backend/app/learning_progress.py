"""Student practice trends. Aggregate only sealed results, never raw case data."""
from collections import defaultdict
from statistics import mean

from pydantic import ValidationError

from .models import ScoreSnapshot


def effective_score(state, reviews):
    """Keep the sealed original immutable; unresolved scores are never final."""
    revisions = reviews.list(state.session_id, state.owner_id) if reviews else []
    return resolve_revisions(state, revisions)


def resolve_revisions(state, revisions):
    original = state.score_snapshot
    if not original or original.session_id != state.session_id:
        return None, False
    try:
        score = ScoreSnapshot.model_validate(revisions[-1].get("snapshot")) if revisions else original
    except ValidationError:
        # A legacy summary without item evidence must not break the entire
        # roster or silently reinstate a superseded grade.
        return original.model_copy(update={"status": "needs_review"}), False
    if (score.session_id != state.session_id or score.seal_seq != original.seal_seq
            or score.max_score != original.max_score
            or [(i.item_id, i.stage, i.max_score) for i in score.items] !=
               [(i.item_id, i.stage, i.max_score) for i in original.items]):
        return original.model_copy(update={"status": "needs_review"}), False
    return score, bool(revisions)


def learning_progress(states, owner, reviews, is_practice):
    series = defaultdict(list)
    count = reviewed = 0
    for state in states:
        if state.owner_id != owner or not state.sealed or not state.score_snapshot:
            continue
        if not is_practice(state):
            continue
        original = state.score_snapshot
        score, adjudicated = effective_score(state, reviews)
        if not score or score.status != "complete":
            continue
        totals = defaultdict(lambda: [0., 0.])
        for item in score.items:
            if item.max_score > 0:
                totals[item.stage][0] += item.score
                totals[item.stage][1] += item.max_score
        if totals:
            count += 1
            reviewed += adjudicated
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
