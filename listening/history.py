from listening.receipts import ReceiptStore
from listening.requests import RequestStore


def get_listen_receipt(connection, request_id):
    request = RequestStore(connection).get(request_id)
    if request is None:
        return None
    return ReceiptStore(connection).get_by_id(request.receipt_id)
