import json as jsonlib

import pytest
import requests

import revopay.client


class FakeResponse:
    """
    Minimal stand-in for requests.Response, covering only what Client._request touches.

    Args:
        status_code (int): Status to report.
        payload (dict|list|None): Object returned by json(). None makes json() raise,
            which is how a non-JSON body is simulated.
        content (bytes|None): Raw body. Defaults to the serialized payload, or b'' when
            there is no payload, which is how a '204 No Content' answer is simulated.
    """

    def __init__(self, status_code : int = 200, payload = None, content : bytes = None):
        self.status_code = status_code
        self._payload = payload

        if content is not None:
            self.content = content
        else:
            self.content = b'' if payload is None else jsonlib.dumps(payload).encode()

    def json(self):
        if self._payload is None:
            raise requests.JSONDecodeError("Expecting value", self.content.decode(errors='replace'), 0)

        return self._payload


class Recorder:
    """
    Replacement for requests.request that records calls and replays queued responses.
    """

    def __init__(self):
        self.calls : list = []
        self._responses : list = []

    def queue(self, *responses) -> None:
        """Queues responses, returned in order; an empty queue yields '200 {}'."""
        self._responses.extend(responses)

    @property
    def last(self) -> dict:
        return self.calls[-1]

    def __call__(self, method, url, **kwargs):
        self.calls.append({'method': method, 'url': url, **kwargs})

        if self._responses:
            return self._responses.pop(0)

        return FakeResponse(payload={})


@pytest.fixture
def recorder(monkeypatch) -> Recorder:
    """Patches out the network for the duration of a test."""

    rec = Recorder()
    monkeypatch.setattr(revopay.client.requests, 'request', rec)

    return rec


@pytest.fixture
def client() -> revopay.client.Client:
    return revopay.client.Client('sk_test_secret', sandbox=True)
