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

import logging


__all__ = [
    "log",
    "logger",
]

logger = logging.getLogger("neo4j.property_encryption")

DEFAULT_LOG_LEVEL = 5
MSG_TEMPLATE = "[     ]  _: <PROP ENCRYPT> {}"


def log(
    message: str,
    /,
    *args: object,
    level: int = DEFAULT_LOG_LEVEL,
) -> None:
    if logger.isEnabledFor(level):
        logger.log(level, MSG_TEMPLATE.format(message), *args)
