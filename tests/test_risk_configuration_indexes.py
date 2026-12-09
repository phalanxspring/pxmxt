from copy import copy, deepcopy
from dataclasses import (
    FrozenInstanceError,
    asdict,
    astuple,
    fields,
    replace,
)
from inspect import signature
from types import MappingProxyType
import json
import pickle

import pytest

from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    PositionGreekLimitConfig,
    RiskLimitConfig,
    UnderlyingGreekLimitConfig,
)


PUBLIC_FIELDS = (
    "max_total_max_loss",
    "max_total_capital_at_risk",
    "max_buying_power_requirement",
    "max_abs_delta",
    "max_abs_gamma",
    "max_abs_vega",
    "max_abs_rho",
    "max_underlying_risk_pct",
    "max_position_risk_pct",
    "max_stress_loss",
    "warning_threshold_pct",
    "max_abs_theta",
    "max_gross_delta",
    "max_gross_gamma",
    "max_gross_theta",
    "max_gross_vega",
    "max_gross_rho",
    "default_underlying_greek_limits",
    "underlying_greek_limits",
    "default_position_greek_limits",
    "position_greek_limits",
)

DEFAULT = GreekExposureLimits(max_abs_delta=100.0)
EXPLICIT = GreekExposureLimits(max_gross_gamma=50.0)
DISABLED = GreekExposureLimits()
ZERO = GreekExposureLimits(max_abs_theta=0.0)


def make_config():
    return RiskLimitConfig(
        default_underlying_greek_limits=DEFAULT,
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig("SPY", EXPLICIT),
            UnderlyingGreekLimitConfig("QQQ", DISABLED),
            UnderlyingGreekLimitConfig("IWM", ZERO),
        ),
        default_position_greek_limits=DEFAULT,
        position_greek_limits=(
            PositionGreekLimitConfig("P001", EXPLICIT),
            PositionGreekLimitConfig("p001", DISABLED),
            PositionGreekLimitConfig(" P001 ", ZERO),
        ),
    )


def test_public_constructor_and_fields():
    config = make_config()

    assert tuple(
        signature(RiskLimitConfig).parameters
    ) == PUBLIC_FIELDS

    assert tuple(
        field.name for field in fields(config)
    ) == PUBLIC_FIELDS

    assert tuple(asdict(config)) == PUBLIC_FIELDS
    assert len(astuple(config)) == len(PUBLIC_FIELDS)


@pytest.mark.parametrize(
    "symbol,expected",
    (
        ("SPY", EXPLICIT),
        ("spy", EXPLICIT),
        (" SPY ", EXPLICIT),
        ("sPy", EXPLICIT),
        ("QQQ", DISABLED),
        (" qqq ", DISABLED),
        ("IWM", ZERO),
        ("AAPL", DEFAULT),
        ("MSFT", DEFAULT),
    ),
)
def test_underlying_resolution(symbol, expected):
    config = make_config()

    assert (
        config.greek_limits_for_underlying(symbol)
        is expected
    )


@pytest.mark.parametrize(
    "position_id,expected",
    (
        ("P001", EXPLICIT),
        ("p001", DISABLED),
        (" P001 ", ZERO),
        ("P001 ", DEFAULT),
        (" P001", DEFAULT),
        ("P002", DEFAULT),
        ("ABSENT", DEFAULT),
    ),
)
def test_exact_position_resolution(position_id, expected):
    config = make_config()

    assert (
        config.greek_limits_for_position(position_id)
        is expected
    )


@pytest.mark.parametrize(
    "identity",
    (None, True, False, 1, [], {}, "", " ", "\t"),
)
@pytest.mark.parametrize(
    "resolver",
    (
        "greek_limits_for_underlying",
        "greek_limits_for_position",
    ),
)
def test_invalid_lookup_identity(identity, resolver):
    config = make_config()

    with pytest.raises(ValueError):
        getattr(config, resolver)(identity)


