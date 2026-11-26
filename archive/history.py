import json
from dataclasses import dataclass


@dataclass(frozen=True)
class BookSnapshot:
    book_id: str
    round_id: str
    expected_review_ids: tuple[str, ...]
    rows: tuple[dict, ...]

    def to_payload(self):
        return {
            'book_id': self.book_id, 'round_id': self.round_id,
            'expected_review_ids': list(self.expected_review_ids), 'rows': list(self.rows),
        }


class BookHistory:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES issued_rounds(round_id),
                snapshot_json TEXT NOT NULL
            );
        ''')

    def save_snapshot(self, snapshot):
        self.connection.execute(
            'INSERT INTO books VALUES (?, ?, ?)',
            (snapshot.book_id, snapshot.round_id, json.dumps(snapshot.to_payload(), ensure_ascii=False)),
        )

    def get_book(self, book_id):
        row = self.connection.execute(
            'SELECT snapshot_json FROM books WHERE book_id = ?', (book_id,)
        ).fetchone()
        if row is None:
            return None
        snapshot = json.loads(row['snapshot_json'])
        return BookSnapshot(snapshot['book_id'], snapshot['round_id'],
                            tuple(snapshot['expected_review_ids']), tuple(snapshot['rows']))
