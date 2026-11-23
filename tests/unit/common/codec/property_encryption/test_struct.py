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

from neo4j._codec.packstream import Structure
from neo4j._codec.property_encryption.struct import EncryptedStruct


_FIELD_NAMES = (
    "profile_type",
    "profile_version",
    "profile_name",
    "cipher_output",
    "type_name",
    "type_encoding_scheme_major",
    "type_encoding_scheme_minor",
    "metadata",
)


class _StrSubclass(str):  # noqa: FURB189
    pass


class _BytesSubclass(bytes):
    pass


class _IntSubclass(int):
    pass


class _DictSubclass(dict):  # noqa: FURB189
    pass


def _valid_fields() -> list[object]:
    return [
        "ENVELOPE",
        1,
        "profile",
        b"encrypted",
        "TEST TYPE",
        2,
        3,
        {"key": "value"},
    ]


def _make_encrypted_struct(metadata: dict[str, object]) -> EncryptedStruct:
    return EncryptedStruct(
        profile_type="ENVELOPE",
        profile_version=1,
        profile_name="profile",
        cipher_output=b"encrypted",
        type_name="TEST TYPE",
        type_encoding_scheme_major=2,
        type_encoding_scheme_minor=3,
        metadata=metadata,
    )


def test_as_packstream_structure() -> None:
    metadata: dict[str, object] = {
        "é": 1,
        "z": 2,
        "😀": 3,
        "a": 4,
        "ä": 5,
    }
    encrypted_struct = _make_encrypted_struct(metadata)
    sorted_metadata = dict(
        sorted(metadata.items(), key=lambda item: item[0].encode("utf-8"))
    )

    structure = encrypted_struct.as_packstream_structure()

    assert structure.tag == b"e"
    assert structure.fields == [
        "ENVELOPE",
        1,
        "profile",
        b"encrypted",
        "TEST TYPE",
        2,
        3,
        sorted_metadata,
    ]
    metadata_field = structure.fields[7]
    assert list(metadata_field) == list(sorted_metadata)


def test_from_packstream_structure() -> None:
    structure = Structure(b"e", *_valid_fields())

    encrypted_struct = EncryptedStruct.from_packstream_structure(structure)

    assert encrypted_struct == _make_encrypted_struct({"key": "value"})


@pytest.mark.parametrize("tag", (b"d", b"E", b"", b"ee"))
def test_from_packstream_structure_rejects_invalid_tag(tag: bytes) -> None:
    structure = Structure(tag, *_valid_fields())

    with pytest.raises(ValueError, match="tag"):
        EncryptedStruct.from_packstream_structure(structure)


@pytest.mark.parametrize("field_count", (0, 7, 9))
def test_from_packstream_structure_rejects_invalid_field_count(
    field_count: int,
) -> None:
    fields = _valid_fields()
    if field_count > 8:
        fields += ["extra"] * (field_count - len(fields))
    else:
        fields = fields[:field_count]
    structure = Structure(b"e", *fields)

    with pytest.raises(ValueError, match="length"):
        EncryptedStruct.from_packstream_structure(structure)


@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("profile_type", b"ENVELOPE"),
        ("profile_type", _StrSubclass("ENVELOPE")),
        ("profile_version", True),
        ("profile_version", _IntSubclass(1)),
        ("profile_version", 1.0),
        ("profile_name", b"profile"),
        ("profile_name", _StrSubclass("profile")),
        ("cipher_output", "encrypted"),
        ("cipher_output", _BytesSubclass(b"encrypted")),
        ("type_name", b"TEST TYPE"),
        ("type_name", _StrSubclass("TEST TYPE")),
        ("type_encoding_scheme_major", True),
        ("type_encoding_scheme_major", _IntSubclass(2)),
        ("type_encoding_scheme_major", 2.0),
        ("type_encoding_scheme_minor", True),
        ("type_encoding_scheme_minor", _IntSubclass(3)),
        ("type_encoding_scheme_minor", 3.0),
        ("metadata", []),
        ("metadata", _DictSubclass({"key": "value"})),
        ("metadata", {b"key": "value"}),
        ("metadata", {_StrSubclass("key"): "value"}),
        ("metadata", {1: "value"}),
        ("metadata", {"ok": "cool", _StrSubclass("key"): "value", "k": "v"}),
        ("metadata", {"ok": "cool", 1: "value", "k": "v"}),
    ),
)
def test_from_packstream_structure_requires_exact_field_types(
    field_name: str, value: object
) -> None:
    fields = _valid_fields()
    fields[_FIELD_NAMES.index(field_name)] = value
    structure = Structure(b"e", *fields)

    with pytest.raises(TypeError, match=re.escape(field_name)):
        EncryptedStruct.from_packstream_structure(structure)
