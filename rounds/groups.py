from dataclasses import dataclass


@dataclass(frozen=True)
class DeskAssignment:
    desk_id: str
    seat: int


@dataclass(frozen=True)
class IssuedRound:
    round_id: str
    desks: tuple[DeskAssignment, ...]


class RoundStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS issued_rounds (round_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS round_desks (
                round_id TEXT NOT NULL REFERENCES issued_rounds(round_id),
                desk_id TEXT NOT NULL,
                seat INTEGER NOT NULL CHECK (seat IN (1, 2)),
                PRIMARY KEY (round_id, desk_id),
                UNIQUE (round_id, seat)
            );
        ''')

    def insert(self, issued):
        self.connection.execute('INSERT INTO issued_rounds VALUES (?)', (issued.round_id,))
        self.connection.executemany(
            'INSERT INTO round_desks VALUES (?, ?, ?)',
            [(issued.round_id, desk.desk_id, desk.seat) for desk in issued.desks],
        )

    def get_round(self, round_id):
        existing = self.connection.execute(
            'SELECT round_id FROM issued_rounds WHERE round_id = ?', (round_id,)
        ).fetchone()
        if existing is None:
            return None
        rows = self.connection.execute(
            'SELECT desk_id, seat FROM round_desks WHERE round_id = ? ORDER BY seat', (round_id,)
        )
        desks = tuple(DeskAssignment(row['desk_id'], row['seat']) for row in rows)
        return IssuedRound(round_id, desks)

    def seat_for(self, round_id, desk_id):
        row = self.connection.execute(
            'SELECT seat FROM round_desks WHERE round_id = ? AND desk_id = ?', (round_id, desk_id)
        ).fetchone()
        return None if row is None else row['seat']
