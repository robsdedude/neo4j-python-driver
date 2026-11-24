# Copyright (c) "Neo4j"
# Neo4j Sweden AB [https://neo4j.com]
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


from __future__ import annotations

import re

import pytest

from neo4j import _typing as t
from neo4j._codec.property_encryption import (
    BoltEncodingScheme,
    SchemeVersion,
)
from neo4j._codec.property_encryption._base import SchemeMajorVersion
from neo4j._codec.property_encryption.bolt_encoding_v1 import (
    BoltEncodingSchemeV1,
)
from neo4j.types import UnsupportedType


if t.TYPE_CHECKING:
    from pytest_mock import MockerFixture


_RECEIVED_TYPE_NAME = "TEST TYPE"
CURRENT_MAX_SCHEME = BoltEncodingSchemeV1
CURRENT_MAX_SCHEME_MAJOR = CURRENT_MAX_SCHEME.SCHEME_VERSION.major
CURRENT_MAX_SCHEME_MINOR = CURRENT_MAX_SCHEME.SCHEME_VERSION.minor


if t.TYPE_CHECKING:

    class TSchemeVersionFactory(t.Protocol):
        def __call__(
            self,
            major: int = ...,
            minor: int = ...,
            /,
            *,
            offset_from_max: bool = ...,
        ) -> SchemeVersion: ...


@pytest.fixture
def scheme_version_factory(mocker: MockerFixture) -> TSchemeVersionFactory:
    def factory(
        major: int = 0,
        minor: int = 0,
        /,
        *,
        offset_from_max: bool = False,
    ) -> SchemeVersion:
        if offset_from_max:
            major += CURRENT_MAX_SCHEME_MAJOR
            minor += CURRENT_MAX_SCHEME_MINOR
        if major < 0 or minor < 0:
            # needs to be a mock because SchemeVersion does not allow negative
            # values
            version = mocker.Mock(spec=SchemeVersion)
            version.major = major
            version.minor = minor
            version.version = (major, minor)
        else:
            version = SchemeVersion(major, minor)
        return version

    return factory


def _assert_unsupported_type(
    result: object,
    received_version: SchemeVersion,
    message_pattern: str,
) -> None:
    assert isinstance(result, UnsupportedType)
    assert result.name == _RECEIVED_TYPE_NAME
    assert result.minimum_protocol_version == received_version.version
    assert result.message is not None
    assert re.search(message_pattern, result.message.lower())


def test_known_schemes() -> None:
    assert BoltEncodingScheme.known_schemes == {
        SchemeMajorVersion(1): BoltEncodingSchemeV1
    }


def test_back_compat_schemes() -> None:
    assert BoltEncodingScheme.back_compat_schemes == {}


def test_max_supported_major() -> None:
    expected = SchemeMajorVersion(CURRENT_MAX_SCHEME_MAJOR)
    assert BoltEncodingScheme.max_supported_major == expected


@pytest.mark.parametrize(
    ("major", "minor"),
    (
        (0, 1),
        (1, 0),
        (1, 1),
    ),
)
def test_decode_rejects_future_version(
    major: int, minor: int, scheme_version_factory: TSchemeVersionFactory
) -> None:
    received_version = scheme_version_factory(
        major, minor, offset_from_max=True
    )

    result = BoltEncodingScheme.decode(
        b"data", received_version, received_type_name=_RECEIVED_TYPE_NAME
    )

    _assert_unsupported_type(
        result, received_version, r"\bfuture value encoding version\b"
    )


@pytest.mark.parametrize("major", (0,))
def test_decode_rejects_unknown_old_version(
    major: int, scheme_version_factory: TSchemeVersionFactory
) -> None:
    received_version = scheme_version_factory(major, 0)

    result = BoltEncodingScheme.decode(
        b"data", received_version, received_type_name=_RECEIVED_TYPE_NAME
    )

    _assert_unsupported_type(
        result, received_version, r"\bunknown value encoding version\b"
    )


@pytest.mark.parametrize(
    ("baseline_offset", "driver_age"),
    (
        ((-1, 0), "a newer"),
        # ((0, -1), "a newer"),  # requires some pacth version > X.0 to exist
        ((0, 1), "an older"),
        ((1, 0), "an older"),
    ),
)
def test_decode_rejects_type_baseline_version_mismatch(
    baseline_offset: tuple[int, int],
    driver_age: str,
    scheme_version_factory: TSchemeVersionFactory,
    mocker: MockerFixture,
) -> None:
    received_version = scheme_version_factory(0, -1, offset_from_max=True)
    normalized_value = object()
    mocked_decode = mocker.patch.object(
        CURRENT_MAX_SCHEME, "_decode", return_value=normalized_value
    )
    mocked_type_baseline = mocker.patch.object(
        CURRENT_MAX_SCHEME,
        "type_baseline",
        return_value=(
            scheme_version_factory(*baseline_offset, offset_from_max=True),
            "baseline type",
        ),
    )

    result = BoltEncodingScheme.decode(
        b"data", received_version, received_type_name=_RECEIVED_TYPE_NAME
    )

    _assert_unsupported_type(
        result,
        received_version,
        rf"\bvalue was encoded using {driver_age} driver\b",
    )
    mocked_decode.assert_called_once_with(b"data", received_version.minor)
    mocked_type_baseline.assert_called_once_with(normalized_value)


