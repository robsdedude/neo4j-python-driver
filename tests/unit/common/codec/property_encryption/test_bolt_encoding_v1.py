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

from uuid import UUID

import pytest
import pytz

from neo4j._codec.hydration.bolt.v3 import (
    HydrationHandler as HydrationHandlerV3,
)
from neo4j._codec.packstream.v2 import (
    Packer as PackerV2,
    Unpacker as UnpackerV2,
)
from neo4j._codec.property_encryption import SchemeVersion
from neo4j._codec.property_encryption.bolt_encoding_v1 import (
    BoltEncodingSchemeV1,
)
from neo4j._sync.io._bolt._bolt6 import Bolt6x1
from neo4j.spatial import (
    CartesianPoint,
    Point,
    WGS84Point,
)
from neo4j.time import (
    Date,
    DateTime,
    Duration,
    Time,
)
from neo4j.vector import Vector


_BASELINE = {
    typ: SchemeVersion(1, 0)
    for typ in (
        "BOOLEAN",
        "DATE",
        "DURATION",
        "FLOAT",
        "INTEGER",
        "LIST",
        "LOCAL DATETIME",
        "LOCAL TIME",
        "POINT",
        "POINT",
        "STRING",
        "VECTOR",
        "ZONED DATETIME",
        "ZONED DATETIME",
        "ZONED TIME",
        "UUID",
        "BYTES",
        "NULL",
    )
}
_OFFSET_DATE_TIME = DateTime(2024, 1, 2, 3, 4, 5, tzinfo=pytz.FixedOffset(60))
_NAMED_DATE_TIME = DateTime(
    2024,
    1,
    2,
    3,
    4,
    5,
    tzinfo=pytz.timezone("Europe/Stockholm"),
)
_VECTOR = Vector([1, 2], "i64")

_TYPE_BASELINE_CASES = (
    (True, "BOOLEAN"),
    (False, "BOOLEAN"),
    (Date(2024, 1, 2), "DATE"),
    (Duration(months=1, days=2, seconds=3), "DURATION"),
    (1.5, "FLOAT"),
    (1, "INTEGER"),
    ([1, 2], "LIST"),
    (DateTime(2024, 1, 2, 3, 4, 5), "LOCAL DATETIME"),
    (Time(3, 4, 5), "LOCAL TIME"),
    (CartesianPoint((1, 2)), "POINT"),
    (CartesianPoint((1, 2, 3)), "POINT"),
    (WGS84Point((1, 2)), "POINT"),
    (WGS84Point((1, 2, 3)), "POINT"),
    ("string", "STRING"),
    (_VECTOR, "VECTOR"),
    (_OFFSET_DATE_TIME, "ZONED DATETIME"),
    (_NAMED_DATE_TIME, "ZONED DATETIME"),
    (Time(3, 4, 5, tzinfo=pytz.UTC), "ZONED TIME"),
    (UUID(int=0), "UUID"),
    (b"bytes", "BYTES"),
    (None, "NULL"),
)
_AAD_TYPE_NAMES = {
    "BOOLEAN",
    "DATE",
    "INTEGER",
    "LOCAL TIME",
    "POINT",
    "STRING",
    "ZONED TIME",
    "UUID",
    "BYTES",
}


def _custom_point(srid: int, *coords: float) -> Point:
    point = Point(coords)
    point.srid = srid
    return point


def test_scheme_version() -> None:
    assert BoltEncodingSchemeV1.SCHEME_VERSION == SchemeVersion(1, 0)  # noqa: SIM300


def test_compatible_scheme_versions() -> None:
    assert BoltEncodingSchemeV1.COMPATIBLE_SCHEME_VERSIONS == ()


def test_packer_is_bolt6x1_packstream_v2() -> None:
    assert BoltEncodingSchemeV1.PACKER_CLS is Bolt6x1.PACKER_CLS
    assert BoltEncodingSchemeV1.PACKER_CLS is PackerV2


def test_unpacker_is_bolt6x1_packstream_v2() -> None:
    assert BoltEncodingSchemeV1.UNPACKER_CLS is Bolt6x1.UNPACKER_CLS
    assert BoltEncodingSchemeV1.UNPACKER_CLS is UnpackerV2


def test_hydration_handler_is_bolt6x1_hydration_v3() -> None:
    assert Bolt6x1.HYDRATION_HANDLER_CLS is HydrationHandlerV3
    assert (
        type(BoltEncodingSchemeV1.HYDRATION_HANDLER)
        is Bolt6x1.HYDRATION_HANDLER_CLS
    )
    assert type(BoltEncodingSchemeV1.HYDRATION_HANDLER) is HydrationHandlerV3


def test_encode_forwards_to_packer(mocker) -> None:
    value = object()
    encoded_data = bytearray(b"encoded data")
    mocked_packer_cls = mocker.patch.object(BoltEncodingSchemeV1, "PACKER_CLS")
    packable_buffer = mocked_packer_cls.new_packable_buffer.return_value
    packable_buffer.data = encoded_data
    mocked_packer = mocked_packer_cls.return_value
    mocked_hydration_handler = mocker.patch.object(
        BoltEncodingSchemeV1, "HYDRATION_HANDLER"
    )
    hydration_scope = mocked_hydration_handler.new_hydration_scope.return_value

    result = BoltEncodingSchemeV1._encode(value)

    assert result == encoded_data
    mocked_packer_cls.new_packable_buffer.assert_called_once_with()
    mocked_packer_cls.assert_called_once_with(packable_buffer)
    mocked_packer.pack.assert_called_once_with(
        value, dehydration_hooks=hydration_scope.dehydration_hooks
    )
    mocked_hydration_handler.new_hydration_scope.assert_called_once_with()


