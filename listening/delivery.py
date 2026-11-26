from dataclasses import dataclass

from listening.bundles import BundleStore
from listening.receipts import ListenReceipt, ReceiptStore
from listening.requests import ListenRequest, RequestStore, require_same_request
from rounds.packages import AnonymousItem


class ListeningItemNotFound(Exception):
    pass


@dataclass(frozen=True)
class DeliveryResult:
    item: AnonymousItem
    receipt: ListenReceipt

    def to_payload(self):
        return {'item': self.item.to_payload(), 'receipt': self.receipt.to_record()}


def deliver_listening(connection, desk_id, round_id, request_id, item_id):
    bundles = BundleStore(connection, desk_id)
    requests = RequestStore(connection)
    receipts = ReceiptStore(connection)
    with connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = requests.get(request_id)
        if existing is not None:
            require_same_request(existing, round_id, item_id)
        bundle = bundles.get_for_round(round_id)
        if bundle is None:
            raise ListeningItemNotFound('no loaded bundle for this round')
        item = bundle.get_item(item_id)
        if item is None:
            raise ListeningItemNotFound('unknown anonymous item')
        if existing is None:
            receipt = receipts.record_delivery(request_id, bundle, item_id)
            requests.bind(ListenRequest(request_id, round_id, item_id, receipt.receipt_id))
        else:
            receipt = receipts.get_by_id(existing.receipt_id)
    return DeliveryResult(item, receipt)
