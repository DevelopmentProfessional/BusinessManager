"""Pure stock deduction rules for client orders."""


def quantity_after_order_deduction(current_quantity: object, order_quantity: object) -> int:
    """Deduct an order quantity without allowing negative stock."""
    return max(0, int(current_quantity or 0) - int(order_quantity or 0))
