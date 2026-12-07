from __future__ import annotations

import threading
import time

from roagent.chat_credentials import ChatCredentials


def test_route_and_key_are_captured_together_during_settings_update(tmp_path, monkeypatch):
    monkeypatch.setattr('roagent.chat_credentials._protect', lambda b: b)
    monkeypatch.setattr('roagent.chat_credentials._unprotect', lambda b: b)
    credentials = ChatCredentials(tmp_path)
    credentials.update(model='m', base_url='https://first.example/v1', api_key='first-private-key')
    entered = threading.Event()
    proceed = threading.Event()
    updated = threading.Event()
    snapshots = []
    original = credentials.api_key

    def delayed_key():
        entered.set()
        assert proceed.wait(2)
        return original()
    monkeypatch.setattr(credentials, 'api_key', delayed_key)

    def snapshot():
        snapshots.append(credentials.api_snapshot())

    def change():
        credentials.update(base_url='https://second.example/v1', api_key='second-private-key')
        updated.set()

    reader = threading.Thread(target=snapshot)
    writer = threading.Thread(target=change)
    try:
        reader.start()
        assert entered.wait(2)
        writer.start()
        time.sleep(.05)
        assert not updated.is_set(), 'writer changed key while the API route was being captured'
    finally:
        proceed.set()
        reader.join(2)
        if writer.ident:
            writer.join(2)
    assert snapshots[0][0]['base_url'] == 'https://first.example/v1'
    assert snapshots[0][1] == 'first-private-key'
    assert updated.is_set()
