import json
from dataclasses import dataclass

from catalog.materials import SourceMaterial
from catalog.segments import SampleSegment


@dataclass(frozen=True)
class TakeRevision:
    take_id: str
    revision_id: str
    script_id: str
    sample_rate: int
    channels: int
    segment: SampleSegment
    material: SourceMaterial


class TakeCatalog:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS takes (
                take_id TEXT PRIMARY KEY,
                script_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS source_materials (
                source_ref TEXT PRIMARY KEY,
                sample_rate TEXT NOT NULL,
                channels INTEGER NOT NULL CHECK (channels > 0),
                frames_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS take_revisions (
                revision_id TEXT PRIMARY KEY,
                take_id TEXT NOT NULL REFERENCES takes(take_id),
                source_ref TEXT NOT NULL REFERENCES source_materials(source_ref),
                start_frame INTEGER NOT NULL CHECK (start_frame >= 0),
                end_frame INTEGER NOT NULL CHECK (end_frame > start_frame)
            );
        ''')

    def insert(self, revision):
        existing = self.get_revision(revision.revision_id)
        if existing is not None:
            if existing != revision:
                raise ValueError('revision already refers to different recording data')
            return existing

        take = self.connection.execute(
            'SELECT script_id FROM takes WHERE take_id = ?', (revision.take_id,)
        ).fetchone()
        if take is None:
            self.connection.execute(
                'INSERT INTO takes (take_id, script_id) VALUES (?, ?)',
                (revision.take_id, revision.script_id),
            )
        elif take['script_id'] != revision.script_id:
            raise ValueError('recording already belongs to another script')

        source_ref = revision.material.source_ref
        source_data = (
            str(revision.sample_rate), revision.channels,
            json.dumps(revision.material.frames, separators=(',', ':')),
        )
        original = self.connection.execute(
            'SELECT sample_rate, channels, frames_json FROM source_materials WHERE source_ref = ?',
            (source_ref,),
        ).fetchone()
        if original is None:
            self.connection.execute(
                'INSERT INTO source_materials VALUES (?, ?, ?, ?)', (source_ref, *source_data)
            )
        elif tuple(original) != source_data:
            raise ValueError('original reference already denotes different samples or parameters')

        self.connection.execute(
            'INSERT INTO take_revisions VALUES (?, ?, ?, ?, ?)',
            (revision.revision_id, revision.take_id, source_ref,
             revision.segment.start, revision.segment.end),
        )
        return revision

    def get_revision(self, revision_id):
        row = self.connection.execute('''
            SELECT r.revision_id, r.take_id, t.script_id, r.source_ref,
                   r.start_frame, r.end_frame, s.sample_rate, s.channels, s.frames_json
              FROM take_revisions AS r
              JOIN takes AS t USING (take_id)
              JOIN source_materials AS s USING (source_ref)
             WHERE r.revision_id = ?
        ''', (revision_id,)).fetchone()
        if row is None:
            return None
        frames = tuple(tuple(frame) for frame in json.loads(row['frames_json']))
        return TakeRevision(
            row['take_id'], row['revision_id'], row['script_id'], int(row['sample_rate']),
            row['channels'], SampleSegment(row['start_frame'], row['end_frame']),
            SourceMaterial(row['source_ref'], frames),
        )