@pytest.mark.parametrize(
    "index_name",
    (
        "_underlying_greek_limit_index",
        "_position_greek_limit_index",
    ),
)
def test_index_immutability(index_name):
    config = make_config()
    index = getattr(config, index_name)

    assert isinstance(index, MappingProxyType)

    with pytest.raises(TypeError):
        index["NEW"] = DEFAULT

    with pytest.raises(FrozenInstanceError):
        setattr(config, index_name, {})


def test_indexes_match_authoritative_configuration():
    config = make_config()

    assert dict(config._underlying_greek_limit_index) == {
        entry.underlying_symbol: entry.limits
        for entry in config.underlying_greek_limits
    }

    assert dict(config._position_greek_limit_index) == {
        entry.position_id: entry.limits
        for entry in config.position_greek_limits
    }


def test_independent_configuration_instances():
    first = make_config()
    second = make_config()

    assert first == second

    assert (
        first._underlying_greek_limit_index
        is not second._underlying_greek_limit_index
    )

    assert (
        first._position_greek_limit_index
        is not second._position_greek_limit_index
    )


def test_public_representation_excludes_indexes():
    config = make_config()

    representation = repr(config)
    serialized = asdict(config)
    state = config.__getstate__()

    for name in (
        "_underlying_greek_limit_index",
        "_position_greek_limit_index",
    ):
        assert name not in representation
        assert name not in serialized
        assert name not in state

    assert tuple(state) == PUBLIC_FIELDS

    encoded = json.dumps(serialized, sort_keys=True)
    assert json.loads(encoded)["warning_threshold_pct"] == 80.0


@pytest.mark.parametrize(
    "operation",
    (
        copy,
        deepcopy,
        replace,
        lambda value: pickle.loads(pickle.dumps(value)),
    ),
    ids=("copy", "deepcopy", "replace", "pickle"),
)
def test_configuration_roundtrip(operation):
    original = make_config()
    restored = operation(original)

    assert restored == original
    assert hash(restored) == hash(original)
    assert repr(restored) == repr(original)
    assert asdict(restored) == asdict(original)
    assert astuple(restored) == astuple(original)

    for entry in restored.underlying_greek_limits:
        assert (
            restored.greek_limits_for_underlying(
                entry.underlying_symbol
            )
            is entry.limits
        )

    for entry in restored.position_greek_limits:
        assert (
            restored.greek_limits_for_position(
                entry.position_id
            )
            is entry.limits
        )

    assert not restored.greek_limits_for_position(
        "p001"
    ).enabled

    assert restored.greek_limits_for_position(
        " P001 "
    ).enabled


@pytest.mark.parametrize(
    "protocol",
    range(pickle.HIGHEST_PROTOCOL + 1),
)
def test_pickle_protocols(protocol):
    config = make_config()

    restored = pickle.loads(
        pickle.dumps(config, protocol=protocol)
    )

    assert restored == config
    assert hash(restored) == hash(config)

    assert restored.greek_limits_for_position(
        "P001"
    ) == EXPLICIT

    assert restored.greek_limits_for_underlying(
        "spy"
    ) == EXPLICIT


def test_legacy_state_restoration():
    original = make_config()

    state = {
        field.name: getattr(original, field.name)
        for field in fields(original)
    }

    restored = RiskLimitConfig.__new__(RiskLimitConfig)
    restored.__setstate__(state)

    assert restored == original

    assert restored.greek_limits_for_position(
        "P001"
    ) is EXPLICIT

    assert restored.greek_limits_for_underlying(
        "SPY"
    ) is EXPLICIT


def test_older_state_missing_optional_fields():
    restored = RiskLimitConfig.__new__(RiskLimitConfig)

    restored.__setstate__({
        "max_abs_delta": 100.0,
    })

    assert restored.max_abs_delta == 100.0
    assert restored.greek_limits_for_position("P001") is None
    assert restored.greek_limits_for_underlying("SPY") is None


