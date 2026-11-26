from input_fields import fields, identifier, text
from reviews.entries import ReviewEntry, ReviewStore
from reviews.matching import require_matching_hearing


def submit_review(connection, round_id, payload):
    fields(payload, 'review_id', 'item_id', 'receipt_id', 'content')
    review_id = identifier(payload['review_id'])
    item_id = identifier(payload['item_id'])
    receipt_id = identifier(payload['receipt_id'])
    content = text(payload['content'])
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        hearing = require_matching_hearing(connection, round_id, item_id, receipt_id)
        entry = ReviewEntry(review_id, hearing.round_id, hearing.item_id, hearing.receipt_id, content)
        return ReviewStore(connection).insert(entry)
