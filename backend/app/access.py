"""Shared actor checks. Administrator remains a teacher row with is_admin."""


def is_admin(actor):
    return bool(actor and actor.get("is_admin"))


def sees_others(actor, filters):
    """Administrators read every owner unless they ask for their own rows."""
    return is_admin(actor) and getattr(filters, "owner", "all") != "mine"
