from typing import Annotated,Literal

from pydantic import BaseModel,Field,StringConstraints

Code=Annotated[str,StringConstraints(pattern=r"^[A-Z0-9-]{3,22}$")]
Value=Annotated[float,Field(ge=0,le=100,allow_inf_nan=False)]
Response=Annotated[list[Value],Field(min_length=6,max_length=6)]


class AcousticSample(BaseModel):
    response:Response


class CubbySelection(BaseModel):
    cubby_code:Code


class DensitySlip(BaseModel):
    proof:Code
    second_response:Response
    authorized_density:Literal["airy","mixed","dense"]
