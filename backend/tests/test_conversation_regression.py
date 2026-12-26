
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import main
from conversation_support import ScriptedProviders, TODAY, install

SCENARIOS = json.loads((Path(__file__).resolve().parents[2] / 'tests/conversation/scenarios.json').read_text())
BASE = SCENARIOS[0]['turns'][0]


def receive_until(socket, kind, turn=None):
    events = []
    for _ in range(128):
        message = socket.receive()
        if message.get('bytes') is not None:
            continue
        event = json.loads(message['text'])
        events.append(event)
        if event['type'] == kind and (turn is None or event.get('turn_id') == turn):
            return events
    raise AssertionError(f'Missing {kind} for {turn}')


def start(socket, turn, interrupted=False):
    socket.send_json({'type': 'turn_start', 'turn_id': turn, 'sample_rate': 16000,
                      'channels': 1, 'format': 'pcm_s16le', 'hands_free': True,
                      'interrupted_readback': interrupted})
    receive_until(socket, 'turn_started', turn)


def finish(socket, turn):
    socket.send_bytes(bytes(3200))
    socket.send_json({'type': 'turn_end', 'turn_id': turn, 'pcm_bytes': 3200})


def speak(socket, turn, interrupted=False):
    start(socket, turn, interrupted)
    finish(socket, turn)
    return receive_until(socket, 'turn_processed', turn)


@pytest.fixture
def conversation(account_database, monkeypatch):
    providers = ScriptedProviders([])
    install(monkeypatch, main, providers)
    monkeypatch.setattr(main, 'configured_demo_disconnect', lambda: True)
    with TestClient(main.app) as client:
        response = client.post('/auth/signup', json={
            'username': 'conversation', 'email': 'conversation@example.com', 'password': 'regression-password',
        })
        assert response.status_code == 201
        yield client, providers


def queue(providers, turns):
    replacement = ScriptedProviders(turns)
    providers.turns = replacement.turns
    providers.updates = replacement.updates


def inventory(client):
    return client.get('/auth/demo-reservations').json()[1]


def committed(events):
    traces = [e['events'] for e in events if e['type'] == 'booking_trace']
    return [e for e in (traces[-1] if traces else []) if e['event'] == 'reservation_committed']


@pytest.mark.parametrize('scenario', SCENARIOS[:2], ids=lambda s: s['id'])
def test_known_transcripts_produce_one_correct_draft_and_booking(conversation, scenario):
    client, providers = conversation
    queue(providers, scenario['turns'])
    before = inventory(client)
    with client.websocket_connect(f'/ws?call_id={uuid4()}') as socket:
        proposal = speak(socket, 'details')
        drafts = [e for e in proposal if e['type'] == 'booking_draft']
        assert len(drafts) == 1
        assert drafts[0]['draft'] == {k: v for k, v in scenario['expected'].items() if k != 'unclear_fields'}
        assert inventory(client) == before
        booked = speak(socket, 'yes')
        assert len(committed(booked)) == 1
        assert [e for e in booked if e.get('status') == 'booked']
    after = inventory(client)
    assert (after['reservations'], after['guests']) == (before['reservations'] - 1, before['guests'] - 4)
    assert len(providers.extractions) == 1
    assert not providers.turns


