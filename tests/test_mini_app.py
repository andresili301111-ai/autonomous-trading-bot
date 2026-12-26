from autotrader.mini_app import MINI_APP_HTML


def test_mini_app_is_a_single_screen_owner_authenticated_market_monitor():
    assert 'id="symbol"' in MINI_APP_HTML
    assert 'id="exchange"' in MINI_APP_HTML
    assert 'id="refresh"' in MINI_APP_HTML
    assert 'id="account-refresh"' in MINI_APP_HTML
    assert 'Authorization' in MINI_APP_HTML
    assert 'tma '+ '"+initData' in MINI_APP_HTML
    assert "telegram.org/js/telegram-web-app.js" in MINI_APP_HTML


def test_private_account_data_is_loaded_only_after_explicit_user_action():
    refresh_section = MINI_APP_HTML.split("async function refresh()", 1)[1].split(
        "async function loadAccount()", 1
    )[0]
    account_section = MINI_APP_HTML.split("async function loadAccount()", 1)[1]
    assert "/api/account/okx" not in refresh_section
    assert "/api/account/okx" in account_section
    assert 'addEventListener("click",loadAccount)' in account_section


def test_mini_app_discloses_live_data_and_disabled_order_execution():
    assert "Live public exchange data" in MINI_APP_HTML
    assert "No account is connected" in MINI_APP_HTML
    assert "does not place orders" in MINI_APP_HTML
