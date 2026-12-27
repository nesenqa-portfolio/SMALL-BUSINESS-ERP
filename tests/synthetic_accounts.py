"""Disposable generated credentials used only by isolated test databases."""
import secrets
ADMIN_PASSWORD = secrets.token_urlsafe(18)
SELLER_PASSWORD = secrets.token_urlsafe(18)
ROTATED_PASSWORD = secrets.token_urlsafe(18)
