import json

from input_fields import fields, identifier
from rounds.tickets import sign_ticket, verify_ticket


class HandoffConflict(Exception):
    pass


class HandoffStore:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def initialize(connection):
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS desk_handoffs (
                handoff_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL,
                comparison_id TEXT NOT NULL,
                first_receipt_id TEXT NOT NULL,
                first_item_id TEXT NOT NULL,
                remaining_item_id TEXT NOT NULL,
                ticket_json TEXT NOT NULL
            );
        ''')

    def get(self, handoff_id):
        row = self.connection.execute(
            'SELECT * FROM desk_handoffs WHERE handoff_id = ?', (handoff_id,)
        ).fetchone()
        return None if row is None else dict(row)

    def get_for_round(self, round_id):
        rows = self.connection.execute(
            'SELECT * FROM desk_handoffs WHERE round_id = ?', (round_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def create(self, *, handoff_id, round_id, comparison_id, first_receipt_id,
               first_item_id, remaining_item_id, desk_id, bundle_id, secret):
        existing = self.get(handoff_id)
        if existing is not None:
            if existing['round_id'] != round_id:
                raise HandoffConflict('handoff identifier already binds another round')
            raise HandoffConflict('handoff identifier is already open for this round')
        ticket_body = {
            'handoff_id': handoff_id,
            'round_id': round_id,
            'comparison_id': comparison_id,
            'from_desk_id': desk_id,
            'bundle_id': bundle_id,
            'first_receipt_id': first_receipt_id,
            'first_item_id': first_item_id,
            'remaining_item_id': remaining_item_id,
        }
        ticket = sign_ticket(ticket_body, secret)
        self.connection.execute('''
            INSERT INTO desk_handoffs
                (handoff_id, round_id, comparison_id, first_receipt_id, first_item_id,
                 remaining_item_id, ticket_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (handoff_id, round_id, comparison_id, first_receipt_id, first_item_id,
              remaining_item_id, json.dumps(ticket, ensure_ascii=False)))
        return ticket


def validate_ticket_payload(ticket):
    if not isinstance(ticket, dict):
        raise HandoffConflict('handoff must be the original ticket object')
    names = ('handoff_id', 'round_id', 'comparison_id', 'from_desk_id', 'bundle_id',
             'first_receipt_id', 'first_item_id', 'remaining_item_id', 'signature')
    try:
        fields(ticket, *names)
        for name in names[:-1]:
            identifier(ticket[name])
    except Exception as exc:
        raise HandoffConflict('handoff ticket is malformed') from exc
    return ticket


def check_ticket(ticket, *, secret, round_id, comparison_id, desk_id, item_id):
    validate_ticket_payload(ticket)
    if not verify_ticket(ticket, secret):
        raise HandoffConflict('handoff ticket signature does not verify')
    if ticket['round_id'] != round_id:
        raise HandoffConflict('handoff belongs to another round')
    if ticket['comparison_id'] != comparison_id:
        raise HandoffConflict('handoff belongs to another comparison')
    if ticket['from_desk_id'] == desk_id:
        raise HandoffConflict('handoff ticket is for a different desk')
    if ticket['remaining_item_id'] != item_id:
        raise HandoffConflict('handoff covers a different remaining item')
