import json
from dataclasses import dataclass

from input_fields import fields, identifier
from rounds.comparisons import ComparisonStore
from rounds.packages import PackageRegistry
from rounds.tickets import verify_ticket


class HearingImportConflict(Exception):
    pass


@dataclass(frozen=True)
class ImportedHearing:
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

    @classmethod
    def from_record(cls, payload):
        base = ('receipt_id', 'request_id', 'round_id', 'desk_id', 'bundle_id', 'item_id')
        if 'comparison_id' in payload:
            optional = ('previous_receipt_id', 'handoff')
            present = base + ('comparison_id', 'step') + tuple(
                name for name in optional if name in payload)
            fields(payload, *present)
            comparison_id = identifier(payload['comparison_id'])
            step = payload['step']
            if type(step) is not int or step not in (1, 2):
                raise HearingImportConflict('comparison step must be 1 or 2')
            previous = payload.get('previous_receipt_id')
            if previous is not None:
                previous = identifier(previous)
            handoff = payload.get('handoff')
            if handoff is not None and not isinstance(handoff, dict):
                raise HearingImportConflict('handoff must be the original ticket object')
        else:
            fields(payload, *base)
            comparison_id = None
            step = None
            previous = None
            handoff = None
        return cls(
            *(identifier(payload[name]) for name in base),
            comparison_id, step, previous, handoff,
        )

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
    existing = {row['name'] for row in connection.execute('PRAGMA table_info(imported_hearings)')}
    for column, declaration in (
        ('comparison_id', 'TEXT'),
        ('step', 'INTEGER'),
        ('previous_receipt_id', 'TEXT'),
        ('handoff_json', 'TEXT'),
    ):
        if column not in existing:
            connection.execute(f'ALTER TABLE imported_hearings ADD COLUMN {column} {declaration}')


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
                comparison_id TEXT,
                step INTEGER,
                previous_receipt_id TEXT,
                handoff_json TEXT,
                UNIQUE (desk_id, request_id),
                FOREIGN KEY (round_id, desk_id) REFERENCES round_desks(round_id, desk_id)
            );
        ''')
        _ensure_columns(connection)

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
            INSERT INTO imported_hearings
                (receipt_id, request_id, round_id, desk_id, bundle_id, item_id,
                 comparison_id, step, previous_receipt_id, handoff_json)
            VALUES (:receipt_id, :request_id, :round_id, :desk_id, :bundle_id, :item_id,
                    :comparison_id, :step, :previous_receipt_id, :handoff_json)
        ''', {
            'receipt_id': hearing.receipt_id, 'request_id': hearing.request_id,
            'round_id': hearing.round_id, 'desk_id': hearing.desk_id,
            'bundle_id': hearing.bundle_id, 'item_id': hearing.item_id,
            'comparison_id': hearing.comparison_id, 'step': hearing.step,
            'previous_receipt_id': hearing.previous_receipt_id,
            'handoff_json': json.dumps(
                hearing.handoff, ensure_ascii=False) if hearing.handoff is not None else None,
        })
        return hearing

    def get(self, receipt_id):
        row = self.connection.execute(
            'SELECT * FROM imported_hearings WHERE receipt_id = ?', (receipt_id,)
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        handoff = json.loads(data['handoff_json']) if data.get('handoff_json') else None
        return ImportedHearing(
            data['receipt_id'], data['request_id'], data['round_id'], data['desk_id'],
            data['bundle_id'], data['item_id'], data.get('comparison_id'), data.get('step'),
            data.get('previous_receipt_id'), handoff,
        )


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
        comparison = ComparisonStore(connection).get(round_id)
        if hearing.comparison_id is not None:
            if comparison is None or hearing.comparison_id != comparison.comparison_id:
                raise HearingImportConflict('receipt does not belong to this round comparison')
            if bundle.comparison is None:
                raise HearingImportConflict('this desk did not receive a comparison package')
            if hearing.step == 2 and hearing.handoff is not None:
                if not verify_ticket(hearing.handoff, comparison.secret):
                    raise HearingImportConflict('handoff ticket signature does not verify')
                if hearing.handoff.get('comparison_id') != comparison.comparison_id:
                    raise HearingImportConflict('handoff belongs to another comparison')
        elif comparison is not None:
            raise HearingImportConflict('comparison rounds require comparison delivery records')
        return HearingImportStore(connection).insert(hearing)
