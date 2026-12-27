"""Shared Pydantic schemas for REST responses and requests."""

from app.schemas.auth import (
    EvalTokenRequest,
    EvalTokenResponse,
    FirebaseExchangeRequest,
    McpTokenResponse,
)
from app.schemas.cart import CartAddRequest, CartLineOut, CartOut
from app.schemas.common import ErrorDetail, ErrorEnvelope, paise_to_rupees, rupees_to_paise
from app.schemas.menu import MenuOut
from app.schemas.order import (
    CancelOrderOut,
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderRequest,
)
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.schemas.restaurant import (
    DishOut,
    RestaurantSearchResponse,
    RestaurantSearchResult,
    RestaurantSummary,
)

__all__ = [
    "CancelOrderOut",
    "CartAddRequest",
    "CartLineOut",
    "CartOut",
    "DishOut",
    "ErrorDetail",
    "ErrorEnvelope",
    "EvalTokenRequest",
    "EvalTokenResponse",
    "FirebaseExchangeRequest",
    "McpTokenResponse",
    "MenuOut",
    "OrderEventOut",
    "OrderItemOut",
    "OrderOut",
    "OrderPreviewOut",
    "PlaceOrderRequest",
    "ProfileOut",
    "ProfileUpdate",
    "RestaurantSearchResponse",
    "RestaurantSearchResult",
    "RestaurantSummary",
    "paise_to_rupees",
    "rupees_to_paise",
]