@pytest.mark.parametrize(('text','changes'), [
    ('Actually make that six.', {'party_size': 6}),
    ('Actually at 8 PM.', {'time': '8 PM'}),
    ('Actually under Riya.', {'guest_name': 'Riya'}),
    ('Actually today.', {'date': 'today'}),
])
def test_correction_requires_fresh_consent(conversation, text, changes):
    client, providers = conversation
    update = dict(date=None, time=None, party_size=None, guest_name=None, unclear_fields=[])
    update.update(changes)
    queue(providers, [BASE, {'transcript': text, 'update': update}, {'transcript': 'Yes.'}])
    with client.websocket_connect(f'/ws?call_id={uuid4()}') as socket:
        original = speak(socket, 'details')
        first = next(e for e in original if e['type'] == 'booking_readback')
        correction = speak(socket, 'correction', interrupted=True)
        second = next(e for e in correction if e['type'] == 'booking_readback')
        assert second['draft_version'] > first['draft_version']
        assert client.get('/auth/demo-reservations').json()[0]['reservations'] == 5
        assert inventory(client)['reservations'] == 5
        booked = speak(socket, 'yes')
        assert len(committed(booked)) == 1
        draft = next(e['draft'] for e in correction if e['type'] == 'booking_draft')
        assert all(draft[k] == v for k, v in changes.items())
        expected = {**BASE['update'], **changes}
        booked_response = next(e for e in booked if e.get('status') == 'booked')
        assert f"at {expected['time']} for {expected['party_size']} guests, under {expected['guest_name']}" in booked_response['text']
        day = TODAY if expected['date'] == 'today' else TODAY + timedelta(days=1)
        rows = client.get('/auth/demo-reservations').json()
        saved = next(r for r in rows if r['date'] == day.isoformat())
        assert (saved['reservations'], saved['guests']) == (4, 20 - expected['party_size'])
        assert all(r['reservations'] == 5 for r in rows if r['date'] != day.isoformat())


def test_early_yes_cannot_confirm_a_revised_readback(conversation):
    client, providers = conversation
    correction = SCENARIOS[2]['turns'][1]
    queue(providers, [BASE, correction, {'transcript': 'Yes.'}, {'transcript': 'Yes.'}])
    providers.block_text = correction['transcript']
    with client.websocket_connect(f'/ws?call_id={uuid4()}') as socket:
        speak(socket, 'details')
        start(socket, 'correction')
        finish(socket, 'correction')
        receive_until(socket, 'transcript', 'correction')
        assert providers.extract_started.wait(2)
        try:
            start(socket, 'early-yes')
            finish(socket, 'early-yes')
            receive_until(socket, 'transcript', 'early-yes')
        finally:
            providers.release.set()
        events = receive_until(socket, 'turn_processed', 'early-yes')
        assert any(e['type'] == 'booking_readback' and e['turn_id'] == 'correction' for e in events)
        assert not committed(events)
        assert inventory(client)['reservations'] == 5
        assert len(committed(speak(socket, 'fresh-yes'))) == 1
        assert inventory(client)['guests'] == 14


def test_repeated_yes_does_not_create_another_booking(conversation):
    client, providers = conversation
    queue(providers, [BASE, {'transcript': 'Yes.'}, {'transcript': 'Yes.'}])
    with client.websocket_connect(f'/ws?call_id={uuid4()}') as socket:
        speak(socket, 'details')
        first = speak(socket, 'yes-1')
        receipt = next(e['reservation_id'] for e in first if e.get('status') == 'booked')
        before_repeat = inventory(client)
        repeated = speak(socket, 'yes-2')
        assert inventory(client) == before_repeat
        assert not any(e.get('status') == 'booked' for e in repeated)
        assert committed(repeated)[0]['reservation_id'] == receipt
        assert len(committed(repeated)) == 1
        assert len(providers.extractions) == 1


def test_saved_booking_recovered_after_disconnect_without_duplicate(conversation):
    client, providers = conversation
    queue(providers, [BASE, {'transcript': 'Yes.'}, {'transcript': 'Yes.'}])
    call = uuid4()
    with client.websocket_connect(f'/ws?call_id={call}') as socket:
        speak(socket, 'details')
        socket.send_json({'type': 'demo_disconnect_after_booking'})
        receive_until(socket, 'demo_disconnect_armed')
        start(socket, 'yes')
        finish(socket, 'yes')
        for _ in range(128):
            message = socket.receive()
            if message['type'] == 'websocket.close':
                break
        else:
            raise AssertionError('Expected dropped connection after commit')
    saved = inventory(client)
    assert (saved['reservations'], saved['guests']) == (4, 16)
    with client.websocket_connect(f'/ws?call_id={call}') as socket:
        restored = receive_until(socket, 'booking_response')
        receipt = next(e['reservation_id'] for e in restored if e['type'] == 'booking_response')
        assert next(e for e in restored if e['type'] == 'booking_session')['resumed'] is True
        repeated = speak(socket, 'replayed-yes')
        assert inventory(client) == saved
        assert len(committed(repeated)) == 1
        assert committed(repeated)[0]['reservation_id'] == receipt

