from dataclasses import dataclass

from input_fields import fields, identifier, text
from rounds.comparisons import ComparisonStore
from rounds.groups import RoundStore
from rounds.tickets import verify_ticket
from reviews.imports import HearingImportConflict, HearingImportStore


class ReviewEvidenceConflict(Exception):
    pass


@dataclass(frozen=True)
class ComparisonReview:
    review_id: str
    round_id: str
    comparison_id: str
    first_receipt_id: str
    second_receipt_id: str
    content: str

    def to_record(self):
        return {
            'review_id': self.review_id, 'round_id': self.round_id,
            'comparison_id': self.comparison_id,
            'receipt_ids': [self.first_receipt_id, self.second_receipt_id],
            'content': self.content,
        }


class ComparisonReviewStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS comparison_reviews (
                review_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES issued_rounds(round_id),
                comparison_id TEXT NOT NULL,
                first_receipt_id TEXT NOT NULL REFERENCES imported_hearings(receipt_id),
                second_receipt_id TEXT NOT NULL REFERENCES imported_hearings(receipt_id),
                content TEXT NOT NULL
            );
        ''')

    def insert(self, review):
        existing = self.get(review.review_id)
        if existing is not None:
            if existing != review:
                raise ReviewEvidenceConflict('review identifier already has different details')
            return existing
        self.connection.execute('''
            INSERT INTO comparison_reviews
                (review_id, round_id, comparison_id, first_receipt_id, second_receipt_id, content)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (review.review_id, review.round_id, review.comparison_id,
              review.first_receipt_id, review.second_receipt_id, review.content))
        return review

    def get(self, review_id):
        row = self.connection.execute(
            'SELECT * FROM comparison_reviews WHERE review_id = ?', (review_id,)
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        return ComparisonReview(
            data['review_id'], data['round_id'], data['comparison_id'],
            data['first_receipt_id'], data['second_receipt_id'], data['content'],
        )

    def all_for_round(self, round_id):
        rows = self.connection.execute(
            'SELECT review_id FROM comparison_reviews WHERE round_id = ? ORDER BY review_id',
            (round_id,),
        ).fetchall()
        return [self.get(row['review_id']) for row in rows]


def submit_comparison_review(connection, round_id, payload):
    fields(payload, 'review_id', 'receipt_ids', 'content')
    review_id = identifier(payload['review_id'])
    receipt_ids = payload['receipt_ids']
    content = text(payload['content'])
    if not isinstance(receipt_ids, list) or len(receipt_ids) != 2:
        raise HearingImportConflict('receipt_ids must contain two receipt identifiers')
    first_id, second_id = (identifier(value) for value in receipt_ids)
    if first_id == second_id:
        raise HearingImportConflict('the two receipts must differ')

    comparisons = ComparisonStore(connection)
    hearings = HearingImportStore(connection)
    reviews = ComparisonReviewStore(connection)
    rounds = RoundStore(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        comparison = comparisons.get(round_id)
        if comparison is None:
            raise ReviewEvidenceConflict('this round is not a comparison round')
        first = hearings.get(first_id)
        second = hearings.get(second_id)
        if first is None or second is None:
            raise ReviewEvidenceConflict('receipt has not been imported')
        for hearing in (first, second):
            if hearing.round_id != round_id or hearing.comparison_id != comparison.comparison_id:
                raise ReviewEvidenceConflict('receipt is from another comparison')
        if (first.step, second.step) != (1, 2):
            raise ReviewEvidenceConflict('receipts must be the first then the remaining step')
        if first.item_id == second.item_id:
            raise ReviewEvidenceConflict('the two hearings must cover different items')
        if second.previous_receipt_id != first.receipt_id:
            raise ReviewEvidenceConflict('the remaining hearing must follow the first hearing')
        first_seat = rounds.seat_for(round_id, first.desk_id)
        second_seat = rounds.seat_for(round_id, second.desk_id)
        if first_seat != 1 or second_seat not in (1, 2):
            raise ReviewEvidenceConflict('the hearings do not match the issued seats')
        if second_seat == 2:
            ticket = second.handoff
            if ticket is None:
                raise ReviewEvidenceConflict('a cross-desk hearing needs its handoff ticket')
            if not verify_ticket(ticket, comparison.secret):
                raise ReviewEvidenceConflict('the handoff ticket signature does not verify')
            if (ticket['round_id'], ticket['comparison_id']) != (round_id, comparison.comparison_id):
                raise ReviewEvidenceConflict('the handoff belongs to another comparison')
            if ticket['from_desk_id'] != first.desk_id or ticket['remaining_item_id'] != second.item_id:
                raise ReviewEvidenceConflict('the handoff does not match the actual transfer')
            if ticket['first_receipt_id'] != first.receipt_id:
                raise ReviewEvidenceConflict('the handoff does not match the first hearing')
        elif second.handoff is not None:
            raise ReviewEvidenceConflict('an on-desk hearing must not carry a handoff ticket')
        review = ComparisonReview(
            review_id, round_id, comparison.comparison_id, first_id, second_id, content,
        )
        return reviews.insert(review)