def test_restoration_revalidates_configuration():
    restored = RiskLimitConfig.__new__(RiskLimitConfig)

    with pytest.raises(ValueError):
        restored.__setstate__({
            "warning_threshold_pct": -1.0,
        })


def test_replacement_rebuilds_indexes():
    original = make_config()

    updated = replace(
        original,
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig("AAPL", ZERO),
        ),
        position_greek_limits=(
            PositionGreekLimitConfig("P002", ZERO),
        ),
    )

    assert updated.greek_limits_for_underlying(
        "SPY"
    ) is DEFAULT

    assert updated.greek_limits_for_underlying(
        "AAPL"
    ) is ZERO

    assert updated.greek_limits_for_position(
        "P001"
    ) is DEFAULT

    assert updated.greek_limits_for_position(
        "P002"
    ) is ZERO

    assert original.greek_limits_for_underlying(
        "SPY"
    ) is EXPLICIT

    assert original.greek_limits_for_position(
        "P001"
    ) is EXPLICIT


def test_replacement_clears_indexes():
    original = make_config()

    updated = replace(
        original,
        underlying_greek_limits=(),
        position_greek_limits=(),
    )

    assert not updated._underlying_greek_limit_index
    assert not updated._position_greek_limit_index

    assert updated.greek_limits_for_position(
        "P001"
    ) is DEFAULT

    assert updated.greek_limits_for_underlying(
        "SPY"
    ) is DEFAULT


def test_default_replacement_preserves_explicit_entries():
    original = make_config()

    updated = replace(
        original,
        default_position_greek_limits=ZERO,
        default_underlying_greek_limits=ZERO,
    )

    assert updated.greek_limits_for_position(
        "MISSING"
    ) is ZERO

    assert updated.greek_limits_for_underlying(
        "MISSING"
    ) is ZERO

    assert updated.greek_limits_for_position(
        "P001"
    ) is EXPLICIT

    assert updated.greek_limits_for_underlying(
        "SPY"
    ) is EXPLICIT


def test_empty_configuration():
    config = RiskLimitConfig()

    assert not config._underlying_greek_limit_index
    assert not config._position_greek_limit_index

    assert config.greek_limits_for_position("P001") is None
    assert config.greek_limits_for_underlying("SPY") is None


@pytest.mark.parametrize(
    "scope,entry_type,field,resolver",
    (
        (
            "position",
            PositionGreekLimitConfig,
            "position_greek_limits",
            "greek_limits_for_position",
        ),
        (
            "underlying",
            UnderlyingGreekLimitConfig,
            "underlying_greek_limits",
            "greek_limits_for_underlying",
        ),
    ),
)
@pytest.mark.parametrize(
    "size",
    (1, 10, 100, 1000, 10000),
)
def test_large_index_resolution(
    scope, entry_type, field, resolver, size
):
    identities = tuple(
        f"P{i:06d}" for i in range(size)
    )

    configurations = (
        DEFAULT,
        EXPLICIT,
        DISABLED,
        ZERO,
    )

    entries = tuple(
        entry_type(
            identity,
            configurations[i % len(configurations)],
        )
        for i, identity in enumerate(identities)
    )

    config = RiskLimitConfig(**{field: entries})
    resolve = getattr(config, resolver)

    for i, identity in enumerate(identities):
        assert resolve(identity) is entries[i].limits
        assert resolve(f"MISSING{i:06d}") is None


class IterationGuardTuple(tuple):
    """Permit construction, then prohibit sequential traversal."""

    blocked = False

    def __iter__(self):
        if self.blocked:
            raise AssertionError(
                "Configuration lookup traversed source entries."
            )

        return super().__iter__()


