"""Domain tests use an authorized member. Auth tests use the real app factory."""
from backend.identity import require_member
from backend.main import create_app


def create_member_app(**kwargs):
    app = create_app(**kwargs)
    app.dependency_overrides[require_member] = lambda: "owner"
    return app
