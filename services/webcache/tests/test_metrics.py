"""Tests for webcache's OpenTelemetry metrics.

webcache pushes metrics over OTLP (see app/metrics.py) and serves no /metrics page, so these tests
read the instruments through an in-memory reader instead.
"""

import blake3
import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from app import metrics


def _page(n: int) -> dict:
    content = f"<html>unique content {n}</html>"
    return {
        "url": f"https://example.com/metrics-test/{n}",
        "content": content,
        "content_hash": blake3.blake3(content.encode()).hexdigest(),
        "client_name": "metrics_tester",
    }


@pytest.fixture
def recorded(client, monkeypatch):
    """Swap the module-level instruments for ones read by an in-memory reader.

    Depends on `client` so the app's startup (which runs setup_metrics and replaces the instruments)
    has already happened. Returns a function giving {(metric, attributes): value}, where value is
    the sum for counters and the number of recordings for histograms.
    """
    reader = InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader]).get_meter("webcache-test")
    monkeypatch.setattr(metrics, "store_total", meter.create_counter("webcache.store.total"))
    monkeypatch.setattr(metrics, "lookup_total", meter.create_counter("webcache.lookup.total"))
    monkeypatch.setattr(metrics, "compressed_bytes", meter.create_histogram("webcache.compressed.bytes"))

    def points() -> dict:
        out = {}
        data = reader.get_metrics_data()
        for rm in data.resource_metrics if data else []:
            for sm in rm.scope_metrics:
                for m in sm.metrics:
                    for p in m.data.data_points:
                        key = (m.name, tuple(sorted(p.attributes.items())))
                        out[key] = p.value if hasattr(p, "value") else p.count
        return out

    return points


class TestMetrics:
    def test_store_created(self, client, recorded):
        assert client.post("/cache", json=_page(1)).status_code == 201
        assert recorded()[("webcache.store.total", (("result", "created"),))] == 1

    def test_store_duplicate(self, client, recorded):
        assert client.post("/cache", json=_page(2)).status_code == 201
        assert client.post("/cache", json=_page(2)).status_code == 200
        points = recorded()
        assert points[("webcache.store.total", (("result", "created"),))] == 1
        assert points[("webcache.store.total", (("result", "duplicate"),))] == 1

    def test_lookup_hit(self, client, recorded):
        assert client.post("/cache", json=_page(3)).status_code == 201
        assert client.get("/cache", params={"url": _page(3)["url"]}).status_code == 200
        assert recorded()[("webcache.lookup.total", (("result", "hit"),))] == 1

    def test_lookup_miss(self, client, recorded):
        client.get("/cache", params={"url": "https://never-stored.example.com"})
        assert recorded()[("webcache.lookup.total", (("result", "miss"),))] == 1

    def test_compressed_bytes_recorded_per_new_page(self, client, recorded):
        assert client.post("/cache", json=_page(4)).status_code == 201
        assert client.post("/cache", json=_page(4)).status_code == 200  # duplicate: nothing new compressed
        assert recorded()[("webcache.compressed.bytes", ())] == 1
