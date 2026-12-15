"""Tests for the keyless Yahoo Finance news fallback provider."""

import time
from unittest.mock import patch

from src.search_service import SearchService, YahooNewsSearchProvider


class _FakeSearch:
    def __init__(self, query, **kwargs):
        now = time.time()
        self.news = [
            {"title": "SAP beats estimates", "link": "https://example.com/a", "publisher": "Reuters",
             "providerPublishTime": now - 3600, "relatedTickers": ["SAP"]},
            {"title": "Old story", "link": "https://example.com/b", "publisher": "AP",
             "providerPublishTime": now - 30 * 86400},
            {"title": "", "link": "https://example.com/c"},
        ]


def test_yahoo_provider_returns_recent_headlines_only():
    with patch("yfinance.Search", _FakeSearch):
        resp = YahooNewsSearchProvider().search("SAP stock news", max_results=5, days=3)
    assert resp.success and resp.provider == "YahooNews"
    assert [r.title for r in resp.results] == ["SAP beats estimates"]
    assert resp.results[0].source == "Reuters"
    assert "SAP" in resp.results[0].snippet


def test_yahoo_provider_failure_is_reported_not_raised():
    def boom(*a, **k):
        raise RuntimeError("network down")

    with patch("yfinance.Search", boom):
        resp = YahooNewsSearchProvider().search("x")
    assert resp.success is False and "network down" in resp.error_message


def test_search_service_uses_yahoo_only_when_enabled():
    assert SearchService(yahoo_news_enabled=False).is_available is False
    service = SearchService(yahoo_news_enabled=True)
    assert service.is_available is True
    assert service._providers[-1].name == "YahooNews"
