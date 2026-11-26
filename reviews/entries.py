from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewEntry:
    review_id: str
    round_id: str
    item_id: str
    receipt_id: str
    content: str

    def to_record(self):
        return {
            'review_id': self.review_id, 'round_id': self.round_id, 'item_id': self.item_id,
            'receipt_id': self.receipt_id, 'content': self.content,
        }


class ReviewIdentityConflict(Exception):
    pass


class ReviewStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES issued_rounds(round_id),
                item_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL REFERENCES imported_hearings(receipt_id),
                content TEXT NOT NULL
            );
        ''')

    def insert(self, review):
        existing = self.get(review.review_id)
        if existing is not None:
            if existing != review:
                raise ReviewIdentityConflict('review identifier already has different details')
            return existing
        self.connection.execute('''
            INSERT INTO reviews (review_id, round_id, item_id, receipt_id, content)
            VALUES (:review_id, :round_id, :item_id, :receipt_id, :content)
        ''', review.to_record())
        return review

    def get(self, review_id):
        row = self.connection.execute('SELECT * FROM reviews WHERE review_id = ?', (review_id,)).fetchone()
        return None if row is None else ReviewEntry(**dict(row))