def test_decode_forwards_to_unpacker(mocker) -> None:
    data = b"encoded data"
    decoded_value = object()
    mocked_unpacker_cls = mocker.patch.object(
        BoltEncodingSchemeV1, "UNPACKER_CLS"
    )
    unpackable_buffer = mocked_unpacker_cls.new_unpackable_buffer.return_value
    mocked_unpacker = mocked_unpacker_cls.return_value
    mocked_unpacker.unpack.return_value = decoded_value
    mocked_hydration_handler = mocker.patch.object(
        BoltEncodingSchemeV1, "HYDRATION_HANDLER"
    )
    hydration_scope = mocked_hydration_handler.new_hydration_scope.return_value

    result = BoltEncodingSchemeV1._decode(data, 0)

    assert result is decoded_value
    mocked_unpacker_cls.new_unpackable_buffer.assert_called_once_with(data)
    mocked_unpacker_cls.assert_called_once_with(unpackable_buffer)
    mocked_unpacker.unpack.assert_called_once_with(
        hydration_hooks=hydration_scope.hydration_hooks
    )
    mocked_hydration_handler.new_hydration_scope.assert_called_once_with()


@pytest.mark.parametrize(("value", "type_name"), _TYPE_BASELINE_CASES)
def test_type_baseline(value: object, type_name: str) -> None:
    baseline = _BASELINE[type_name]
    assert BoltEncodingSchemeV1.type_baseline(value) == (baseline, type_name)


@pytest.mark.parametrize(
    ("value", "inner_type"),
    (
        ([], None),
        (["a", "b"], "STRING"),
        ([Date(2024, 1, 2), Date(2024, 1, 3)], "DATE"),
        ([CartesianPoint((1, 2)), CartesianPoint((3, 4))], "POINT"),
        ([WGS84Point((1, 2, 3)), WGS84Point((4, 5, 6))], "POINT"),
    ),
)
def test_type_baseline_accepts_valid_lists(
    value: list[object], inner_type: str | None
) -> None:
    baseline = _BASELINE["LIST"]
    if inner_type is not None:
        baseline = max(_BASELINE[inner_type], baseline)
    assert BoltEncodingSchemeV1.type_baseline(value) == (baseline, "LIST")


@pytest.mark.parametrize(
    "value",
    (
        [1, "2"],
        [True, 1],
        [1, 1.5],
        [None],
        [1, None],
        [[1, 2]],
        [_VECTOR],
        [{"a": "b"}],
        [CartesianPoint((1, 2)), CartesianPoint((1, 2, 3))],
        [CartesianPoint((1, 2)), WGS84Point((1, 2))],
        [WGS84Point((1, 2)), WGS84Point((1, 2, 3))],
        [_custom_point(123, 1, 2), _custom_point(456, 1, 2)],
        [_custom_point(123, 1, 2), _custom_point(123, 1, 2, 3)],
        [Time(3, 4, 5, tzinfo=pytz.UTC), Time(3, 4, 5)],
        [DateTime(2024, 1, 2, 3, 4, 5), _OFFSET_DATE_TIME],
        [Time(3, 4, 5, tzinfo=pytz.UTC), _OFFSET_DATE_TIME],
        [DateTime(2024, 1, 2, 3, 4, 5), Time(3, 4, 5)],
    ),
)
@pytest.mark.parametrize("reverse", (True, False))
def test_type_baseline_rejects_invalid_lists(
    value: list[object], reverse: bool
) -> None:
    if reverse:
        value.reverse()
    with pytest.raises(TypeError):
        BoltEncodingSchemeV1.type_baseline(value)


@pytest.mark.parametrize("value", ({"a": "b"}, object()))
def test_type_baseline_rejects_unsupported_values(value: object) -> None:
    with pytest.raises(TypeError):
        BoltEncodingSchemeV1.type_baseline(value)


@pytest.mark.parametrize(
    ("value", "type_name"),
    tuple(case for case in _TYPE_BASELINE_CASES if case[1] in _AAD_TYPE_NAMES),
)
def test_type_baseline_aad_accepts_supported_types(
    value: object, type_name: str
) -> None:
    baseline = _BASELINE[type_name]
    assert BoltEncodingSchemeV1.type_baseline_aad(value) == baseline


@pytest.mark.parametrize(
    ("value", "type_name"),
    tuple(
        case for case in _TYPE_BASELINE_CASES if case[1] not in _AAD_TYPE_NAMES
    ),
)
def test_type_baseline_aad_rejects_other_property_types(
    value: object, type_name: str
) -> None:
    with pytest.raises(TypeError):
        BoltEncodingSchemeV1.type_baseline_aad(value)


def test_type_baseline_aad_rejects_unsupported_value() -> None:
    with pytest.raises(TypeError):
        BoltEncodingSchemeV1.type_baseline_aad({"a": "b"})
