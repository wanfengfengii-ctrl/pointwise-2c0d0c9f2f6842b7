from dataclasses import dataclass

from input_fields import fields, identifier
from rounds.packages import PackageRegistry


@dataclass(frozen=True)
class ImportedHearing:
    receipt_id: str
    request_id: str
    round_id: str
    desk_id: str
    bundle_id: str
    item_id: str

    @classmethod
    def from_record(cls, payload):
        names = ('receipt_id', 'request_id', 'round_id', 'desk_id', 'bundle_id', 'item_id')
        fields(payload, *names)
        return cls(*(identifier(payload[name]) for name in names))

    def to_record(self):
        return {
            'receipt_id': self.receipt_id, 'request_id': self.request_id,
            'round_id': self.round_id, 'desk_id': self.desk_id,
            'bundle_id': self.bundle_id, 'item_id': self.item_id,
        }


class HearingImportConflict(Exception):
    pass


class HearingImportStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS imported_hearings (
                receipt_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                round_id TEXT NOT NULL,
                desk_id TEXT NOT NULL,
                bundle_id TEXT NOT NULL REFERENCES issued_packages(bundle_id),
                item_id TEXT NOT NULL,
                UNIQUE (desk_id, request_id),
                FOREIGN KEY (round_id, desk_id) REFERENCES round_desks(round_id, desk_id)
            );
        ''')

    def insert(self, hearing):
        existing = self.get(hearing.receipt_id)
        if existing is not None:
            if existing != hearing:
                raise HearingImportConflict('receipt identifier has conflicting delivery data')
            return existing
        bound = self.connection.execute(
            'SELECT receipt_id FROM imported_hearings WHERE desk_id = ? AND request_id = ?',
            (hearing.desk_id, hearing.request_id),
        ).fetchone()
        if bound is not None:
            raise HearingImportConflict('desk request already refers to another receipt')
        self.connection.execute('''
            INSERT INTO imported_hearings (receipt_id, request_id, round_id, desk_id, bundle_id, item_id)
            VALUES (:receipt_id, :request_id, :round_id, :desk_id, :bundle_id, :item_id)
        ''', hearing.to_record())
        return hearing

    def get(self, receipt_id):
        row = self.connection.execute(
            'SELECT * FROM imported_hearings WHERE receipt_id = ?', (receipt_id,)
        ).fetchone()
        return None if row is None else ImportedHearing(**dict(row))


def import_hearing(connection, round_id, record):
    hearing = ImportedHearing.from_record(record)
    if hearing.round_id != round_id:
        raise HearingImportConflict('receipt belongs to a different round')
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        bundle = PackageRegistry(connection).get_package(hearing.bundle_id)
        if bundle is None or (bundle.round_id, bundle.desk_id) != (round_id, hearing.desk_id):
            raise HearingImportConflict('receipt does not match an issued package for this desk and round')
        if bundle.get_item(hearing.item_id) is None:
            raise HearingImportConflict('receipt item is absent from its issued package')
        return HearingImportStore(connection).insert(hearing)
