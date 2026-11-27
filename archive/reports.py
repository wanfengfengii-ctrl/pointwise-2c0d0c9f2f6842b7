from archive.history import BookHistory, BookSnapshot
from archive.ordering import order_book_rows
from archive.readiness import (
    BookIncomplete,
    resolve_round_reviews,
)
from input_fields import InputError, fields, identifier
from rounds.comparisons import ComparisonStore
from rounds.groups import RoundStore
from rounds.source_map import SourceMap


class BookIdentityConflict(Exception):
    pass


def _comparison_row(connection, round_id, expected):
    sources = SourceMap(connection)
    hearings = []
    for hearing in expected.hearings:
        source = sources.get_source(round_id, hearing.item_id)
        if source is None:
            raise BookIncomplete(f'item {hearing.item_id} has no issued source')
        seat = RoundStore(connection).seat_for(round_id, hearing.desk_id)
        hearings.append({
            'seat': seat,
            'receipt': hearing.to_record(),
            'source': source.to_record(),
        })
    return {'review': expected.review.to_record(), 'hearings': hearings}


def _standard_row(connection, round_id, seat, expected):
    sources = SourceMap(connection)
    item_id = expected.review.item_id
    source = sources.get_source(round_id, item_id)
    if source is None:
        raise BookIncomplete(f'item {item_id} has no issued source')
    return {
        'seat': seat, 'item_id': item_id, 'review': expected.review.to_record(),
        'receipt': expected.hearing.to_record(), 'source': source.to_record(),
    }


def compile_book(connection, round_id, payload):
    fields(payload, 'book_id', 'expected_review_ids')
    book_id = identifier(payload['book_id'])
    ids = payload['expected_review_ids']
    if not isinstance(ids, list) or not ids:
        raise InputError('expected_review_ids must be a nonempty array')
    expected_ids = tuple(sorted(identifier(review_id) for review_id in ids))
    if len(set(expected_ids)) != len(expected_ids):
        raise InputError('expected_review_ids must not contain duplicates')

    history = BookHistory(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = history.get_book(book_id)
        if existing is not None:
            if (existing.round_id, existing.expected_review_ids) != (round_id, expected_ids):
                raise BookIdentityConflict('book identifier already has a different round or checklist')
            return existing

        expected = resolve_round_reviews(connection, round_id, expected_ids)
        is_comparison = ComparisonStore(connection).get(round_id) is not None
        if is_comparison:
            rows = tuple(_comparison_row(connection, round_id, entry) for entry in expected)
        else:
            rows = tuple(
                _standard_row(connection, round_id, seat, entry)
                for seat, entry in order_book_rows(connection, round_id, expected)
            )
        book = BookSnapshot(book_id, round_id, expected_ids, rows)
        history.save_snapshot(book)
    return book
