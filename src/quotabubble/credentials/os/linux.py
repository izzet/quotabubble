from __future__ import annotations

from contextlib import closing

import keyring
import secretstorage
from keyring.backends.SecretService import Keyring as SecretServiceKeyring


def _uses_default_collection() -> bool:
    backend = keyring.get_keyring()
    return isinstance(backend, SecretServiceKeyring) and not hasattr(
        backend, "preferred_collection"
    )


def secret_service_needs_setup() -> bool:
    """Check for a missing default collection without creating one."""
    try:
        if not _uses_default_collection():
            return False
        with closing(secretstorage.dbus_init()) as connection:
            secretstorage.get_collection_by_alias(connection, "default")
    except secretstorage.exceptions.ItemNotFoundException:
        return True
    except Exception:
        # Let the ordinary keyring operation report an unavailable backend.
        return False
    return False


def secret_may_exist(service: str, username: str) -> bool:
    """Look for an entry without unlocking the collection.

    keyring unlocks a locked collection before it searches, so every lookup asks the user
    for a password even when there is nothing to find. Searching needs no unlocking.
    """
    try:
        if not _uses_default_collection():
            return True
        with closing(secretstorage.dbus_init()) as connection:
            collection = secretstorage.get_collection_by_alias(connection, "default")
            attributes = {"service": service, "username": username}
            return next(iter(collection.search_items(attributes)), None) is not None
    except secretstorage.exceptions.ItemNotFoundException:
        return False
    except Exception:
        # Let the ordinary keyring operation report an unavailable backend.
        return True


def read_generic_credential(target: str) -> bytes | None:
    """Read a service/account pair from the desktop Secret Service."""
    service, separator, account = target.partition(":")
    if not separator or not service or not account:
        return None
    try:
        if not secret_may_exist(service, account):
            return None
        value = keyring.get_password(service, account)
    except Exception:
        return None
    return value.encode("utf-8") if value is not None else None


def enumerate_generic_credentials(name_contains: str) -> list[tuple[str, bytes]]:
    """Secret Service does not offer safe portable enumeration through keyring."""
    return []
