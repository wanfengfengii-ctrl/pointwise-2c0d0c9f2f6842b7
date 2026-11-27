import argparse

from http_io import HttpError, JsonHandler, LoopbackServer, open_database, run_server
from input_fields import fields, identifier
from listening.bundles import BundleIdentityConflict, BundleStore
from listening.delivery import (
    ComparisonConflict,
    ListeningItemNotFound,
    create_handoff,
    deliver_listening,
)
from listening.handoffs import HandoffConflict, HandoffStore
from listening.history import get_listen_receipt
from listening.receipts import ReceiptStore
from listening.requests import RequestConflict, RequestStore
from rounds.packages import AnonymousBundle


class DeskHandler(JsonHandler):
    business_errors = {
        BundleIdentityConflict: 409,
        ListeningItemNotFound: 404,
        RequestConflict: 409,
        HandoffConflict: 409,
        ComparisonConflict: 409,
    }

    def do_GET(self):
        self.handle_json(self._get)

    def do_POST(self):
        self.handle_json(self._post, with_body=True)

    def _get(self, parts, _body):
        if len(parts) != 2 or parts[0] != 'listen-receipts':
            raise HttpError(404, 'unknown desk route')
        request_id = identifier(parts[1])
        with open_database(self.server.db_path) as connection:
            receipt = get_listen_receipt(connection, request_id)
        if receipt is None:
            raise HttpError(404, 'no formal delivery for this request')
        return 200, receipt.to_record()

    def _post(self, parts, body):
        desk_id = self.server.desk_id
        with open_database(self.server.db_path) as connection:
            if parts == ['bundles']:
                bundle = BundleStore(connection, desk_id).load(AnonymousBundle.from_payload(body))
                return 201, {'round_id': bundle.round_id, 'bundle_id': bundle.bundle_id}
            if len(parts) == 3 and parts[0] == 'rounds' and parts[2] == 'listen':
                if 'handoff' in body:
                    fields(body, 'request_id', 'item_id', 'handoff')
                else:
                    fields(body, 'request_id', 'item_id')
                result = deliver_listening(
                    connection, desk_id, identifier(parts[1]),
                    identifier(body['request_id']), identifier(body['item_id']),
                    body.get('handoff'),
                )
                return 200, result.to_payload()
            if len(parts) == 3 and parts[0] == 'rounds' and parts[2] == 'handoff':
                fields(body, 'handoff_id')
                result = create_handoff(
                    connection, desk_id, identifier(parts[1]), identifier(body['handoff_id']),
                )
                return 200, result
        raise HttpError(404, 'unknown desk route')


def serve_desk(db_path, desk_id, port=0, *, handler_class=DeskHandler):
    desk_id = identifier(desk_id)
    with open_database(db_path) as connection:
        BundleStore.initialize(connection, desk_id)
        ReceiptStore.initialize(connection)
        RequestStore.initialize(connection)
        HandoffStore.initialize(connection)
    return LoopbackServer(port, handler_class, db_path=db_path, desk_id=desk_id)


def main():
    parser = argparse.ArgumentParser(description='Run a classroom listening desk on loopback.')
    parser.add_argument('--db', required=True)
    parser.add_argument('--desk-id', required=True)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    run_server(serve_desk(args.db, args.desk_id, args.port))


if __name__ == '__main__':
    main()
