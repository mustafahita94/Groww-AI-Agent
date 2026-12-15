"""Rank clustered themes and select the top themes for the pulse."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from pulse.config import MAX_THEMES_LIMIT, MAX_TOP_THEMES, ThemeConfig
from pulse.models import ThemeSummary, ThemedReview


class RankError(ValueError):
    """Raised when theme ranking cannot produce a result."""


@dataclass(frozen=True)
class RankResult:
    ranked_themes: tuple[ThemeSummary, ...]
    top_themes: tuple[ThemeSummary, ...]


def _average_rating(reviews: list[ThemedReview]) -> float:
    ratings = [float(review.rating) for review in reviews if review.rating is not None]
    if not ratings:
        return 0.0
    return sum(ratings) / len(ratings)


def rank_themes(
    themed_reviews: list[ThemedReview] | tuple[ThemedReview, ...],
    themes: tuple[ThemeConfig, ...] | list[ThemeConfig],
    period_end: date,
    top_n: int = MAX_TOP_THEMES,
) -> RankResult:
    """Rank themes that received at least one cleaned review.

    score = mention_count + (negative_review_count * 1.5) + (recent_week_count * 0.5)
    Ties break by lower average rating, then by theme name.
    """

    if not themed_reviews:
        raise RankError("No themed reviews to rank")
    if top_n < 1:
        raise RankError("top_n must be at least 1")
    if top_n > MAX_TOP_THEMES:
        raise RankError("top_n must be at most 3")

    theme_by_id = {theme.id: theme for theme in themes}
    recent_start = period_end - timedelta(days=6)

    grouped: dict[str, list[ThemedReview]] = {}
    for review in themed_reviews:
        grouped.setdefault(review.theme_id, []).append(review)

    if len(grouped) > MAX_THEMES_LIMIT:
        raise RankError("ranked result contains more than 5 themes")

    total = len(themed_reviews)
    summaries: list[ThemeSummary] = []
    for theme_id, reviews in grouped.items():
        theme = theme_by_id.get(theme_id)
        name = theme.name if theme is not None else theme_id
        mention_count = len(reviews)
        negative_review_count = sum(
            1 for review in reviews if review.rating is not None and float(review.rating) <= 2
        )
        recent_week_count = sum(
            1
            for review in reviews
            if review.reviewed_at is not None and recent_start <= review.reviewed_at <= period_end
        )
        average_rating = _average_rating(reviews)
        score = mention_count + (negative_review_count * 1.5) + (recent_week_count * 0.5)
        summaries.append(
            ThemeSummary(
                theme_id=theme_id,
                name=name,
                mention_count=mention_count,
                share=mention_count / total,
                average_rating=average_rating,
                negative_review_count=negative_review_count,
                rank=0,
                recent_week_count=recent_week_count,
                score=score,
            )
        )

    summaries.sort(key=lambda item: (-item.score, item.average_rating, item.name))
    ranked = [
        ThemeSummary(
            theme_id=item.theme_id,
            name=item.name,
            mention_count=item.mention_count,
            share=item.share,
            average_rating=item.average_rating,
            negative_review_count=item.negative_review_count,
            rank=index,
            recent_week_count=item.recent_week_count,
            score=item.score,
        )
        for index, item in enumerate(summaries, start=1)
    ]

    top = tuple(ranked[: min(top_n, len(ranked))])
    return RankResult(ranked_themes=tuple(ranked), top_themes=top)
