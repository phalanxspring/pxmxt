from contextvars import ContextVar
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
import math
from typing import Any

from app.market_time import EXCHANGE_TIMEZONE, exchange_date
from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.options import OptionChain, OptionContract, OptionQuote
from app.data.option_ingestion import (
    OptionChainIngestionReport,
    RejectedOptionQuote,
)
from app.data.quote_validation import assess_option_prices
from app.data.resource_limits import (
    MarketDataResourceLimitError,
)
from app.data.option_identity import (
    OptionIdentityError,
    parse_option_symbol,
)
from app.data.providers.schwab_auth_state import (
    require_usable_client,
)
from app.data.providers.schwab_concurrency import (
    schwab_request_lock,
)
from app.data.providers.schwab_underlying import (
    normalize_underlying_observations,
)

from app.data.providers.schwab_metadata import (
    normalize_chain_metadata,
    normalize_contract_metadata,
)


# Optional capture within the scheduled chain request. No change to the public chain schema.
research_volume = ContextVar("research_volume", default=None)


class SchwabDataError(RuntimeError):
    """Raised when Schwab returns unusable market data."""


class SchwabMarketDataProvider:
    """Schwab market-data adapter.

    The authenticated schwab-py client is injected by the caller.
    This class never creates an OAuth session or places orders.

    An optional max_contracts limit bounds option-chain
    normalization without silently truncating provider data.
    """

    SOURCE = "schwab"

    def __init__(
        self,
        client: Any,
        *,
        max_contracts: int | None = None,
    ):
        if client is None:
            raise ValueError("A Schwab client is required.")

        if max_contracts is not None:
            if (
                isinstance(max_contracts, bool)
                or not isinstance(max_contracts, int)
                or max_contracts <= 0
            ):
                raise ValueError(
                    "max_contracts must be a positive integer."
                )

        self._client = client
        self._max_contracts = max_contracts

    @staticmethod
    def _json_response(response: Any) -> Any:
        try:
            response.raise_for_status()
        except Exception as exc:
            raise SchwabDataError(
                "Schwab API returned an unsuccessful HTTP response."
            ) from exc

        try:
            return response.json()
        except Exception as exc:
            raise SchwabDataError(
                "Schwab API returned an invalid JSON response."
            ) from exc

    @staticmethod
    def _timestamp(milliseconds: Any) -> datetime:
        if milliseconds is None:
            raise SchwabDataError("Schwab response is missing quote timestamp.")

        try:
            timestamp = float(milliseconds)
            if not math.isfinite(timestamp):
                raise ValueError("Timestamp must be finite.")

            return datetime.fromtimestamp(
                timestamp / 1000,
                tz=timezone.utc,
            )
        except (TypeError, ValueError, OverflowError, OSError) as exc:
            raise SchwabDataError(
                f"Invalid Schwab timestamp: {milliseconds!r}"
            ) from exc

    @staticmethod
    def _required_number(
        data: dict,
        field: str,
        *,
        minimum: float = 0,
    ) -> float:
        value = data.get(field)

        if value is None:
            raise SchwabDataError(
                f"Schwab response is missing required field {field!r}."
            )

        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise SchwabDataError(
                f"Invalid numeric field {field!r}: {value!r}"
            ) from exc

        if not math.isfinite(number):
            raise SchwabDataError(
                f"Field {field!r} must be finite."
            )

        if number < minimum:
            raise SchwabDataError(
                f"Field {field!r} is below its minimum."
            )

        return number

    @staticmethod
    def _optional_number(data: dict, field: str):
        value = data.get(field)

        if value is None:
            return None

        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise SchwabDataError(
                f"Invalid numeric field {field!r}: {value!r}"
            ) from exc

        if not math.isfinite(number):
            raise SchwabDataError(
                f"Field {field!r} must be finite."
            )

        return number

    @staticmethod
    def _integer(
        data: dict,
        field: str,
        *,
        default: int | None = None,
        required: bool = False,
        minimum: int = 0,
    ) -> int | None:
        value = data.get(field)

        if isinstance(value, bool):
            raise SchwabDataError(
                f"Invalid integer field {field!r}: {value!r}"
            )

        if value is None:
            if required:
                raise SchwabDataError(
                    f"Schwab response is missing required field {field!r}."
                )
            return default

        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise SchwabDataError(
                f"Invalid integer field {field!r}: {value!r}"
            ) from exc

        if not math.isfinite(number) or not number.is_integer():
            raise SchwabDataError(
                f"Field {field!r} must be a finite integer."
            )

        if number < minimum:
            raise SchwabDataError(
                f"Field {field!r} is below its minimum."
            )

        return int(number)

    @staticmethod
    def _expiration(value: Any) -> date:
        if not isinstance(value, str):
            raise SchwabDataError("Invalid option expiration date.")

        try:
            return datetime.fromisoformat(
                value.replace("Z", "+00:00")
            ).date()
        except ValueError:
            try:
                return date.fromisoformat(value)
            except ValueError as exc:
                raise SchwabDataError(
                    f"Invalid expiration date: {value!r}"
                ) from exc

    @staticmethod
    def _validate_symbol(symbol: str) -> str:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Symbol cannot be empty.")

        return symbol.strip().upper()

    def get_underlying_quote(self, symbol: str) -> UnderlyingQuote:
        symbol = self._validate_symbol(symbol)

        with schwab_request_lock():
            require_usable_client(self._client)
            response = self._client.get_quote(symbol)

        payload = self._json_response(response)

        if not isinstance(payload, dict):
            raise SchwabDataError("Invalid Schwab quote response.")

        instrument = payload.get(symbol)

        if not isinstance(instrument, dict):
            raise SchwabDataError(
                f"Schwab returned no quote for {symbol}."
            )

        response_symbol = instrument.get("symbol")

        if (
            not isinstance(response_symbol, str)
            or response_symbol.strip().upper() != symbol
        ):
            raise SchwabDataError(
                "Equity response symbol does not match "
                "the requested symbol."
            )

        quote = instrument.get("quote")

        if not isinstance(quote, dict):
            raise SchwabDataError(
                f"Schwab quote data is missing for {symbol}."
            )

        # Schwab equity quotes use quoteTime, while older
        # response formats may provide quoteTimeInLong.
        quote_timestamp = quote.get("quoteTime")

        if quote_timestamp is None:
            quote_timestamp = quote.get("quoteTimeInLong")

        return UnderlyingQuote(
            symbol=symbol,
            bid=self._required_number(quote, "bidPrice"),
            ask=self._required_number(quote, "askPrice"),
            last=self._optional_number(quote, "lastPrice"),
            quote_timestamp=self._timestamp(quote_timestamp),
            source=self.SOURCE,
        )

    def _preflight_option_chain(
        self,
        payload: dict,
    ) -> tuple[int | None, int]:
        """Validate and count the complete raw option chain."""

        reported_count = payload.get("numberOfContracts")

        if reported_count is not None:
            if (
                type(reported_count) is not int
                or reported_count < 0
            ):
                raise SchwabDataError(
                    "Invalid provider-reported contract count."
                )

        raw_count = 0
        seen_contract_symbols: set[str] = set()

        for map_name in (
            "callExpDateMap",
            "putExpDateMap",
        ):
            expiration_map = payload.get(map_name, {})

            if not isinstance(expiration_map, dict):
                raise SchwabDataError(
                    f"Invalid option expiration map: {map_name}"
                )

            for expiration_key, strikes in expiration_map.items():
                if not isinstance(expiration_key, str):
                    raise SchwabDataError(
                        "Invalid expiration map key."
                    )

                try:
                    date.fromisoformat(
                        expiration_key.split(":", 1)[0]
                    )
                except ValueError as exc:
                    raise SchwabDataError(
                        "Invalid expiration map key."
                    ) from exc

                if not isinstance(strikes, dict):
                    raise SchwabDataError(
                        f"Invalid strike map for {expiration_key}."
                    )

                for strike_key, entries in strikes.items():
                    if not isinstance(strike_key, str):
                        raise SchwabDataError(
                            "Invalid option strike map key."
                        )

                    self._required_number(
                        {"strike": strike_key},
                        "strike",
                        minimum=0.0000001,
                    )

                    if not isinstance(entries, list):
                        raise SchwabDataError(
                            f"Invalid contracts for strike {strike_key}."
                        )

                    raw_count += len(entries)

                    if (
                        self._max_contracts is not None
                        and raw_count > self._max_contracts
                    ):
                        raise MarketDataResourceLimitError(
                            "Option chain exceeds the provider "
                            f"normalization limit of "
                            f"{self._max_contracts} contracts."
                        )

                    for entry in entries:
                        if not isinstance(entry, dict):
                            raise SchwabDataError(
                                "Invalid option contract entry."
                            )

                        contract_symbol = entry.get("symbol")

                        if (
                            not isinstance(contract_symbol, str)
                            or not contract_symbol.strip()
                        ):
                            raise SchwabDataError(
                                "Invalid option contract symbol."
                            )

                        identity_key = (
                            contract_symbol.strip().upper()
                        )

                        if identity_key in seen_contract_symbols:
                            raise SchwabDataError(
                                "Duplicate option contract identity "
                                "in raw provider response."
                            )

                        seen_contract_symbols.add(identity_key)

        if (
            reported_count is not None
            and reported_count != raw_count
        ):
            raise SchwabDataError(
                "Provider-reported contract count does "
                "not match the raw contract count."
            )

        return reported_count, raw_count

    def _validate_contract_identity(
        self,
        entry: dict,
        *,
        right: str,
        expiration: date,
        strike_key: str,
        map_strike: float,
    ) -> tuple[str, float, date, int]:
        """Validate contract identity independently of quote prices."""

        contract_symbol = entry.get("symbol")

        if (
            not isinstance(contract_symbol, str)
            or not contract_symbol.strip()
        ):
            raise SchwabDataError(
                "Option contract has a missing "
                "or invalid symbol."
            )

        strike = self._required_number(
            entry,
            "strikePrice",
            minimum=0.0000001,
        )

        if strike != map_strike:
            raise SchwabDataError(
                "Option strike does not match its map key."
            )

        raw_option_type = entry.get("putCall")

        if raw_option_type is not None:
            if (
                not isinstance(raw_option_type, str)
                or raw_option_type.strip().lower() != right
            ):
                raise SchwabDataError(
                    "Option type does not match its map."
                )

        entry_expiration = self._expiration(
            entry.get("expirationDate")
        )

        if entry_expiration != expiration:
            raise SchwabDataError(
                "Option expiration does not match its map key."
            )

        # Independently verify the identity encoded
        # in the provider's OCC/OSI contract symbol.
        try:
            identity = parse_option_symbol(
                contract_symbol
            )
        except OptionIdentityError as exc:
            raise SchwabDataError(
                "Invalid OCC/OSI option symbol."
            ) from exc

        if identity.expiration != expiration:
            raise SchwabDataError(
                "Encoded option expiration does not "
                "match its map key."
            )

        if identity.option_type != right:
            raise SchwabDataError(
                "Encoded option type does not "
                "match its map."
            )

        try:
            raw_strike = Decimal(
                str(entry.get("strikePrice"))
            )
            raw_map_strike = Decimal(strike_key)
        except (InvalidOperation, ValueError) as exc:
            raise SchwabDataError(
                "Invalid exact option strike."
            ) from exc

        if (
            not raw_strike.is_finite()
            or not raw_map_strike.is_finite()
            or identity.strike != raw_strike
            or identity.strike != raw_map_strike
        ):
            raise SchwabDataError(
                "Encoded option strike does not "
                "match its provider fields."
            )

        raw_root = entry.get("optionRoot")

        if raw_root is not None:
            if (
                not isinstance(raw_root, str)
                or not raw_root.strip()
                or raw_root.strip().upper()
                != identity.root
            ):
                raise SchwabDataError(
                    "Encoded option root does not "
                    "match its provider metadata."
                )

        multiplier = self._integer(
            entry,
            "multiplier",
            required=True,
            minimum=1,
        )

        return contract_symbol, strike, entry_expiration, multiplier

    def _validate_raw_contract_identities(
        self,
        payload: dict,
    ) -> list[tuple[dict, str, str, float, date, int]]:
        """Validate every contract after structural preflight."""

        validated = []

        expiration_maps = (
            ("callExpDateMap", "call"),
            ("putExpDateMap", "put"),
        )

        for map_name, right in expiration_maps:
            expiration_map = payload.get(map_name, {})

            for expiration_key, strikes in expiration_map.items():
                expiration = date.fromisoformat(
                    expiration_key.split(":", 1)[0]
                )

                for strike_key, entries in strikes.items():
                    map_strike = self._required_number(
                        {"strike": strike_key},
                        "strike",
                        minimum=0.0000001,
                    )

                    for entry in entries:
                        (
                            contract_symbol,
                            strike,
                            entry_expiration,
                            multiplier,
                        ) = self._validate_contract_identity(
                            entry,
                            right=right,
                            expiration=expiration,
                            strike_key=strike_key,
                            map_strike=map_strike,
                        )

                        validated.append(
                            (
                                entry,
                                right,
                                contract_symbol,
                                strike,
                                entry_expiration,
                                multiplier,
                            )
                        )

        return validated

    def get_option_chain(
        self,
        symbol: str,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        option_type: str | None = None,
        strike_count: int | None = None,
    ) -> OptionChain:
        symbol = self._validate_symbol(symbol)

        if from_date and to_date and from_date > to_date:
            raise ValueError("from_date cannot be after to_date.")

        if option_type not in (None, "call", "put"):
            raise ValueError("option_type must be 'call', 'put', or None.")

        if strike_count is not None and (
            isinstance(strike_count, bool)
            or not isinstance(strike_count, int)
            or strike_count <= 0
        ):
            raise ValueError("strike_count must be a positive integer.")

        contract_type = {
            None: "ALL",
            "call": "CALL",
            "put": "PUT",
        }[option_type]

        with schwab_request_lock():
            require_usable_client(self._client)
            response = self._client.get_option_chain(
                symbol,
                contract_type=contract_type,
                strike_count=strike_count,
                include_underlying_quote=True,
                strategy="SINGLE",
                from_date=from_date,
                to_date=to_date,
            )

        payload = self._json_response(response)

        if not isinstance(payload, dict):
            raise SchwabDataError("Invalid Schwab option-chain response.")

        response_symbol = payload.get("symbol")

        if (
            not isinstance(response_symbol, str)
            or response_symbol.strip().upper() != symbol
        ):
            raise SchwabDataError(
                "Option-chain response symbol does not match "
                "the requested symbol."
            )

        status = payload.get("status")

        if not isinstance(status, str) or status != "SUCCESS":
            raise SchwabDataError(
                "Option-chain response has an unsuccessful "
                "or invalid status."
            )

        underlying = payload.get("underlying")

        if underlying is not None:
            if not isinstance(underlying, dict):
                raise SchwabDataError(
                    "Invalid nested underlying symbol data."
                )

            underlying_symbol = underlying.get("symbol")

            if (
                not isinstance(underlying_symbol, str)
                or underlying_symbol.strip().upper() != symbol
            ):
                raise SchwabDataError(
                    "Nested underlying symbol does not match "
                    "the requested symbol."
                )

        underlying_price = self._required_number(
            payload,
            "underlyingPrice",
            minimum=0.0000001,
        )

        (
            provider_reported_contract_count,
            raw_contract_count,
        ) = self._preflight_option_chain(payload)

        validated_contracts = self._validate_raw_contract_identities(
            payload
        )

        contracts: list[OptionQuote] = []
        rejected_quotes: list[RejectedOptionQuote] = []
        excluded_contract_count = 0

        for (
            entry,
            right,
            contract_symbol,
            strike,
            entry_expiration,
            multiplier,
        ) in validated_contracts:
            if option_type and right != option_type:
                excluded_contract_count += 1
                continue

            if from_date and entry_expiration < from_date:
                excluded_contract_count += 1
                continue

            if to_date and entry_expiration > to_date:
                excluded_contract_count += 1
                continue

            assessment = assess_option_prices(
                entry.get("bid"),
                entry.get("ask"),
            )

            if not assessment.eligible:
                rejected_quotes.append(
                    assessment.to_rejection(contract_symbol)
                )
                continue

            if assessment.bid is None or assessment.ask is None:
                raise SchwabDataError(
                    "Eligible option price assessment "
                    "is missing normalized prices."
                )

            raw_volatility = self._optional_number(
                entry,
                "volatility",
            )

            # Schwab expresses option volatility in percent.
            implied_volatility = (
                raw_volatility / 100
                if raw_volatility is not None
                and raw_volatility > 0
                else None
            )

            contracts.append(
                OptionQuote(
                    contract=OptionContract(
                        underlying_symbol=symbol,
                        contract_symbol=contract_symbol,
                        option_type=right,
                        strike=strike,
                        expiration=entry_expiration,
                        multiplier=multiplier,
                        metadata=normalize_contract_metadata(
                            entry
                        ),
                    ),
                    bid=assessment.bid,
                    ask=assessment.ask,
                    last=self._optional_number(entry, "last"),
                    bid_size=self._integer(
                        entry, "bidSize", default=0
                    ),
                    ask_size=self._integer(
                        entry, "askSize", default=0
                    ),
                    volume=self._integer(
                        entry, "totalVolume"
                    ),
                    open_interest=self._integer(
                        entry, "openInterest"
                    ),
                    implied_volatility=implied_volatility,
                    underlying_price=underlying_price,
                    quote_timestamp=self._timestamp(
                        entry.get("quoteTimeInLong")
                    ),
                    source=self.SOURCE,
                )
            )

        ingestion_report = OptionChainIngestionReport(
            provider_reported_contract_count=(
                provider_reported_contract_count
            ),
            raw_contract_count=raw_contract_count,
            excluded_contract_count=excluded_contract_count,
            normalized_contract_count=len(contracts),
            rejected_quotes=tuple(rejected_quotes),
        )

        capture = research_volume.get()
        if capture is not None and symbol == "QQQ" and underlying:
            shares = underlying.get("totalVolume")
            if type(shares) is int and 0 <= shares < 10**12:
                capture["share_volume"] = shares

        return OptionChain(
            underlying_symbol=symbol,
            underlying_price=underlying_price,
            as_of=datetime.now(timezone.utc),
            contracts=contracts,
            ingestion_report=ingestion_report,
            metadata=normalize_chain_metadata(payload),
            underlying_observations=(
                normalize_underlying_observations(
                    payload,
                    expected_symbol=symbol,
                )
            ),
        )

    def get_historical_prices(
        self,
        symbol: str,
        *,
        start_date: date,
        end_date: date,
    ) -> list[HistoricalPriceBar]:
        symbol = self._validate_symbol(symbol)

        return self._prices(symbol, start_date, end_date, intraday=False)

    def research_five_minutes(self, symbol: str, start_date: date, end_date: date) -> list[HistoricalPriceBar]:
        """Regular-session research bars. Caller enforces complete exchange sessions."""
        from app.analytics.economy import UNIVERSE
        if symbol not in ("QQQ","SPY","IWM","TLT","SMH",*UNIVERSE):
            raise ValueError("Unsupported research symbol")
        return self._prices(symbol, start_date, end_date, intraday=True)

    def economic_history(self, symbol, start_date, end_date, *, intraday):
        """Exclude an entire malformed date only in the economic shadow lane."""
        from app.analytics.economy import UNIVERSE
        if symbol not in (UNIVERSE if intraday else ("QQQ","IWM","SPY","TLT","SMH")):
            raise ValueError("Unsupported economic history")
        return self._prices(symbol,start_date,end_date,intraday=intraday,exclude_invalid_dates=True)

    def outage_history(self, symbol):
        """Read-only December 22–23 recovery for the approved snapshot basket."""
        from app.services.market_snapshots import BASKET
        if symbol not in BASKET:
            raise ValueError("Unknown recovery symbol")
        return self._prices(symbol,date(2026,12,22),date(2026,12,23),
                            intraday=True,extended=True,exclude_invalid_dates=True)

    def _prices(self, symbol, start_date, end_date, *, intraday, exclude_invalid_dates=False, extended=False):
        if start_date > end_date:
            raise ValueError("start_date cannot be after end_date.")

        market_timezone = EXCHANGE_TIMEZONE

        start_datetime = datetime.combine(
            start_date,
            time.min,
            tzinfo=market_timezone,
        )

        end_datetime = datetime.combine(
            end_date,
            time.max,
            tzinfo=market_timezone,
        )

        with schwab_request_lock():
            require_usable_client(self._client)
            method = (self._client.get_price_history_every_five_minutes if intraday
                      else self._client.get_price_history_every_day)
            response = method(
                symbol,
                start_datetime=start_datetime,
                end_datetime=end_datetime,
                need_extended_hours_data=extended,
            )

        payload = self._json_response(response)

        if not isinstance(payload, dict):
            raise SchwabDataError("Invalid Schwab price-history response.")

        response_symbol = payload.get("symbol")

        if (
            not isinstance(response_symbol, str)
            or response_symbol.strip().upper() != symbol
        ):
            raise SchwabDataError(
                "Historical response symbol does not match "
                "the requested symbol."
            )

        empty = payload.get("empty")

        if not isinstance(empty, bool):
            raise SchwabDataError(
                "Historical response is missing a valid "
                "boolean empty status."
            )

        candles = payload.get("candles")

        if not isinstance(candles, list):
            raise SchwabDataError(
                "Schwab price-history response has no candle list."
            )

        if empty != (len(candles) == 0):
            raise SchwabDataError(
                "Historical empty status is inconsistent "
                "with the candle collection."
            )

        bars = []
        rejected = set()

        for candle in candles:
            if not isinstance(candle, dict):
                raise SchwabDataError("Invalid historical candle.")

            timestamp = self._timestamp(candle.get("datetime"))
            try:
                bars.append(
                    HistoricalPriceBar(
                        timestamp=timestamp,
                        open=self._required_number(candle, "open", minimum=0.0000001),
                        high=self._required_number(candle, "high", minimum=0.0000001),
                        low=self._required_number(candle, "low", minimum=0.0000001),
                        close=self._required_number(candle, "close", minimum=0.0000001),
                        volume=self._integer(
                            candle, "volume", required=True
                        ),
                    )
                )
            except (SchwabDataError, ValueError):
                if not exclude_invalid_dates:
                    raise
                rejected.add(exchange_date(timestamp))
        if rejected:
            bars = [b for b in bars if exchange_date(b.timestamp) not in rejected]

        if intraday:
            timestamps = {b.timestamp for b in bars}
            if len(timestamps)!=len(bars) or any(not start_date<=exchange_date(t)<=end_date
                                                 for t in timestamps):
                raise SchwabDataError("Invalid five-minute history bounds or duplicates.")
            return sorted(bars, key=lambda bar: bar.timestamp)

        seen_trading_dates: set[date] = set()

        for bar in bars:
            trading_date = exchange_date(bar.timestamp)

            if not start_date <= trading_date <= end_date:
                raise SchwabDataError(
                    "Historical candle falls outside "
                    "the requested trading-date range."
                )

            if trading_date in seen_trading_dates:
                raise SchwabDataError(
                    "Historical response contains "
                    "duplicate trading dates."
                )

            seen_trading_dates.add(trading_date)

        return sorted(bars, key=lambda bar: bar.timestamp)