@pytest.mark.parametrize(("text", "changes", "fast"), [
    ("Actually make that six guests.", {"party_size": 6}, True),
    ("Actually at 8 PM.", {"time": "8 PM"}, True),
    ("Actually make that six.", {"party_size": 6}, False),
    ("Actually under Riya.", {"guest_name": "Riya"}, False),
    ("Actually today.", {"date": "today"}, False),
])
def test_deterministic_updates_preserve_fields_and_require_fresh_consent(conversation, text, changes, fast):
    client, providers = conversation
    update = dict(date=None, time=None, party_size=None, guest_name=None, unclear_fields=[])
    update.update(changes)
    queue(providers, [BASE, {"transcript": text, "update": update}, {"transcript": "Yes."}])
    before = inventory(client)
    with client.websocket_connect(f'/ws?call_id={uuid4()}&deterministic=1&latency_timing=1') as socket:
        initial = speak(socket, "details")
        old = next(e for e in initial if e["type"] == "booking_draft")
        revised = speak(socket, "correction", interrupted=True)
        new = next(e for e in revised if e["type"] == "booking_draft")
        assert new["draft"] == {**old["draft"], **changes}
        assert new["draft_version"] > old["draft_version"]
        assert not committed(revised)
        assert inventory(client) == before
        timing = next(e for e in revised if e["type"] == "extraction_timing")
        assert timing["method"] == ("deterministic" if fast else "fallback")
        booked = speak(socket, "fresh-yes")
        assert len(committed(booked)) == 1
    assert (text not in providers.extractions) == fast

@pytest.mark.parametrize("field", ["date", "time"])
@pytest.mark.parametrize("early_yes", [False, True])
@pytest.mark.parametrize("deterministic", ["0", "1"])
def test_missing_detail_recovery_keeps_context_and_requires_new_yes(conversation, field, early_yes, deterministic):
    client, providers = conversation
    initial = dict(BASE["update"])
    initial[field] = None
    answer = "Tomorrow." if field == "date" else "7 PM."
    patch = dict(date=None, time=None, party_size=None, guest_name=None, unclear_fields=[])
    patch[field] = "Tomorrow" if field == "date" else "7 PM"
    turns = [{"transcript": "At 7 PM for four under Priya." if field == "date"
              else "Tomorrow at seven for four under Priya.", "update": initial}]
    if early_yes:
        turns.append({"transcript": "Yes."})
    turns += [{"transcript": answer, "update": patch}, {"transcript": "Yes."}]
    queue(providers, turns)
    before = inventory(client)
    with client.websocket_connect(f'/ws?call_id={uuid4()}&deterministic={deterministic}') as socket:
        prompt = speak(socket, "incomplete")
        assert next(e for e in prompt if e["type"] == "booking_question")["field"] == field
        assert not any(e["type"] == "booking_readback" for e in prompt)
        old = next(e for e in prompt if e["type"] == "booking_draft")
        if early_yes:
            premature = speak(socket, "early-yes")
            assert not any(e["type"] in ("booking_readback", "booking_confirmation") for e in premature)
            assert not committed(premature)
            assert inventory(client) == before
        repaired = speak(socket, "answer")
        draft = next(e for e in repaired if e["type"] == "booking_draft")
        expected = {k: v for k, v in BASE["update"].items() if k != "unclear_fields"}
        assert draft["draft"] == expected
        assert draft["draft_version"] > old["draft_version"]
        assert any(e["type"] == "booking_readback" for e in repaired)
        assert not committed(repaired)
        assert inventory(client) == before
        saved = speak(socket, "fresh-yes")
        assert len(committed(saved)) == 1
    assert not providers.turns
