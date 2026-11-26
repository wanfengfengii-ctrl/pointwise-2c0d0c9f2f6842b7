from archive.readiness import BookIncomplete, ExpectedReview
from rounds.aliases import alias_rank
from rounds.groups import RoundStore


def order_book_rows(connection, round_id, reviews: list[ExpectedReview]):
    rounds = RoundStore(connection)
    seated = []
    for expected in reviews:
        seat = rounds.seat_for(round_id, expected.hearing.desk_id)
        if seat is None:
            raise BookIncomplete('a reviewed delivery has no issued seat')
        seated.append((seat, expected))
    return sorted(seated, key=lambda row: (
        row[0], alias_rank(row[1].review.item_id), row[1].review.review_id,
    ))
