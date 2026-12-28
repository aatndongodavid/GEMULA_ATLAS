"""Petits outils partagés par les routes."""
from __future__ import annotations

import csv
import io
import os
import tempfile
from typing import Annotated

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask


class Payload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False, extra="forbid")


Amount = Annotated[float, Field(ge=0, le=1e13)]
Quantity = Annotated[int, Field(ge=0, le=1_000_000_000)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Text = Annotated[str, Field(max_length=2000)]
IsoDate = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")]


def rows(result) -> list[dict]:
    return [dict(r) for r in result]


def found(row, label: str) -> dict:
    if row is None:
        raise HTTPException(404, f"{label} introuvable")
    return dict(row)


def csv_response(filename: str, header: list[str], lines) -> Response:
    """CSV lisible par Excel en français. Une cellule ne peut pas être prise pour une formule."""
    def safe(value):
        if isinstance(value, float):
            return f"{value:.2f}".replace(".", ",")
        if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + value
        return "" if value is None else value

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    writer.writerows([safe(v) for v in line] for line in lines)
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def temporary_file(suffix: str) -> str:
    handle, path = tempfile.mkstemp(suffix=suffix, prefix="atlas_")
    os.close(handle)
    return path


def send_and_delete(path: str, filename: str, media_type: str) -> FileResponse:
    return FileResponse(path, filename=filename, media_type=media_type, background=BackgroundTask(os.unlink, path))
