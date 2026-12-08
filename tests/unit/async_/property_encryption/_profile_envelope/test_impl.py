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
from neo4j._async.property_encryption.profile_envelope import (
    decrypt,
    encrypt,
)

from ....._async_compat import mark_async_test
from ....common.property_encryption._preview import (
    AadChoiceDecryption,
    AadChoiceEncryption,
    KeyChoice,
)


if t.TYPE_CHECKING:
    from neo4j._codec.property_encryption.struct import EncryptedStruct

    from ...._mock import ReturnTrackingMock
    from .conftest import AsyncTestingEnvelopePropertyEncryptionProfile


KEY_ALIAS = "key-alias"


@pytest.mark.parametrize("by_alias", (True, False))
@pytest.mark.parametrize("key_cache_hit", (True, False))
@pytest.mark.parametrize("alias_cache_hit", (True, False))
@mark_async_test
async def test_encrypt(
    by_alias: bool,
    key_cache_hit: bool,
    alias_cache_hit: bool,
    async_profile: AsyncTestingEnvelopePropertyEncryptionProfile,
    mocked_encrypt_primitive: ReturnTrackingMock,
    mocked_struct_encode: ReturnTrackingMock,
) -> None:
    encap_service = async_profile._key_encapsulation_service
    key_repo = async_profile._key_repository
    key, key_record = await async_profile._create_key(
        KEY_ALIAS if by_alias else None,
        key_cache=key_cache_hit,
        alias_cache=alias_cache_hit,
    )
    async_profile._reset_mocks()

    value = object()
    aad = t.cast(AadChoiceEncryption, object())
    key_choice = (
        KeyChoice(alias=KEY_ALIAS) if by_alias else KeyChoice(id=key_record.id)
    )
    encypted = await encrypt(value, aad, key_choice, async_profile)

    mocked_encrypt_primitive.assert_called_once_with(
        value, aad, key.secret_key, key_record.id, async_profile.name
    )
    struct = mocked_encrypt_primitive.call_return_values[0]
    mocked_struct_encode.assert_called_once_with(struct)
    assert encypted is mocked_struct_encode.call_return_values[0]
    expect_key_from_cache = (
        alias_cache_hit and key_cache_hit if by_alias else key_cache_hit
    )
    if expect_key_from_cache:
        assert not encap_service.mock_calls
        assert not key_repo.mock_calls
    else:
        if by_alias and not alias_cache_hit:
            key_repo.find_by_id.assert_not_called()  # type: ignore[attr-defined]
            key_repo.find_by_alias.assert_awaited_once_with(KEY_ALIAS)  # type: ignore[attr-defined]
        else:
            key_repo.find_by_alias.assert_not_called()  # type: ignore[attr-defined]
            key_repo.find_by_id.assert_awaited_once_with(key_record.id)  # type: ignore[attr-defined]
        encap_service.decapsulate.assert_awaited_once_with(  # type: ignore[attr-defined]
            key.encapsulation, key.metadata
        )


@pytest.mark.parametrize("key_cache_hit", (True, False))
@pytest.mark.parametrize("alias_cache_hit", (True, False))
@mark_async_test
async def test_decrypt(
    key_cache_hit: bool,
    alias_cache_hit: bool,
    async_profile: AsyncTestingEnvelopePropertyEncryptionProfile,
    mocked_decrypt_primitive: ReturnTrackingMock,
    encrypted_struct: EncryptedStruct,
    mocked_load_metadata: ReturnTrackingMock,
) -> None:
    encap_service = async_profile._key_encapsulation_service
    key_repo = async_profile._key_repository
    key, key_record = await async_profile._create_key(
        KEY_ALIAS,
        key_cache=key_cache_hit,
        alias_cache=alias_cache_hit,
    )
    mocked_load_metadata.return_value["key_id"] = key_record.id
    async_profile._reset_mocks()

    aad = t.cast(AadChoiceDecryption, object())
    decrypted = await decrypt(encrypted_struct, aad, async_profile)

    assert decrypted is mocked_decrypt_primitive.call_return_values[0]
    mocked_load_metadata.assert_called_once_with(encrypted_struct.metadata)
    metadata = mocked_load_metadata.call_return_values[0]
    if key_cache_hit:
        assert not encap_service.mock_calls
        assert not key_repo.mock_calls
    else:
        key_repo.find_by_id.assert_awaited_once_with(metadata["key_id"])  # type: ignore[attr-defined]
        encap_service.decapsulate.assert_awaited_once_with(  # type: ignore[attr-defined]
            key.encapsulation, key.metadata
        )
    mocked_decrypt_primitive.assert_called_once_with(
        encrypted_struct, metadata, aad, async_profile.name, key.secret_key
    )


