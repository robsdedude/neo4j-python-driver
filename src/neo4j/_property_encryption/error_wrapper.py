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

import inspect
import traceback
from contextlib import contextmanager
from functools import wraps

from .. import _typing as t
from .._property_encryption.logging import (
    DEFAULT_LOG_LEVEL,
    log,
    logger,
)
from ..exceptions import (
    DriverError,
    Neo4jError,
    PropertyEncryptionError,
)


if t.TYPE_CHECKING:
    TFunc = t.TypeVar("TFunc", bound=t.Callable[..., t.Any])


__all__ = [
    "property_encryption_error_wrapper",
]


@contextmanager
def error_logger(message: str) -> t.Generator[None]:
    try:
        yield
    except Exception as e:
        if not logger.isEnabledFor(DEFAULT_LOG_LEVEL):
            raise
        stacktrace = "".join(traceback.format_exception(e))
        log(f"{message}: {e}\n{stacktrace}")
        raise


def property_encryption_error_wrapper(
    message: str,
) -> t.Callable[[TFunc], TFunc]:
    def log_error(e: Exception):
        if not logger.isEnabledFor(DEFAULT_LOG_LEVEL):
            return
        stacktrace = "".join(traceback.format_exception(e))
        log(f"{message}: {e}\n{stacktrace}")

    def decorator(func):
        if inspect.iscoroutinefunction(func):

            @wraps(func)
            async def inner(*args, **kwargs):
                with error_logger(message):
                    try:
                        return await func(*args, **kwargs)
                    except (DriverError, Neo4jError):
                        raise
                    except Exception as e:
                        raise PropertyEncryptionError(message) from e

            return inner

        @wraps(func)
        def inner(*args, **kwargs):
            with error_logger(message):
                try:
                    return func(*args, **kwargs)
                except (DriverError, Neo4jError):
                    raise
                except Exception as e:
                    raise PropertyEncryptionError(message) from e

        return inner

    return decorator
