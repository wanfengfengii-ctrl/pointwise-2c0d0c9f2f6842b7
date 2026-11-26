from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True)
class ListenReceipt:
    receipt_id: str
    request_id: str
    round_id: str
    desk_id: str
    bundle_id: str
    item_id: str

    def to_record(self):
        return {
            'receipt_id': self.receipt_id, 'request_id': self.request_id,
            'round_id': self.round_id, 'desk_id': self.desk_id,
            'bundle_id': self.bundle_id, 'item_id': self.item_id,
        }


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
                FOREIGN KEY (round_id, bundle_id) REFERENCES loaded_bundles(round_id, bundle_id)
            );
        ''')

    def record_delivery(self, request_id, bundle, item_id):
        receipt = ListenReceipt(
            'heard-' + uuid4().hex, request_id, bundle.round_id, bundle.desk_id,
            bundle.bundle_id, item_id,
        )
        self.connection.execute('''
            INSERT INTO listen_receipts (receipt_id, request_id, round_id, desk_id, bundle_id, item_id)
            VALUES (:receipt_id, :request_id, :round_id, :desk_id, :bundle_id, :item_id)
        ''', receipt.to_record())
        return receipt

    def get_by_id(self, receipt_id):
        row = self.connection.execute(
            'SELECT * FROM listen_receipts WHERE receipt_id = ?', (receipt_id,)
        ).fetchone()
        return None if row is None else ListenReceipt(**dict(row))
