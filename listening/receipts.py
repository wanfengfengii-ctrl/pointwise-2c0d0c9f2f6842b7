from dataclasses import dataclass
from uuid import uuid4
import json


@dataclass(frozen=True)
class ListenReceipt:
    receipt_id: str
    request_id: str
    round_id: str
    desk_id: str
    bundle_id: str
    item_id: str
    comparison_id: str | None = None
    step: int | None = None
    previous_receipt_id: str | None = None
    handoff: dict | None = None

    def to_record(self):
        record = {
            'receipt_id': self.receipt_id, 'request_id': self.request_id,
            'round_id': self.round_id, 'desk_id': self.desk_id,
            'bundle_id': self.bundle_id, 'item_id': self.item_id,
        }
        if self.comparison_id is not None:
            record['comparison_id'] = self.comparison_id
            record['step'] = self.step
        if self.previous_receipt_id is not None:
            record['previous_receipt_id'] = self.previous_receipt_id
        if self.handoff is not None:
            record['handoff'] = self.handoff
        return record


def _ensure_columns(connection):
    existing = {row['name'] for row in connection.execute('PRAGMA table_info(listen_receipts)')}
    for column, declaration in (
        ('comparison_id', 'TEXT'),
        ('step', 'INTEGER'),
        ('previous_receipt_id', 'TEXT'),
        ('handoff_json', 'TEXT'),
    ):
        if column not in existing:
            connection.execute(f'ALTER TABLE listen_receipts ADD COLUMN {column} {declaration}')


class ReceiptStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS listen_receipts (
                receipt_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                round_id TEXT NOT NULL,
                desk_id TEXT NOT NULL,
                bundle_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                comparison_id TEXT,
                step INTEGER,
                previous_receipt_id TEXT,
                handoff_json TEXT,
                FOREIGN KEY (round_id, bundle_id) REFERENCES loaded_bundles(round_id, bundle_id)
            );
        ''')
        _ensure_columns(connection)

    def record_delivery(self, request_id, bundle, item_id):
        receipt = ListenReceipt(
            'heard-' + uuid4().hex, request_id, bundle.round_id, bundle.desk_id,
            bundle.bundle_id, item_id,
        )
        self.connection.execute('''
            INSERT INTO listen_receipts
                (receipt_id, request_id, round_id, desk_id, bundle_id, item_id,
                 comparison_id, step, previous_receipt_id, handoff_json)
            VALUES (:receipt_id, :request_id, :round_id, :desk_id, :bundle_id, :item_id,
                    NULL, NULL, NULL, NULL)
        ''', receipt.to_record())
        return receipt

    def record_comparison(self, request_id, bundle, item_id, comparison_id, step,
                          previous_receipt_id=None, handoff=None):
        receipt = ListenReceipt(
            'heard-' + uuid4().hex, request_id, bundle.round_id, bundle.desk_id,
            bundle.bundle_id, item_id, comparison_id, step, previous_receipt_id, handoff,
        )
        self.connection.execute('''
            INSERT INTO listen_receipts
                (receipt_id, request_id, round_id, desk_id, bundle_id, item_id,
                 comparison_id, step, previous_receipt_id, handoff_json)
            VALUES (:receipt_id, :request_id, :round_id, :desk_id, :bundle_id, :item_id,
                    :comparison_id, :step, :previous_receipt_id, :handoff_json)
        ''', {
            'receipt_id': receipt.receipt_id, 'request_id': receipt.request_id,
            'round_id': receipt.round_id, 'desk_id': receipt.desk_id,
            'bundle_id': receipt.bundle_id, 'item_id': receipt.item_id,
            'comparison_id': comparison_id, 'step': step,
            'previous_receipt_id': previous_receipt_id,
            'handoff_json': json.dumps(handoff, ensure_ascii=False) if handoff is not None else None,
        })
        return receipt

    def get_by_id(self, receipt_id):
        row = self.connection.execute(
            'SELECT * FROM listen_receipts WHERE receipt_id = ?', (receipt_id,)
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        handoff = json.loads(data['handoff_json']) if data.get('handoff_json') else None
        return ListenReceipt(
            data['receipt_id'], data['request_id'], data['round_id'], data['desk_id'],
            data['bundle_id'], data['item_id'], data.get('comparison_id'), data.get('step'),
            data.get('previous_receipt_id'), handoff,
        )
