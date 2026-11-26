from dataclasses import dataclass


@dataclass(frozen=True)
class FrozenSource:
    round_id: str
    item_id: str
    take_id: str
    revision_id: str
    script_id: str
    source_ref: str
    sample_rate: int
    channels: int
    start: int
    end: int

    def to_record(self):
        return {
            'take_id': self.take_id, 'revision_id': self.revision_id,
            'script_id': self.script_id, 'source_ref': self.source_ref,
            'sample_rate': self.sample_rate, 'channels': self.channels,
            'segment': {'start': self.start, 'end': self.end},
        }


class SourceMap:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS round_sources (
                round_id TEXT NOT NULL REFERENCES issued_rounds(round_id),
                item_id TEXT NOT NULL,
                take_id TEXT NOT NULL,
                revision_id TEXT NOT NULL REFERENCES take_revisions(revision_id),
                script_id TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                sample_rate TEXT NOT NULL,
                channels INTEGER NOT NULL,
                start_frame INTEGER NOT NULL,
                end_frame INTEGER NOT NULL,
                PRIMARY KEY (round_id, item_id)
            );
        ''')

    def insert_round_sources(self, sources):
        self.connection.executemany(
            'INSERT INTO round_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [(source.round_id, source.item_id, source.take_id, source.revision_id,
              source.script_id, source.source_ref, str(source.sample_rate), source.channels,
              source.start, source.end) for source in sources],
        )

    def get_source(self, round_id, item_id):
        row = self.connection.execute(
            'SELECT * FROM round_sources WHERE round_id = ? AND item_id = ?', (round_id, item_id)
        ).fetchone()
        if row is None:
            return None
        return FrozenSource(
            round_id, item_id, row['take_id'], row['revision_id'], row['script_id'],
            row['source_ref'], int(row['sample_rate']), row['channels'],
            row['start_frame'], row['end_frame'],
        )
