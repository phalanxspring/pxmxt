"""Trading-session expiration dates for dynamic test fixtures."""
from datetime import timedelta
from app.market_time import exchange_date
from app.market_calendar import MarketCalendar, is_trading_day

def fixture_expiration(now):
    day = exchange_date(now) + timedelta(days=30)
    while not is_trading_day(MarketCalendar.NYSE, day):
        day += timedelta(days=1)
    return day
