from dataclasses import dataclass

from reviews.entries import ReviewEntry, ReviewStore
from reviews.imports import ImportedHearing
from reviews.matching import ReviewEvidenceConflict, require_matching_hearing


class BookIncomplete(Exception):
    pass


@dataclass(frozen=True)
class ExpectedReview:
    review: ReviewEntry
    hearing: ImportedHearing


def resolve_expected_reviews(connection, round_id, expected_review_ids):
    store = ReviewStore(connection)
    resolved = []
    for review_id in expected_review_ids:
        review = store.get(review_id)
        if review is None or review.round_id != round_id:
            raise BookIncomplete(f'review {review_id} is missing from this round')
        try:
            hearing = require_matching_hearing(connection, round_id, review.item_id, review.receipt_id)
        except ReviewEvidenceConflict as exc:
            raise BookIncomplete(f'review {review_id} has no matching delivery') from exc
        resolved.append(ExpectedReview(review, hearing))
    return resolved
