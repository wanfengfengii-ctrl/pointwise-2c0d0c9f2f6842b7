import argparse

from archive.history import BookHistory
from archive.readiness import BookIncomplete
from archive.reports import BookIdentityConflict, compile_book
from catalog.compare import IncompatibleTakes
from catalog.service import InvalidTake, register_take
from catalog.takes import TakeCatalog
from http_io import HttpError, JsonHandler, LoopbackServer, open_database, run_server
from input_fields import identifier
from reviews.comparisons import ComparisonReviewStore, ReviewEvidenceConflict, submit_comparison_review
from reviews.entries import ReviewIdentityConflict, ReviewStore
from reviews.imports import HearingImportConflict, HearingImportStore, import_hearing
from reviews.matching import ReviewEvidenceConflict as StandardReviewConflict
from reviews.service import submit_review
from rounds.comparisons import ComparisonStore
from rounds.groups import RoundStore
from rounds.issue import RoundConflict, issue_round
from rounds.packages import PackageRegistry
from rounds.source_map import SourceMap


class OfficeHandler(JsonHandler):
    business_errors = {
        InvalidTake: 422,
        IncompatibleTakes: 422,
        RoundConflict: 409,
        HearingImportConflict: 409,
        StandardReviewConflict: 409,
        ReviewEvidenceConflict: 409,
        ReviewIdentityConflict: 409,
        BookIncomplete: 409,
        BookIdentityConflict: 409,
    }

    def do_GET(self):
        self.handle_json(self._get)

    def do_POST(self):
        self.handle_json(self._post, with_body=True)

    def _get(self, parts, _body):
        if len(parts) != 2 or parts[0] != 'books':
            raise HttpError(404, 'unknown office route')
        with open_database(self.server.db_path) as connection:
            book = BookHistory(connection).get_book(identifier(parts[1]))
        if book is None:
            raise HttpError(404, 'unknown book identifier')
        return 200, book.to_payload()

    def _post(self, parts, body):
        with open_database(self.server.db_path) as connection:
            if parts == ['takes']:
                take = register_take(connection, body)
                return 201, {'take_id': take.take_id, 'revision_id': take.revision_id}
            if parts == ['rounds']:
                return 201, issue_round(connection, body)
            if len(parts) == 3 and parts[0] == 'rounds':
                round_id, action = identifier(parts[1]), parts[2]
                if action == 'hearing-import':
                    hearing = import_hearing(connection, round_id, body)
                    return 200, {'receipt_id': hearing.receipt_id}
                if action == 'reviews':
                    if 'receipt_ids' in body:
                        review = submit_comparison_review(connection, round_id, body)
                    else:
                        review = submit_review(connection, round_id, body)
                    return 201, review.to_record()
                if action == 'books':
                    return 201, compile_book(connection, round_id, body).to_payload()
        raise HttpError(404, 'unknown office route')


def serve_office(db_path, port=0, *, handler_class=OfficeHandler):
    with open_database(db_path) as connection:
        for store in (TakeCatalog, RoundStore, PackageRegistry, SourceMap, ComparisonStore,
                      HearingImportStore, ReviewStore, ComparisonReviewStore, BookHistory):
            store.initialize(connection)
    return LoopbackServer(port, handler_class, db_path=db_path)


def main():
    parser = argparse.ArgumentParser(description='Run the classroom office on loopback.')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    run_server(serve_office(args.db, args.port))


if __name__ == '__main__':
    main()
