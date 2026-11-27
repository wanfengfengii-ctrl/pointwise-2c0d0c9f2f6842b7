import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ListenRequest:
    request_id: str
    round_id: str
    item_id: str
    receipt_id: str
    handoff: dict | None = None


class RequestConflict(Exception):
    pass


def require_same_request(existing, round_id, item_id, handoff=None):
    if existing.round_id != round_id or existing.item_id != item_id:
        raise RequestConflict('request identifier already binds another round or item')
    if (existing.handoff or None) != (handoff or None):
        raise RequestConflict('request identifier already binds another handoff ticket')


def _ensure_columns(connection):
    existing = {row['name'] for row in connection.execute('PRAGMA table_info(listen_requests)')}
    if 'handoff_json' not in existing:
        connection.execute('ALTER TABLE listen_requests ADD COLUMN handoff_json TEXT')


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
                receipt_id TEXT NOT NULL UNIQUE REFERENCES listen_receipts(receipt_id),
                handoff_json TEXT
            );
        ''')
        _ensure_columns(connection)

    def get(self, request_id):
        row = self.connection.execute(
            'SELECT * FROM listen_requests WHERE request_id = ?', (request_id,)
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        handoff = json.loads(data['handoff_json']) if data.get('handoff_json') else None
        return ListenRequest(data['request_id'], data['round_id'], data['item_id'],
                             data['receipt_id'], handoff)

    def bind(self, request):
        self.connection.execute(
            'INSERT INTO listen_requests (request_id, round_id, item_id, receipt_id, handoff_json) '
            'VALUES (?, ?, ?, ?, ?)',
            (request.request_id, request.round_id, request.item_id, request.receipt_id,
             json.dumps(request.handoff, ensure_ascii=False) if request.handoff is not None else None),
        )
