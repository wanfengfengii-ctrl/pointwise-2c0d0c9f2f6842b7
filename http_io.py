import json
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from input_fields import InputError


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@contextmanager
def open_database(path):
    connection = sqlite3.connect(path, timeout=5)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


def _reject_constant(value):
    raise InputError(f'invalid JSON number {value}')


class JsonHandler(BaseHTTPRequestHandler):
    business_errors = {}

    def log_message(self, format, *args):
        pass

    def read_json(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
            if length < 1:
                raise ValueError('empty JSON body')
            payload = self.rfile.read(length).decode('utf-8')
            return json.loads(payload, parse_float=Decimal, parse_constant=_reject_constant)
        except (ValueError, UnicodeError) as exc:
            raise InputError('invalid JSON body') from exc

    def handle_json(self, route, *, with_body=False):
        try:
            path = urlsplit(self.path).path
            parts = [unquote(part, errors='strict') for part in path[1:].split('/')]
        except (ValueError, UnicodeError):
            self.send_json(422, {'error': 'invalid request path'})
            return
        try:
            body = self.read_json() if with_body else None
            status, result = route(parts, body)
        except HttpError as exc:
            status, result = exc.status, {'error': str(exc)}
        except InputError as exc:
            status, result = 422, {'error': str(exc)}
        except tuple(self.business_errors) as exc:
            status, result = self.business_errors[type(exc)], {'error': str(exc)}
        self.send_json(status, result)

    def send_json(self, status, result):
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


class LoopbackServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, port, handler, *, db_path, desk_id=None):
        self.db_path = db_path
        self.desk_id = desk_id
        super().__init__(('127.0.0.1', port), handler)


def run_server(server):
    with server:
        host, port = server.server_address
        print(f'http://{host}:{port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
