"""FastAPI authentication routes: registration, login, logout, and current user inspection."""

from fastapi import APIRouter, Depends, Response, status

from schemas import UserLoginRequest, UserRegisterRequest
from services import auth_service
from utils.config import get_settings

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _set_auth_cookie(response: Response, token: str) -> None:
    is_prod = get_settings().environment.lower() == "production"
    response.set_cookie(
        key=auth_service.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="none" if is_prod else "lax",
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new SmartShelf AI user account",
)
def register(payload: UserRegisterRequest, response: Response):
    result = auth_service.register_user(
        name=payload.name,
        email=payload.email,
        password=payload.password,
        role=payload.role,
    )
    _set_auth_cookie(response, result["access_token"])
    return result


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Sign in with email & password to receive signed session token",
)
def login(payload: UserLoginRequest, response: Response):
    result = auth_service.authenticate_user(
        email=payload.email,
        password=payload.password,
    )
    _set_auth_cookie(response, result["access_token"])
    return result


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Clear authentication session cookie",
)
def logout(response: Response):
    is_prod = get_settings().environment.lower() == "production"
    response.delete_cookie(
        key=auth_service.SESSION_COOKIE_NAME,
        httponly=True,
        secure=is_prod,
        samesite="none" if is_prod else "lax",
    )
    return {"message": "Logged out successfully."}


@router.get(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="Return currently authenticated user profile (401 when unauthorized)",
)
def current_user(user: dict = Depends(auth_service.require_authenticated_user)):
    return {"user": user}