@pytest.mark.parametrize(
    ("by_alias", "alias_cache_hit"),
    (
        (False, False),
        (True, False),
        (True, True),
    ),
)
@mark_async_test
async def test_encrypt_non_existing_key(
    by_alias: bool,
    alias_cache_hit: bool,
    async_profile: AsyncTestingEnvelopePropertyEncryptionProfile,
    mocked_encrypt_primitive: ReturnTrackingMock,
    mocked_struct_encode: ReturnTrackingMock,
) -> None:
    encap_service = async_profile._key_encapsulation_service
    key_repo = async_profile._key_repository
    _, key_record = await async_profile._create_key(
        KEY_ALIAS if by_alias else None,
        key_cache=False,
        alias_cache=alias_cache_hit,
    )
    await key_repo.delete_by_id(key_record.id)
    async_profile._reset_mocks()

    value = object()
    aad = t.cast(AadChoiceEncryption, object())
    key_choice = (
        KeyChoice(alias=KEY_ALIAS) if by_alias else KeyChoice(id=key_record.id)
    )
    match = (
        f"{re.escape(repr(KEY_ALIAS))}"
        if by_alias and not alias_cache_hit
        else f"{re.escape(repr(key_record.id))}"
    )
    with pytest.raises(KeyError, match=match):
        await encrypt(value, aad, key_choice, async_profile)

    if by_alias and not alias_cache_hit:
        key_repo.find_by_alias.assert_awaited_once_with(KEY_ALIAS)  # type: ignore[attr-defined]
        key_repo.find_by_id.assert_not_called()  # type: ignore[attr-defined]
    else:
        key_repo.find_by_id.assert_awaited_once_with(key_record.id)  # type: ignore[attr-defined]
        key_repo.find_by_alias.assert_not_called()  # type: ignore[attr-defined]
    encap_service.decapsulate.assert_not_called()  # type: ignore[attr-defined]
    mocked_encrypt_primitive.assert_not_called()
    mocked_struct_encode.assert_not_called()
    assert async_profile._key_cache.get(key_record.id) is None
    assert async_profile._key_alias_cache.get(KEY_ALIAS) is None


@mark_async_test
async def test_decrypt_non_existing_key(
    async_profile: AsyncTestingEnvelopePropertyEncryptionProfile,
    mocked_decrypt_primitive: ReturnTrackingMock,
    encrypted_struct: EncryptedStruct,
    mocked_load_metadata: ReturnTrackingMock,
) -> None:
    encap_service = async_profile._key_encapsulation_service
    key_repo = async_profile._key_repository
    key_id = "non-existing-key-id"
    mocked_load_metadata.return_value["key_id"] = key_id

    aad = t.cast(AadChoiceDecryption, object())
    with pytest.raises(KeyError, match=f"{re.escape(repr(key_id))}"):
        await decrypt(encrypted_struct, aad, async_profile)

    mocked_load_metadata.assert_called_once_with(encrypted_struct.metadata)
    key_repo.find_by_id.assert_awaited_once_with(key_id)  # type: ignore[attr-defined]
    key_repo.find_by_alias.assert_not_called()  # type: ignore[attr-defined]
    encap_service.decapsulate.assert_not_called()  # type: ignore[attr-defined]
    mocked_decrypt_primitive.assert_not_called()
    assert async_profile._key_cache.get(key_id) is None
