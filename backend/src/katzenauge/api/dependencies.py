from typing import Annotated, cast

from fastapi import Depends, Request

from ..services import Services


def services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


Svc = Annotated[Services, Depends(services)]
