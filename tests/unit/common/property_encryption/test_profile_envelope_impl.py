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

from neo4j._codec.property_encryption import (
    BoltEncodingScheme,
    SchemeVersion,
)
from neo4j._codec.property_encryption.struct import EncryptedStruct
from neo4j._property_encryption.api import (
    AadChoiceDecryption,
    AadChoiceEncryption,
)
from neo4j._property_encryption.profile_envelope_impl import (
    decrypt,
    encrypt,
    load_metadata,
    MetaData,
)
from neo4j.warnings import PreviewWarning

from ...._optional_deps import mark_skip_if_crypto_dependencies_missing


KEY = bytes(range(32))
KEY_ID = "my-cool-key-id🔥️"
IV = bytes(range(12))
ENCODED_VALUE = b"encoded value"
VALUE_SCHEME_VERSION = SchemeVersion(2, 3)
VALUE_TYPE_NAME = "TEST TYPE"
ENCODED_AAD = b"encoded aad"
AAD_SCHEME_VERSION = SchemeVersion(4, 5)
METADATA_AAD = b"metadata aad"
METADATA_AAD_SCHEME_VERSION = SchemeVersion(3, 4)
RECREATED_AAD = b"recreated aad"
EXTERNAL_AAD = b"external aad"


class _StrSubclass(str):  # noqa: FURB189
    pass


class _BytesSubclass(bytes):
    pass


class _IntSubclass(int):
    pass


def _make_metadata(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "key_id": "key-id",
        "iv": b"iv",
        "aad": b"aad",
        "aad_encoding_scheme_major": 3,
        "aad_encoding_scheme_minor": 4,
    }
    data.update(overrides)
    return data


def test_load_metadata_reads_fields() -> None:
    data = _make_metadata()

    metadata = load_metadata(data)

    assert metadata == data


def test_load_metadata_defaults_missing_aad() -> None:
    data = _make_metadata()
    del data["aad"]

    metadata = load_metadata(data)

    assert metadata == _make_metadata(aad=b"")


def test_load_metadata_ignores_unknown_entries() -> None:
    expected = _make_metadata()
    data = {**expected, "unknown": object()}

    metadata = load_metadata(data)

    assert metadata == expected


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("key_id", b"key-id"),
        ("key_id", _StrSubclass("key-id")),
        ("iv", "iv"),
        ("iv", bytearray(b"iv")),
        ("iv", _BytesSubclass(b"iv")),
        ("aad", "aad"),
        ("aad", bytearray(b"aad")),
        ("aad", _BytesSubclass(b"aad")),
        ("aad_encoding_scheme_major", True),
        ("aad_encoding_scheme_major", 3.0),
        ("aad_encoding_scheme_major", _IntSubclass(3)),
        ("aad_encoding_scheme_minor", True),
        ("aad_encoding_scheme_minor", 4.0),
        ("aad_encoding_scheme_minor", _IntSubclass(4)),
    ),
)
def test_load_metadata_requires_exact_types(field: str, value: object) -> None:
    data = _make_metadata(**{field: value})

    with pytest.raises(TypeError, match=rf"\b{re.escape(field)}\b"):
        load_metadata(data)


@pytest.mark.parametrize(
    "field",
    ("aad_encoding_scheme_major", "aad_encoding_scheme_minor"),
)
def test_load_metadata_requires_complete_aad_scheme(field: str) -> None:
    data = _make_metadata()
    del data[field]

    with pytest.raises(ValueError):
        load_metadata(data)


def test_load_metadata_defaults_to_current_aad_scheme() -> None:
    data = _make_metadata()
    del data["aad_encoding_scheme_major"]
    del data["aad_encoding_scheme_minor"]
    expected_scheme_version = BoltEncodingScheme.current_scheme.SCHEME_VERSION
    expected = _make_metadata(
        aad_encoding_scheme_major=expected_scheme_version.major,
        aad_encoding_scheme_minor=expected_scheme_version.minor,
    )

    metadata = load_metadata(data)

    assert metadata == expected