@pytest.mark.parametrize(
    "scope,entry_type,field,resolver",
    (
        (
            "position",
            PositionGreekLimitConfig,
            "position_greek_limits",
            "greek_limits_for_position",
        ),
        (
            "underlying",
            UnderlyingGreekLimitConfig,
            "underlying_greek_limits",
            "greek_limits_for_underlying",
        ),
    ),
)
def test_lookup_does_not_iterate_source_entries(
    scope, entry_type, field, resolver
):
    entries = IterationGuardTuple(
        entry_type(f"P{i:06d}", EXPLICIT)
        for i in range(1000)
    )

    config = RiskLimitConfig(**{field: entries})

    entries.blocked = True

    resolve = getattr(config, resolver)

    assert resolve("P000000") is EXPLICIT
    assert resolve("P000500") is EXPLICIT
    assert resolve("P000999") is EXPLICIT
    assert resolve("MISSING") is None


def test_duplicate_normalized_underlying_rejected():
    with pytest.raises(ValueError):
        RiskLimitConfig(
            underlying_greek_limits=(
                UnderlyingGreekLimitConfig("SPY", DEFAULT),
                UnderlyingGreekLimitConfig(" spy ", EXPLICIT),
            ),
        )


def test_duplicate_position_rejected():
    with pytest.raises(ValueError):
        RiskLimitConfig(
            position_greek_limits=(
                PositionGreekLimitConfig("P001", DEFAULT),
                PositionGreekLimitConfig("P001", EXPLICIT),
            ),
        )
@pytest.mark.parametrize(
    "replacement_state",
    (
        {},
        {"max_abs_gamma": 1000.0},
        {"warning_threshold_pct": -1.0},
    ),
)
def test_initialized_configuration_rejects_restoration(
    replacement_state,
):
    configuration = make_config()

    original_state = configuration.__getstate__()
    original_hash = hash(configuration)
    original_position_index = (
        configuration._position_greek_limit_index
    )
    original_underlying_index = (
        configuration._underlying_greek_limit_index
    )

    mapping = {configuration: "original"}
    collection = {configuration}

    with pytest.raises(
        AttributeError,
        match="Cannot restore an initialized RiskLimitConfig",
    ):
        configuration.__setstate__(replacement_state)

    assert configuration.__getstate__() == original_state
    assert hash(configuration) == original_hash

    assert (
        configuration._position_greek_limit_index
        is original_position_index
    )
    assert (
        configuration._underlying_greek_limit_index
        is original_underlying_index
    )

    assert mapping[configuration] == "original"
    assert configuration in collection


def test_initialized_configuration_rejects_identical_state():
    configuration = make_config()

    with pytest.raises(AttributeError):
        configuration.__setstate__(
            configuration.__getstate__()
        )


def test_default_configuration_rejects_restoration():
    configuration = RiskLimitConfig()

    with pytest.raises(AttributeError):
        configuration.__setstate__(
            {"max_abs_gamma": 1000.0}
        )

    assert configuration.max_abs_gamma is None


def test_restored_configuration_rejects_second_restoration():
    configuration = RiskLimitConfig.__new__(
        RiskLimitConfig
    )

    configuration.__setstate__(
        {"max_abs_gamma": 100.0}
    )

    original_hash = hash(configuration)

    with pytest.raises(AttributeError):
        configuration.__setstate__(
            {"max_abs_gamma": 1000.0}
        )

    assert configuration.max_abs_gamma == 100.0
    assert hash(configuration) == original_hash


def test_failed_restoration_allows_valid_retry():
    configuration = RiskLimitConfig.__new__(
        RiskLimitConfig
    )

    with pytest.raises(ValueError):
        configuration.__setstate__(
            {"warning_threshold_pct": -1.0}
        )

    assert vars(configuration) == {}

    configuration.__setstate__(
        {"max_abs_gamma": 100.0}
    )

    assert configuration.max_abs_gamma == 100.0
    assert configuration.greek_limits_for_position(
        "P001"
    ) is None

    assert configuration.greek_limits_for_underlying(
        "SPY"
    ) is None
