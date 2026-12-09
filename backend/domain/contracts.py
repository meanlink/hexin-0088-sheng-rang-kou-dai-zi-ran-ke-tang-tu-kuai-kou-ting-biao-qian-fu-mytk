from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{3,22}$")]
BatchKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")]
ReadingKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
Value = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Response = Annotated[list[Value], Field(min_length=6, max_length=6)]


class AcousticSample(BaseModel):
    response: Response
    # 缺省视为基准刻度，兼容旧入口；早期无单位记录由数据迁移按旧刻度补口径。
    scale_code: Code | None = None


class BatchReading(BaseModel):
    reading_key: ReadingKey
    specimen_code: Code
    response: Response


# 一个早读批次最多承载全班读数，留有余量；nginx 2MB 限制下仍可容纳。
class SoundBatch(BaseModel):
    batch_key: BatchKey
    scale_code: Code
    readings: Annotated[list[BatchReading], Field(min_length=1, max_length=600)]
    note: str | None = Field(default=None, max_length=200)


class CubbySelection(BaseModel):
    cubby_code: Code


class DensitySlip(BaseModel):
    proof: Code
    second_response: Response
    # 复核测量所用刻度，默认基准刻度。
    scale_code: Code | None = None
    authorized_density: Literal["airy", "mixed", "dense"]
