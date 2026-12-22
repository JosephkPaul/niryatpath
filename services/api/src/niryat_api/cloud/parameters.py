"""Settings from the AWS Systems Manager Parameter Store.

The function gets only the *name* of a folder, for example ``/niryat/prod``. Secrets therefore never appear in the
configuration of the function, in the state of OpenTofu or in a log.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

FOLDER = "NIRYAT_PARAMETERS"


def read_folder(folder: str) -> dict[str, str]:
    import boto3

    pages = (
        boto3.client("ssm").get_paginator("get_parameters_by_path").paginate(Path=folder, WithDecryption=True)
    )
    return {item["Name"].rsplit("/", 1)[-1]: item["Value"] for page in pages for item in page["Parameters"]}


class ParameterStore(PydanticBaseSettingsSource):
    """``/niryat/prod/database_url`` becomes the setting ``database_url``. Environment variables win over it."""

    def __init__(
        self, settings: type[BaseSettings], read: Callable[[str], dict[str, str]] = read_folder
    ) -> None:
        super().__init__(settings)
        self._read = read

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False  # not used: __call__ reads the whole folder at once

    def __call__(self) -> dict[str, Any]:
        folder = os.environ.get(FOLDER)
        if not folder:
            return {}
        return {
            name: value
            for name, value in self._read(folder).items()
            if name in self.settings_cls.model_fields
        }
