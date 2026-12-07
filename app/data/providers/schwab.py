from datetime import date, datetime, timezone
import math
from typing import Any

from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.options import OptionChain, OptionContract, OptionQuote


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

        payload = self._json_response(
            self._client.get_quote(symbol)
        )

        if not isinstance(payload, dict):
            raise SchwabDataError("Invalid Schwab quote response.")

        instrument = payload.get(symbol)

        if not isinstance(instrument, dict):
            raise SchwabDataError(
                f"Schwab returned no quote for {symbol}."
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

        underlying_price = self._required_number(
            payload,
            "underlyingPrice",
            minimum=0.0000001,
        )

        contracts = []

        expiration_maps = (
            ("callExpDateMap", "call"),
            ("putExpDateMap", "put"),
        )

        for map_name, right in expiration_maps:
            if option_type and right != option_type:
                continue

            expiration_map = payload.get(map_name, {})

            if not isinstance(expiration_map, dict):
                raise SchwabDataError(
                    f"Invalid option expiration map: {map_name}"
                )

            for expiration_key, strikes in expiration_map.items():
                if not isinstance(expiration_key, str):
                    raise SchwabDataError(
                        f"Invalid expiration map key: {expiration_key!r}"
                    )

                expiration_text = expiration_key.split(":", 1)[0]

                try:
                    expiration = date.fromisoformat(expiration_text)
                except ValueError as exc:
                    raise SchwabDataError(
                        f"Invalid expiration map key: {expiration_key!r}"
                    ) from exc

                if from_date and expiration < from_date:
                    continue

                if to_date and expiration > to_date:
                    continue

                if not isinstance(strikes, dict):
                    raise SchwabDataError(
                        f"Invalid strike map for {expiration_key}."
                    )

                for strike_key, entries in strikes.items():
                    if not isinstance(entries, list):
                        raise SchwabDataError(
                            f"Invalid contracts for strike {strike_key}."
                        )

                    if (
                        self._max_contracts is not None
                        and len(contracts) + len(entries)
                        > self._max_contracts
                    ):
                        raise SchwabDataError(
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

                        if not contract_symbol:
                            raise SchwabDataError(
                                "Option contract is missing its symbol."
                            )

                        strike = self._required_number(
                            entry,
                            "strikePrice",
                            minimum=0.0000001,
                        )

                        entry_expiration = self._expiration(
                            entry.get("expirationDate")
                        )

                        if entry_expiration != expiration:
                            raise SchwabDataError(
                                "Option expiration does not match its map key."
                            )

                        multiplier = self._integer(
                            entry,
                            "multiplier",
                            default=100,
                            minimum=1,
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
                                ),
                                bid=self._required_number(entry, "bid"),
                                ask=self._required_number(entry, "ask"),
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

        return OptionChain(
            underlying_symbol=symbol,
            underlying_price=underlying_price,
            as_of=datetime.now(timezone.utc),
            contracts=contracts,
        )

    def get_historical_prices(
        self,
        symbol: str,
        *,
        start_date: date,
        end_date: date,
    ) -> list[HistoricalPriceBar]:
        symbol = self._validate_symbol(symbol)

        if start_date > end_date:
            raise ValueError("start_date cannot be after end_date.")

        response = self._client.get_price_history_every_day(
            symbol,
            start_date=start_date,
            end_date=end_date,
            need_extended_hours_data=False,
        )

        payload = self._json_response(response)

        if not isinstance(payload, dict):
            raise SchwabDataError("Invalid Schwab price-history response.")

        candles = payload.get("candles")

        if not isinstance(candles, list):
            raise SchwabDataError(
                "Schwab price-history response has no candle list."
            )

        bars = []

        for candle in candles:
            if not isinstance(candle, dict):
                raise SchwabDataError("Invalid historical candle.")

            bars.append(
                HistoricalPriceBar(
                    timestamp=self._timestamp(candle.get("datetime")),
                    open=self._required_number(candle, "open", minimum=0.0000001),
                    high=self._required_number(candle, "high", minimum=0.0000001),
                    low=self._required_number(candle, "low", minimum=0.0000001),
                    close=self._required_number(candle, "close", minimum=0.0000001),
                    volume=self._integer(
                        candle, "volume", required=True
                    ),
                )
            )

        return sorted(bars, key=lambda bar: bar.timestamp)