def test_encode_uses_current_scheme(mocker: MockerFixture) -> None:
    value = object()
    encoded_data = b"encoded data"
    normalized_value = object()
    baseline_version = SchemeVersion(1, 0)
    type_name = "type name"
    current_scheme = mocker.Mock()
    current_scheme.SCHEME_VERSION = SchemeVersion(1, 2)
    current_scheme._encode.return_value = encoded_data
    current_scheme._decode.return_value = normalized_value
    current_scheme.type_baseline.return_value = (baseline_version, type_name)
    mocker.patch.object(BoltEncodingScheme, "current_scheme", current_scheme)

    result = BoltEncodingScheme.encode(value)

    assert result == (encoded_data, baseline_version, type_name)
    current_scheme._encode.assert_called_once_with(value)
    current_scheme._decode.assert_called_once_with(
        encoded_data, current_scheme.SCHEME_VERSION.minor
    )
    current_scheme.type_baseline.assert_called_once_with(normalized_value)
    current_scheme.type_baseline_aad.assert_not_called()


def test_encode_add_uses_current_scheme(mocker: MockerFixture) -> None:
    value = object()
    encoded_data = b"encoded data"
    normalized_value = object()
    baseline_version = SchemeVersion(1, 0)
    current_scheme = mocker.Mock()
    current_scheme.SCHEME_VERSION = SchemeVersion(1, 2)
    current_scheme._encode.return_value = encoded_data
    current_scheme._decode.return_value = normalized_value
    current_scheme.type_baseline_aad.return_value = baseline_version
    mocker.patch.object(BoltEncodingScheme, "current_scheme", current_scheme)

    result = BoltEncodingScheme.encode_add(value)

    assert result == (encoded_data, baseline_version)
    current_scheme._encode.assert_called_once_with(value)
    current_scheme._decode.assert_called_once_with(
        encoded_data, current_scheme.SCHEME_VERSION.minor
    )
    current_scheme.type_baseline_aad.assert_called_once_with(normalized_value)
    current_scheme.type_baseline.assert_not_called()


def test_recreate_encoded_add_rejects_future_version(
    scheme_version_factory: TSchemeVersionFactory,
) -> None:
    received_version = scheme_version_factory(1, 0, offset_from_max=True)

    with pytest.raises(ValueError) as exc:
        BoltEncodingScheme.recreate_encoded_add("aad", received_version)

    exc_msg = str(exc.value).lower()
    assert re.search(r"\bfuture aad encoding version\b", exc_msg)


@pytest.mark.parametrize("major", (0,))
def test_recreate_encoded_add_rejects_unknown_old_version(
    major: int,
    scheme_version_factory: TSchemeVersionFactory,
) -> None:
    received_version = scheme_version_factory(major, 0)

    with pytest.raises(ValueError) as exc:
        BoltEncodingScheme.recreate_encoded_add("aad", received_version)

    exc_msg = str(exc.value).lower()
    assert re.search(r"\bunknown aad encoding version\b", exc_msg)


@pytest.mark.parametrize(
    ("baseline_offset", "driver_age"),
    (
        ((-1, 0), "a newer"),
        # ((0, -1), "a newer"),  # requires some pacth version > X.0 to exist
        ((0, 1), "an older"),
        ((1, 0), "an older"),
    ),
)
def test_recreate_encoded_add_rejects_type_baseline_version_mismatch(
    baseline_offset: SchemeVersion,
    driver_age: str,
    scheme_version_factory: TSchemeVersionFactory,
    mocker: MockerFixture,
) -> None:
    received_version = scheme_version_factory(0, -1, offset_from_max=True)
    normalized_value = object()
    mocker.patch.object(
        CURRENT_MAX_SCHEME, "_encode", return_value=b"encoded aad"
    )
    mocker.patch.object(
        CURRENT_MAX_SCHEME, "_decode", return_value=normalized_value
    )
    mocked_type_baseline_aad = mocker.patch.object(
        CURRENT_MAX_SCHEME,
        "type_baseline_aad",
        return_value=scheme_version_factory(
            *baseline_offset, offset_from_max=True
        ),
    )

    with pytest.raises(ValueError) as exc:
        BoltEncodingScheme.recreate_encoded_add("aad", received_version)

    exc_msg = str(exc.value).lower()
    assert re.search(rf"\b{driver_age} driver\b", exc_msg)
    mocked_type_baseline_aad.assert_called_once_with(normalized_value)


def test_recreate_encoded_add_uses_type_baseline_aad(
    mocker: MockerFixture,
) -> None:
    value = object()
    encoded_data = b"encoded aad"
    normalized_value = object()
    received_version = CURRENT_MAX_SCHEME.SCHEME_VERSION
    mocked_encode = mocker.patch.object(
        CURRENT_MAX_SCHEME, "_encode", return_value=encoded_data
    )
    mocked_decode = mocker.patch.object(
        CURRENT_MAX_SCHEME, "_decode", return_value=normalized_value
    )
    mocked_type_baseline_aad = mocker.patch.object(
        CURRENT_MAX_SCHEME,
        "type_baseline_aad",
        return_value=received_version,
    )
    mocked_type_baseline = mocker.patch.object(
        CURRENT_MAX_SCHEME, "type_baseline"
    )

    result = BoltEncodingScheme.recreate_encoded_add(value, received_version)

    assert result == encoded_data
    mocked_encode.assert_called_once_with(value)
    mocked_decode.assert_called_once_with(encoded_data, received_version.minor)
    mocked_type_baseline_aad.assert_called_once_with(normalized_value)
    mocked_type_baseline.assert_not_called()
