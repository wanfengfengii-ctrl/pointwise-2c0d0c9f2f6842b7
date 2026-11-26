from dataclasses import dataclass


@dataclass(frozen=True)
class ListenRequest:
    request_id: str
    round_id: str
    item_id: str
    receipt_id: str


class RequestConflict(Exception):
    pass


def require_same_request(existing, round_id, item_id):
    if existing.round_id != round_id or existing.item_id != item_id:
        raise RequestConflict('request identifier already binds another round or item')


class RequestStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS listen_requests (
                request_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES loaded_bundles(round_id),
                item_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL UNIQUE REFERENCES listen_receipts(receipt_id)
            );
        ''')

    def get(self, request_id):
        row = self.connection.execute(
            'SELECT * FROM listen_requests WHERE request_id = ?', (request_id,)
        ).fetchone()
        return None if row is None else ListenRequest(**dict(row))

    def bind(self, request):
        self.connection.execute(
            'INSERT INTO listen_requests VALUES (?, ?, ?, ?)',
            (request.request_id, request.round_id, request.item_id, request.receipt_id),
        )