@mark_skip_if_crypto_dependencies_missing
@pytest.mark.parametrize("with_aad", (True, False))
def test_encrypt(with_aad, mocker) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    value = object()
    aad_value = "additional authenticated data"
    with pytest.warns(PreviewWarning, match=r"\bProperty encryption\b"):
        aad = (
            AadChoiceEncryption(aad_value)
            if with_aad
            else AadChoiceEncryption.none()
        )
    profile_name = "profile name"
    mocked_encode = mocker.patch.object(
        BoltEncodingScheme,
        "encode",
        return_value=(ENCODED_VALUE, VALUE_SCHEME_VERSION, VALUE_TYPE_NAME),
    )
    mocked_encode_add = mocker.patch.object(
        BoltEncodingScheme,
        "encode_add",
        return_value=(ENCODED_AAD, AAD_SCHEME_VERSION),
    )
    mocked_urandom = mocker.patch("os.urandom", return_value=IV)

    encrypted = encrypt(value, aad, KEY, KEY_ID, profile_name)

    expected_metadata: dict[str, object] = {
        "key_id": KEY_ID,
        "iv": IV,
    }
    if with_aad:
        expected_metadata.update(
            {
                "aad": ENCODED_AAD,
                "aad_encoding_scheme_major": AAD_SCHEME_VERSION.major,
                "aad_encoding_scheme_minor": AAD_SCHEME_VERSION.minor,
            }
        )
    expected_cypher_output = AESGCM(KEY).encrypt(
        IV, ENCODED_VALUE, ENCODED_AAD if with_aad else None
    )
    assert encrypted == EncryptedStruct(
        profile_type="ENVELOPE",
        profile_version=1,
        profile_name=profile_name,
        cipher_output=expected_cypher_output,
        type_name=VALUE_TYPE_NAME,
        type_encoding_scheme_major=VALUE_SCHEME_VERSION.major,
        type_encoding_scheme_minor=VALUE_SCHEME_VERSION.minor,
        metadata=expected_metadata,
    )
    mocked_encode.assert_called_once_with(value)
    assert mocked_encode.call_args.args[0] is value
    if with_aad:
        mocked_encode_add.assert_called_once_with(aad_value)
    else:
        mocked_encode_add.assert_not_called()
    mocked_urandom.assert_called_once_with(12)


@mark_skip_if_crypto_dependencies_missing
@pytest.mark.parametrize("key_length", (0, 1, 8, 16, 31, 32, 33, 64))
def test_encrypt_key_length(key_length: int, mocker) -> None:
    key = bytes(key_length)
    mocker.patch.object(
        BoltEncodingScheme,
        "encode",
        return_value=(ENCODED_VALUE, VALUE_SCHEME_VERSION, VALUE_TYPE_NAME),
    )
    with pytest.warns(PreviewWarning, match=r"\bProperty encryption\b"):
        aad = AadChoiceEncryption.none()

    if key_length == 32:
        encrypted = encrypt(object(), aad, key, KEY_ID, "profile")
        assert isinstance(encrypted, EncryptedStruct)
    else:
        with pytest.raises(ValueError, match=r"\bkey length\b"):
            encrypt(object(), aad, key, KEY_ID, "profile")


def _make_decryption_data(
    *,
    aad: bytes = EXTERNAL_AAD,
    profile_type: str = "ENVELOPE",
    profile_version: int = 1,
    profile_name: str = "profile",
) -> tuple[EncryptedStruct, MetaData]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    metadata = load_metadata(
        _make_metadata(
            iv=IV,
            aad=EXTERNAL_AAD,
            aad_encoding_scheme_major=METADATA_AAD_SCHEME_VERSION.major,
            aad_encoding_scheme_minor=METADATA_AAD_SCHEME_VERSION.minor,
        )
    )
    encrypted_struct = EncryptedStruct(
        profile_type=profile_type,
        profile_version=profile_version,
        profile_name=profile_name,
        cipher_output=AESGCM(KEY).encrypt(IV, ENCODED_VALUE, aad),
        type_name=VALUE_TYPE_NAME,
        type_encoding_scheme_major=VALUE_SCHEME_VERSION.major,
        type_encoding_scheme_minor=VALUE_SCHEME_VERSION.minor,
        metadata=dict(metadata),
    )
    return encrypted_struct, metadata


