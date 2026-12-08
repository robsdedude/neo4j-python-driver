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

import dataclasses

from .... import _typing as t
from ...._property_encryption import profile_envelope_impl
from ...._property_encryption.impl import encode_encrypted_struct
from ...._property_encryption.logging import log
from ...._property_encryption.profile_envelope import (
    LoggedEncapsulatedKeyRecord,
)


if t.TYPE_CHECKING:
    from ...._codec.property_encryption.struct import EncryptedStruct
    from ...._property_encryption.api import (
        AadChoiceDecryption,
        AadChoiceEncryption,
        KeyChoice,
    )
    from ...._property_encryption.profile_envelope import EncapsulatedKeyRecord
    from ._profile import AsyncEnvelopePropertyEncryptionProfile


__all__ = [
    "decrypt",
    "encrypt",
]


async def encrypt(
    value: object,
    aad: AadChoiceEncryption,
    key_choice: KeyChoice,
    profile: AsyncEnvelopePropertyEncryptionProfile,
) -> bytes:
    key = await _get_key(profile, key_choice)
    struct = profile_envelope_impl.encrypt(
        value, aad, key.key, key.id, profile.name
    )
    log("encrypted: %r", struct)
    return encode_encrypted_struct(struct)


async def decrypt(
    struct: EncryptedStruct,
    aad: AadChoiceDecryption,
    profile: AsyncEnvelopePropertyEncryptionProfile,
) -> t.Any:
    metadata = profile_envelope_impl.load_metadata(struct.metadata)
    log("decryption metadata: %r", metadata)
    key = await _get_key_by_id(profile, metadata["key_id"])
    value = profile_envelope_impl.decrypt(
        struct, metadata, aad, profile.name, key.key
    )
    log("decrypted: %r", value)
    return value


@dataclasses.dataclass
class Key:
    id: str
    key: bytes


async def _get_key(
    profile: AsyncEnvelopePropertyEncryptionProfile, key_choice: KeyChoice
) -> Key:
    if key_choice._alias is not None:
        return await _get_key_by_alias(profile, key_choice._alias)
    assert key_choice._id is not None
    return await _get_key_by_id(profile, key_choice._id)


async def _get_key_by_id(
    profile: AsyncEnvelopePropertyEncryptionProfile, key_id: str
) -> Key:
    decap_key = profile._key_cache.get(key_id)
    if decap_key is not None:
        log("using cached key %r", key_id)
        return Key(key_id, decap_key)
    return await _load_key_by_id(profile, key_id)


async def _get_key_by_alias(
    profile: AsyncEnvelopePropertyEncryptionProfile, alias: str
) -> Key:
    key_id = profile._key_alias_cache.get(alias)
    if key_id is not None:
        log("using cached key alias %r -> %r", alias, key_id)
        return await _load_key_by_id(profile, key_id)
    else:
        return await _load_key_by_alias(profile, alias)


async def _load_key_by_id(
    profile: AsyncEnvelopePropertyEncryptionProfile, key_id: str
) -> Key:
    key_repository = profile._key_repository
    encap_key = await key_repository.find_by_id(key_id)
    if encap_key is None:
        log("key id %r not found in repository", key_id)
        profile._key_cache.forget(key_id)
        profile._key_alias_cache.forget_value(key_id)
        raise KeyError(f"Key not found by id {key_id!r}.")
    return await _decapsulate_key(profile, encap_key)


async def _load_key_by_alias(
    profile: AsyncEnvelopePropertyEncryptionProfile, alias: str
) -> Key:
    key_repository = profile._key_repository
    encap_key = await key_repository.find_by_alias(alias)
    if encap_key is None:
        log("key alias %r not found in repository", alias)
        profile._key_alias_cache.forget(alias)
        raise KeyError(f"Key not found by alias {alias!r}.")
    return await _decapsulate_key(profile, encap_key)


async def _decapsulate_key(
    profile: AsyncEnvelopePropertyEncryptionProfile, key: EncapsulatedKeyRecord
) -> Key:
    log("decapsulating fetched key %r", LoggedEncapsulatedKeyRecord(key))
    if key.alias is not None:
        profile._key_alias_cache.set(key.alias, key.id)
    service = profile._key_encapsulation_service
    decap_key = await service.decapsulate(key.encapsulation, key.metadata)
    profile._key_cache.set(key.id, decap_key)
    return Key(key.id, decap_key)
