"""German Xetra (.DE) identity must survive daily/quote routing and provider failure."""
from unittest.mock import Mock, patch

import pytest

from data_provider.base import DataFetcherManager, DataFetchError, _market_tag, normalize_stock_code
from data_provider.us_index_mapping import get_us_stock_yf_symbol, is_us_stock_code
from data_provider.yfinance_fetcher import YfinanceFetcher
from src.core.trading_calendar import MARKET_EXCHANGE, MARKET_TIMEZONE, get_market_for_stock
from src.market_context import detect_market, get_market_guidelines, get_market_role
from src.services.market_symbol_utils import get_suffix_market, get_yahoo_only_market, normalize_suffix_market_symbol
from src.services.stock_code_utils import resolve_daily_stock_identity

XETRA = ['SAP.DE', 'RHM.DE', 'P911.DE', '1COV.DE', 'DTE.DE', 'BAYN.DE', 'VOW3.DE', 'IFX.DE', 'MBG.DE', 'EUNL.DE']


@pytest.mark.parametrize('code', XETRA)
def test_xetra_is_separate_market(code):
    assert get_suffix_market(code) == 'de'
    assert get_yahoo_only_market(code) == 'de'
    assert _market_tag(code) == 'de'
    assert detect_market(code) == 'de'
    assert get_market_for_stock(code) == 'de'
    assert normalize_stock_code(code) == code
    assert not is_us_stock_code(code)
    assert get_us_stock_yf_symbol(code) is None
    assert YfinanceFetcher()._convert_stock_code(code) == code
    identity = resolve_daily_stock_identity(code)
    assert identity is not None
    assert identity.market == 'de'
    assert identity.normalized_code == code


@pytest.mark.parametrize('code', ['sap.de', 'p911.de'])
def test_lowercase_symbols_normalize(code):
    assert normalize_suffix_market_symbol(code) == code.upper()


@pytest.mark.parametrize('code', ['SAP', 'ABCDEFG.DE', 'A-1.DE', '中.DE'])
def test_no_implicit_german_identity(code):
    assert get_suffix_market(code) is None


def test_invalid_xetra_symbol_rejected():
    with pytest.raises(ValueError):
        normalize_stock_code('ABCDEFG.DE')


@pytest.mark.parametrize('code', ['AAPL', 'QQQ', 'BRK.B', 'BHP.AX'])
def test_other_markets_unchanged(code):
    assert _market_tag(code) != 'de'


def test_calendar_and_prompt_context():
    assert MARKET_EXCHANGE['de'] == 'XETR'
    assert MARKET_TIMEZONE['de'] == 'Europe/Berlin'
    assert 'Xetra' in get_market_role('SAP.DE', 'en')
    assert 'EUR' in get_market_guidelines('SAP.DE', 'en')


def test_daily_failure_never_calls_chinese_or_us_provider():
    bad = Mock(name='cn'); bad.name = 'EfinanceFetcher'; bad.priority = 0
    us = Mock(name='us'); us.name = 'FinnhubFetcher'; us.priority = 1
    yf = YfinanceFetcher()
    manager = DataFetcherManager(fetchers=[bad, us, yf])
    with patch.object(yf, 'get_daily_data', side_effect=DataFetchError('test missing Yahoo data')), \
            patch.object(manager, '_filter_fetchers_by_capability', side_effect=lambda fs, **kw: fs):
        with pytest.raises(DataFetchError):
            manager.get_daily_data('SAP.DE')
    bad.get_daily_data.assert_not_called()
    us.get_daily_data.assert_not_called()


def test_realtime_only_tries_yahoo():
    manager = DataFetcherManager(fetchers=[YfinanceFetcher()])
    with patch.object(manager, '_try_fetcher_quote', return_value=None) as fetch:
        assert manager.get_realtime_quote('SAP.DE') is None
    assert [c.args[1] for c in fetch.call_args_list] == ['YfinanceFetcher']
