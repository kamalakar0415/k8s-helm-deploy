import json
import threading
import urllib.error
import urllib.request

import pytest

import main


@pytest.fixture(scope="module")
def base_url():
    server = main.make_server(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_healthz(base_url):
    status, body = get(base_url + "/healthz")
    assert status == 200 and json.loads(body)["status"] == "ok"


def test_readyz_follows_state(base_url):
    main.State.ready = False
    assert get(base_url + "/readyz")[0] == 503
    main.State.ready = True
    assert get(base_url + "/readyz")[0] == 200


def test_hello_uses_name(base_url):
    status, body = get(base_url + "/api/hello?name=Kamalakar")
    assert status == 200
    assert json.loads(body)["message"].endswith("Kamalakar!")


def test_unknown_path_is_404_and_counted_as_other(base_url):
    assert get(base_url + "/nope")[0] == 404
    _, metrics = get(base_url + "/metrics")
    assert 'http_requests_total{path="other",status="404"}' in metrics


def test_metrics_exposition(base_url):
    get(base_url + "/api/hello")
    status, metrics = get(base_url + "/metrics")
    assert status == 200
    assert "# TYPE http_requests_total counter" in metrics
    assert 'http_requests_total{path="/api/hello",status="200"}' in metrics
    assert "app_build_info" in metrics