def _mock_decrypt_codecs(mocker):
    mocked_recreate_add = mocker.patch.object(
        BoltEncodingScheme,
        "recreate_encoded_add",
        return_value=RECREATED_AAD,
    )
    decoded = object()
    mocked_decode = mocker.patch.object(
        BoltEncodingScheme, "decode", return_value=decoded
    )
    return mocked_recreate_add, mocked_decode, decoded


def _external_aad_choice() -> AadChoiceDecryption:
    with pytest.warns(PreviewWarning, match=r"\bProperty encryption\b"):
        return AadChoiceDecryption.external()


@mark_skip_if_crypto_dependencies_missing
@pytest.mark.parametrize("external_aad", (True, False))
def test_decrypt(external_aad: bool, mocker) -> None:
    encrypted_struct, metadata = _make_decryption_data(
        aad=EXTERNAL_AAD if external_aad else RECREATED_AAD
    )
    mocked_recreate_add, mocked_decode, decoded = _mock_decrypt_codecs(mocker)
    aad_value = "explicit aad"
    with pytest.warns(PreviewWarning, match=r"\bProperty encryption\b"):
        aad_choice = (
            AadChoiceDecryption.external()
            if external_aad
            else AadChoiceDecryption(aad_value)
        )

    result = decrypt(encrypted_struct, metadata, aad_choice, "profile", KEY)

    assert result is decoded
    if external_aad:
        mocked_recreate_add.assert_not_called()
    else:
        mocked_recreate_add.assert_called_once_with(
            aad_value, METADATA_AAD_SCHEME_VERSION
        )
    mocked_decode.assert_called_once_with(
        ENCODED_VALUE,
        VALUE_SCHEME_VERSION,
        received_type_name=VALUE_TYPE_NAME,
    )


@mark_skip_if_crypto_dependencies_missing
def test_decrypt_rejects_wrong_profile_type(mocker) -> None:
    encrypted_struct, metadata = _make_decryption_data(
        profile_type="NOT ENVELOPE"
    )
    _mock_decrypt_codecs(mocker)

    with pytest.raises(ValueError, match=r"\bprofile type\b"):
        decrypt(
            encrypted_struct,
            metadata,
            _external_aad_choice(),
            "profile",
            KEY,
        )


@mark_skip_if_crypto_dependencies_missing
@pytest.mark.parametrize("profile_version", (-1, 0, 2))
def test_decrypt_rejects_wrong_profile_version(
    profile_version: int, mocker
) -> None:
    encrypted_struct, metadata = _make_decryption_data(
        profile_version=profile_version
    )
    _mock_decrypt_codecs(mocker)

    with pytest.raises(ValueError, match=r"\bprofile version\b"):
        decrypt(
            encrypted_struct,
            metadata,
            _external_aad_choice(),
            "profile",
            KEY,
        )


@mark_skip_if_crypto_dependencies_missing
def test_decrypt_rejects_wrong_profile_name(mocker) -> None:
    other_profile_name = "other profile"
    encrypted_struct, metadata = _make_decryption_data(
        profile_name=other_profile_name
    )
    chosen_profile = "chosen profile"
    _mock_decrypt_codecs(mocker)

    with pytest.raises(ValueError) as exc:
        decrypt(
            encrypted_struct,
            metadata,
            _external_aad_choice(),
            chosen_profile,
            KEY,
        )

    assert re.search(rf"\b{re.escape(other_profile_name)}\b", str(exc.value))
    assert re.search(rf"\b{re.escape(chosen_profile)}\b", str(exc.value))


@mark_skip_if_crypto_dependencies_missing
@pytest.mark.parametrize("key_length", (0, 1, 8, 16, 31, 32, 33, 64))
def test_decrypt_key_length(key_length: int, mocker) -> None:
    encrypted_struct, metadata = _make_decryption_data()
    _mock_decrypt_codecs(mocker)
    key = KEY if key_length == 32 else bytes(key_length)

    if key_length == 32:
        result = decrypt(
            encrypted_struct,
            metadata,
            _external_aad_choice(),
            "profile",
            key,
        )
        assert result is not None
    else:
        with pytest.raises(ValueError, match=r"\bkey length\b"):
            decrypt(
                encrypted_struct,
                metadata,
                _external_aad_choice(),
                "profile",
                key,
            )
