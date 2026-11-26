import json
from dataclasses import dataclass

from catalog.materials import validate_frames
from input_fields import InputError, fields, identifier
from rounds.aliases import alias_rank


@dataclass(frozen=True)
class AnonymousItem:
    item_id: str
    sample_rate: int
    channels: int
    frames: tuple[tuple[int, ...], ...]

    @classmethod
    def from_payload(cls, payload):
        fields(payload, 'item_id', 'sample_rate', 'channels', 'frames')
        item_id = identifier(payload['item_id'])
        rate, channels = payload['sample_rate'], payload['channels']
        if type(rate) is not int or rate <= 0:
            raise InputError('sample_rate must be a positive integer')
        try:
            frames = validate_frames(payload['frames'], channels)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
        return cls(item_id, rate, channels, frames)

    def to_payload(self):
        return {
            'item_id': self.item_id, 'sample_rate': self.sample_rate,
            'channels': self.channels, 'frames': [list(frame) for frame in self.frames],
        }


@dataclass(frozen=True)
class AnonymousBundle:
    bundle_id: str
    round_id: str
    desk_id: str
    items: tuple[AnonymousItem, ...]

    @classmethod
    def from_payload(cls, payload):
        fields(payload, 'bundle_id', 'round_id', 'desk_id', 'items')
        raw_items = payload['items']
        if not isinstance(raw_items, list) or len(raw_items) != 2:
            raise InputError('an issued bundle contains two anonymous items')
        items = tuple(AnonymousItem.from_payload(item) for item in raw_items)
        try:
            ranks = tuple(alias_rank(item.item_id) for item in items)
        except ValueError as exc:
            raise InputError('unknown anonymous item in bundle') from exc
        if ranks != (0, 1):
            raise InputError('bundle items must occur once in issued order')
        return cls(identifier(payload['bundle_id']), identifier(payload['round_id']),
                   identifier(payload['desk_id']), items)

    def to_payload(self):
        return {
            'bundle_id': self.bundle_id, 'round_id': self.round_id, 'desk_id': self.desk_id,
            'items': [item.to_payload() for item in self.items],
        }

    def get_item(self, item_id):
        return next((item for item in self.items if item.item_id == item_id), None)


def make_bundle(bundle_id, round_id, desk_id, items):
    return AnonymousBundle(bundle_id, round_id, desk_id, tuple(items))


class PackageRegistry:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS issued_packages (
                bundle_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL,
                desk_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                UNIQUE (round_id, desk_id),
                FOREIGN KEY (round_id, desk_id) REFERENCES round_desks(round_id, desk_id)
            );
        ''')

    def insert(self, bundle):
        self.connection.execute(
            'INSERT INTO issued_packages VALUES (?, ?, ?, ?)',
            (bundle.bundle_id, bundle.round_id, bundle.desk_id, json.dumps(bundle.to_payload())),
        )

    def get_package(self, bundle_id):
        row = self.connection.execute(
            'SELECT payload_json FROM issued_packages WHERE bundle_id = ?', (bundle_id,)
        ).fetchone()
        if row is None:
            return None
        return AnonymousBundle.from_payload(json.loads(row['payload_json']))
