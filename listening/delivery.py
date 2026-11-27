import json
from dataclasses import dataclass

from listening.bundles import BundleStore
from listening.handoffs import HandoffConflict, HandoffStore, check_ticket
from listening.receipts import ListenReceipt, ReceiptStore
from listening.requests import ListenRequest, RequestStore, require_same_request
from rounds.packages import AnonymousItem


class ListeningItemNotFound(Exception):
    pass


class ComparisonConflict(Exception):
    pass


@dataclass(frozen=True)
class DeliveryResult:
    item: AnonymousItem
    receipt: ListenReceipt

    def to_payload(self):
        return {'item': self.item.to_payload(), 'receipt': self.receipt.to_record()}


def _comparison_receipts(receipts, round_id, comparison_id):
    rows = receipts.connection.execute('''
        SELECT * FROM listen_receipts
         WHERE round_id = ? AND comparison_id = ?
         ORDER BY step
    ''', (round_id, comparison_id)).fetchall()
    return [ReceiptStore(receipts.connection).get_by_id(row['receipt_id']) for row in rows]


def deliver_listening(connection, desk_id, round_id, request_id, item_id, handoff=None):
    bundles = BundleStore(connection, desk_id)
    requests = RequestStore(connection)
    receipts = ReceiptStore(connection)
    handoffs = HandoffStore(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = requests.get(request_id)
        if existing is not None:
            require_same_request(existing, round_id, item_id, handoff)
        bundle = bundles.get_for_round(round_id)
        if bundle is None:
            raise ListeningItemNotFound('no loaded bundle for this round')
        item = bundle.get_item(item_id)
        if item is None:
            raise ListeningItemNotFound('unknown anonymous item')
        comparison = bundle.comparison
        if comparison is None:
            if handoff is not None:
                raise ComparisonConflict('handoff tickets only apply to comparison rounds')
            if existing is not None:
                receipt = receipts.get_by_id(existing.receipt_id)
            else:
                receipt = receipts.record_delivery(request_id, bundle, item_id)
                requests.bind(ListenRequest(request_id, round_id, item_id, receipt.receipt_id))
            return DeliveryResult(item, receipt)

        comparison_id = comparison['comparison_id']
        seat = comparison['seat']
        prior = _comparison_receipts(receipts, round_id, comparison_id)
        if existing is not None:
            receipt = receipts.get_by_id(existing.receipt_id)
            return DeliveryResult(item, receipt)

        if seat == 1:
            if handoff is not None:
                raise ComparisonConflict('the originating desk must not present a handoff ticket')
            if handoffs.get_for_round(round_id):
                raise ComparisonConflict('this comparison was already handed to the second desk')
            if len(prior) >= 2:
                raise ComparisonConflict('both comparison items were already delivered')
            if any(receipt.item_id == item_id for receipt in prior):
                raise ComparisonConflict('this item was already delivered in the comparison')
            step = len(prior) + 1
            previous_id = prior[0].receipt_id if step == 2 else None
            receipt = receipts.record_comparison(
                request_id, bundle, item_id, comparison_id, step, previous_id,
            )
            requests.bind(ListenRequest(request_id, round_id, item_id, receipt.receipt_id))
            return DeliveryResult(item, receipt)

        if handoff is None:
            raise ComparisonConflict('the second desk requires the original handoff ticket')
        check_ticket(
            handoff, secret=comparison['secret'], round_id=round_id,
            comparison_id=comparison_id, desk_id=desk_id, item_id=item_id,
        )
        if any(receipt.step == 2 for receipt in prior):
            raise ComparisonConflict('the remaining item was already delivered')
        receipt = receipts.record_comparison(
            request_id, bundle, item_id, comparison_id, 2,
            handoff['first_receipt_id'], handoff,
        )
        requests.bind(ListenRequest(request_id, round_id, item_id, receipt.receipt_id, handoff))
        return DeliveryResult(item, receipt)


def create_handoff(connection, desk_id, round_id, handoff_id):
    bundles = BundleStore(connection, desk_id)
    handoffs = HandoffStore(connection)
    receipts = ReceiptStore(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = handoffs.get(handoff_id)
        if existing is not None:
            if existing['round_id'] != round_id:
                raise HandoffConflict('handoff identifier already binds another round')
            return _handoff_response(existing)
        bundle = bundles.get_for_round(round_id)
        if bundle is None or bundle.comparison is None:
            raise ListeningItemNotFound('no comparison bundle for this round')
        comparison = bundle.comparison
        if comparison['seat'] != 1:
            raise HandoffConflict('only the originating desk may open a handoff')
        prior = _comparison_receipts(receipts, round_id, comparison['comparison_id'])
        if not prior:
            raise HandoffConflict('the first item must be delivered before opening a handoff')
        if any(receipt.step == 2 for receipt in prior):
            raise HandoffConflict('the remaining item was already delivered on this desk')
        first = next(receipt for receipt in prior if receipt.step == 1)
        remaining = next(item.item_id for item in bundle.items if item.item_id != first.item_id)
        ticket = handoffs.create(
            handoff_id=handoff_id, round_id=round_id,
            comparison_id=comparison['comparison_id'], first_receipt_id=first.receipt_id,
            first_item_id=first.item_id, remaining_item_id=remaining,
            desk_id=desk_id, bundle_id=bundle.bundle_id, secret=comparison['secret'],
        )
        stored = handoffs.get(handoff_id)
        return _handoff_response(stored)


def _handoff_response(stored):
    ticket = json.loads(stored['ticket_json'])
    return {'handoff_id': stored['handoff_id'], 'handoff': ticket}
