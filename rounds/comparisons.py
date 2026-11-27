from dataclasses import dataclass


@dataclass(frozen=True)
class Comparison:
    round_id: str
    comparison_id: str
    secret: str


class ComparisonStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS round_comparisons (
                round_id TEXT PRIMARY KEY REFERENCES issued_rounds(round_id),
                comparison_id TEXT NOT NULL UNIQUE,
                secret TEXT NOT NULL
            );
        ''')

    def insert(self, comparison):
        self.connection.execute(
            'INSERT INTO round_comparisons VALUES (?, ?, ?)',
            (comparison.round_id, comparison.comparison_id, comparison.secret),
        )

    def get(self, round_id):
        row = self.connection.execute(
            'SELECT * FROM round_comparisons WHERE round_id = ?', (round_id,)
        ).fetchone()
        return None if row is None else Comparison(**dict(row))
