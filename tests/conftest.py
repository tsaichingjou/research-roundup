"""Shared test safety net: no test may reach the real network.

The pipeline treats a failed download as a normal event (it falls back to the
next source), so a test that forgets to fake a request would still pass, only
slower and depending on the machine's internet connection. Here such a request
fails the test instead.
"""

import pytest
import requests


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(self, request, **kwargs):
        # Not a requests.RequestException: production code would catch that and hide the problem.
        raise AssertionError(f"Test tried to reach the network: {request.url}")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", blocked)
