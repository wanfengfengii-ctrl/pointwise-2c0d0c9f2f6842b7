from dataclasses import dataclass

from reviews.comparisons import ComparisonReview, ComparisonReviewStore
from reviews.entries import ReviewEntry, ReviewStore
from reviews.imports import HearingImportStore, ImportedHearing
from reviews.matching import ReviewEvidenceConflict, require_matching_hearing
from rounds.comparisons import ComparisonStore
from rounds.groups import RoundStore


class BookIncomplete(Exception):
    pass


@dataclass(frozen=True)
class ExpectedReview:
    review: ReviewEntry
    hearing: ImportedHearing


@dataclass(frozen=True)
class ExpectedComparisonReview:
    review: ComparisonReview
    hearings: tuple[ImportedHearing, ImportedHearing]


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


def resolve_expected_comparison_reviews(connection, round_id, expected_review_ids):
    store = ComparisonReviewStore(connection)
    hearings_store = HearingImportStore(connection)
    rounds = RoundStore(connection)
    resolved = []
    for review_id in expected_review_ids:
        review = store.get(review_id)
        if review is None or review.round_id != round_id:
            raise BookIncomplete(f'review {review_id} is missing from this round')
        hearings = tuple(hearings_store.get(receipt_id)
                         for receipt_id in (review.first_receipt_id, review.second_receipt_id))
        if any(hearing is None for hearing in hearings):
            raise BookIncomplete(f'review {review_id} has no matching delivery')
        for hearing in hearings:
            if hearing.round_id != round_id:
                raise BookIncomplete(f'review {review_id} has no matching delivery')
            if rounds.seat_for(round_id, hearing.desk_id) is None:
                raise BookIncomplete('a reviewed delivery has no issued seat')
        if (hearings[0].step, hearings[1].step) != (1, 2):
            raise BookIncomplete(f'review {review_id} hearings are out of order')
        if hearings[1].previous_receipt_id != hearings[0].receipt_id:
            raise BookIncomplete(f'review {review_id} hearings are not consecutive')
        resolved.append(ExpectedComparisonReview(review, hearings))
    return resolved


def resolve_round_reviews(connection, round_id, expected_review_ids):
    if ComparisonStore(connection).get(round_id) is not None:
        return resolve_expected_comparison_reviews(connection, round_id, expected_review_ids)
    return resolve_expected_reviews(connection, round_id, expected_review_ids)
