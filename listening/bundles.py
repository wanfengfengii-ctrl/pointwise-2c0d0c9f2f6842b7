import json

from rounds.packages import AnonymousBundle


class BundleIdentityConflict(Exception):
    pass


class BundleStore:
    def __init__(self, connection, desk_id):
        self.connection = connection
        self.desk_id = desk_id

    @staticmethod
    def initialize(connection, desk_id):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS desk_identity (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                desk_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS loaded_bundles (
                round_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL UNIQUE,
                payload_json TEXT NOT NULL,
                UNIQUE (round_id, bundle_id)
            );
        ''')
        with connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT desk_id FROM desk_identity WHERE singleton = 1').fetchone()
            if row is None:
                connection.execute('INSERT INTO desk_identity VALUES (1, ?)', (desk_id,))
            elif row['desk_id'] != desk_id:
                raise BundleIdentityConflict('this database belongs to another desk')

    def load(self, bundle):
        if bundle.desk_id != self.desk_id:
            raise BundleIdentityConflict('bundle belongs to another desk')
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            existing = self.get_for_round(bundle.round_id)
            if existing is not None:
                if existing != bundle:
                    raise BundleIdentityConflict('a different bundle is already loaded for this round')
                return existing
            by_id = self.connection.execute(
                'SELECT round_id FROM loaded_bundles WHERE bundle_id = ?', (bundle.bundle_id,)
            ).fetchone()
            if by_id is not None:
                raise BundleIdentityConflict('bundle identifier is already bound to another round')
            self.connection.execute(
                'INSERT INTO loaded_bundles VALUES (?, ?, ?)',
                (bundle.round_id, bundle.bundle_id, json.dumps(bundle.to_payload())),
            )
        return bundle

    def get_for_round(self, round_id):
        row = self.connection.execute(
            'SELECT payload_json FROM loaded_bundles WHERE round_id = ?', (round_id,)
        ).fetchone()
        if row is None:
            return None
        return AnonymousBundle.from_payload(json.loads(row['payload_json']))
