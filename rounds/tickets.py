"""Signed handoff tickets shared by the listening desks and the office.

The office creates a comparison secret when issuing a comparison round and
delivers the same secret to both desks inside their bundles.  The originating
desk signs a handoff ticket with it, so the receiving desk can verify the
ticket while every other service is offline.  The office later verifies the
same ticket when a cross-desk review is submitted.
"""
import hashlib
import hmac
import json


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sign_ticket(ticket, secret):
    body = dict(ticket)
    body.pop('signature', None)
    signature = hmac.new(secret.encode('utf-8'), _canonical(body), hashlib.sha256).hexdigest()
    signed = dict(body)
    signed['signature'] = signature
    return signed


def verify_ticket(ticket, secret):
    if not isinstance(ticket, dict) or not isinstance(ticket.get('signature'), str):
        return False
    body = {key: value for key, value in ticket.items() if key != 'signature'}
    expected = hmac.new(secret.encode('utf-8'), _canonical(body), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, ticket['signature'])
