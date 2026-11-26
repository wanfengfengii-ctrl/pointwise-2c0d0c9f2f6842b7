import json
import sqlite3
import unittest
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from listening.desk_http import DeskHandler, serve_desk
from reviews.office_http import OfficeHandler, serve_office


DESKS = {'alpha': 'desk-z', 'beta': 'desk-a'}
SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


def sample(filename):
    return json.loads((SAMPLES / filename).read_text(encoding='utf-8'))


def mono_takes():
    requests = sample('classroom.json')['takes']
    for take in requests:
        count = take.pop('frame_count')
        first = take.pop('first_sample')
        take['frames'] = [[first + index] for index in range(count)]
    return requests


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual,
             code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False))


@dataclass(frozen=True)
class Response:
    status: int
    body: dict

    def require(self, expected_status):
        if self.status != expected_status:
            raise AssertionError(f'Expected HTTP {expected_status}, got {self.status}: {self.body}')
        return self.body


@dataclass
class ReplyGate:
    method: str
    path: str
    status: int
    drop: bool
    arrived: Event = field(default_factory=Event)
    released: Event = field(default_factory=Event)


class Classroom:
    def __init__(self):
        self.directory = TemporaryDirectory(prefix='voice-class-')
        self.paths = {role: Path(self.directory.name) / f'{role}.sqlite3'
                      for role in ('office', *DESKS)}
        self.running = {}
        self.ports = {}
        self._gates = {}
        self._lock = Lock()

    def __enter__(self):
        try:
            for role in self.paths:
                self.start(role)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        for role in list(self.running):
            self.stop(role)
        self.directory.cleanup()

    def _handler(self, role, base):
        classroom = self

        class ControlledHandler(base):
            def send_json(self, status, result):
                with classroom._lock:
                    gate = classroom._gates.get(role)
                    if gate and (gate.method, gate.path, gate.status) == (self.command, self.path, status):
                        classroom._gates.pop(role)
                    else:
                        gate = None
                if gate is not None:
                    gate.arrived.set()
                    if not gate.released.wait(8):
                        super().send_json(500, {'error': 'response gate was not released'})
                        return
                    if gate.drop:
                        self.close_connection = True
                        return
                super().send_json(status, result)

        return ControlledHandler

    def start(self, role):
        path, port = self.paths[role], self.ports.get(role, 0)
        if role == 'office':
            server = serve_office(path, port, handler_class=self._handler(role, OfficeHandler))
        else:
            server = serve_desk(path, DESKS[role], port, handler_class=self._handler(role, DeskHandler))
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        self.ports[role] = server.server_port
        self.running[role] = (server, thread)

    def stop(self, role):
        running = self.running.pop(role, None)
        if running is not None:
            server, thread = running
            server.shutdown()
            server.server_close()
            thread.join()

    def restart(self, role):
        self.stop(role)
        self.start(role)

    @contextmanager
    def pause_reply(self, role, method, path, status=200, *, drop=False):
        gate = ReplyGate(method, path, status, drop)
        with self._lock:
            if role in self._gates:
                raise RuntimeError(f'a response gate is already armed for {role}')
            self._gates[role] = gate
        try:
            yield gate
        finally:
            gate.released.set()
            with self._lock:
                if self._gates.get(role) is gate:
                    self._gates.pop(role)

    def request(self, role, path, payload=None):
        url = f'http://127.0.0.1:{self.ports[role]}{path}'
        data = payload if isinstance(payload, bytes) else (
            json.dumps(payload).encode() if payload is not None else None
        )
        request = Request(url, data=data, headers={'Content-Type': 'application/json'})
        try:
            response = urlopen(request, timeout=12)
        except HTTPError as failure:
            response = failure
        with response:
            return Response(response.status, json.load(response))

    def rows(self, role, statement, parameters=()):
        connection = sqlite3.connect(self.paths[role].as_uri() + '?mode=ro', uri=True)
        try:
            return connection.execute(statement, parameters).fetchall()
        finally:
            connection.close()

    def register(self, takes=None):
        for take in mono_takes() if takes is None else takes:
            self.request('office', '/takes', take).require(201)

    def issue(self, **changes):
        payload = sample('classroom.json')['round']
        payload.update(changes)
        return self.request('office', '/rounds', payload)

    def load(self, issued):
        for role, bundle in zip(DESKS, issued['bundles'], strict=True):
            self.request(role, '/bundles', bundle).require(201)

    def prepare(self):
        self.register()
        issued = self.issue().require(201)
        self.load(issued)
        return issued

    def listen(self, role, round_id, request_id, item_id, status=200):
        return self.request(role, f'/rounds/{round_id}/listen', {
            'request_id': request_id, 'item_id': item_id,
        }).require(status)

    def hear(self, role, round_id, request_id, item_id):
        return self.listen(role, round_id, request_id, item_id)['receipt']

    def import_receipt(self, receipt, *, round_id=None):
        target = receipt['round_id'] if round_id is None else round_id
        return self.request('office', f'/rounds/{target}/hearing-import', receipt)

    def review(self, round_id, review_id, item_id, receipt_id, content='读句停顿清楚'):
        return self.request('office', f'/rounds/{round_id}/reviews', {
            'review_id': review_id, 'item_id': item_id, 'receipt_id': receipt_id, 'content': content,
        })

    def book(self, round_id, book_id, expected_ids):
        return self.request('office', f'/rounds/{round_id}/books', {
            'book_id': book_id, 'expected_review_ids': expected_ids,
        })


class ClassroomCase(unittest.TestCase):
    def setUp(self):
        self.school = self.enterContext(Classroom())
