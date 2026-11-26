from archive.history import BookHistory, BookSnapshot
from archive.ordering import order_book_rows
from archive.readiness import BookIncomplete, resolve_expected_reviews
from input_fields import InputError, fields, identifier
from rounds.source_map import SourceMap


class BookIdentityConflict(Exception):
    pass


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
    sources = SourceMap(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = history.get_book(book_id)
        if existing is not None:
            if (existing.round_id, existing.expected_review_ids) != (round_id, expected_ids):
                raise BookIdentityConflict('book identifier already has a different round or checklist')
            return existing

        expected = resolve_expected_reviews(connection, round_id, expected_ids)
        rows = []
        for seat, entry in order_book_rows(connection, round_id, expected):
            item_id = entry.review.item_id
            source = sources.get_source(round_id, item_id)
            if source is None:
                raise BookIncomplete(f'item {item_id} has no issued source')
            rows.append({
                'seat': seat, 'item_id': item_id, 'review': entry.review.to_record(),
                'receipt': entry.hearing.to_record(), 'source': source.to_record(),
            })
        book = BookSnapshot(book_id, round_id, expected_ids, tuple(rows))
        history.save_snapshot(book)
    return book
