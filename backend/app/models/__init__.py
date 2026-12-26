"""Import every model so Alembic sees them through Base.metadata."""
from app.models.address import UserAddress
from app.models.base import (
    ORDER_FLOW,
    Base,
    CartStatus,
    Diet,
    DietClass,
    GroupOrderStatus,
    OrderStatus,
)
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.chat import AgentFeedback, ChatSession, ChatTurnRequest
from app.models.confirmation import OrderConfirmation
from app.models.group_order import GroupOrder, GroupOrderItem, GroupOrderMember
from app.models.order import Order, OrderEvent, OrderFeedback, OrderItem
from app.models.user import User

__all__ = [
    "ORDER_FLOW", "Base", "CartStatus", "Diet", "DietClass", "GroupOrderStatus", "OrderStatus",
    "Cart", "CartItem", "Dish", "Restaurant", "AgentFeedback", "ChatSession", "ChatTurnRequest",
    "OrderConfirmation", "GroupOrder", "GroupOrderItem", "GroupOrderMember",
    "Order", "OrderEvent", "OrderFeedback", "OrderItem",
    "User", "UserAddress",
]