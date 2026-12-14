import argparse
import os
import warnings
from typing import Any

import rspace_client.eln.eln as eln
import rspace_client.inv.inv as inv

URL_ENV = "RSPACE_URL"
API_KEY_ENV = "RSPACE_API_KEY"


def _server_and_key(server: str | None, api_key: str | None) -> tuple[str, str]:
    server = server or os.environ.get(URL_ENV)
    api_key = api_key or os.environ.get(API_KEY_ENV)
    if not server or not api_key:
        missing = [
            f"pass {arg}= or set {env}"
            for arg, env, value in (
                ("server", URL_ENV, server),
                ("api_key", API_KEY_ENV, api_key),
            )
            if not value
        ]
        raise ValueError("missing RSpace connection details: " + "; ".join(missing))
    return server, api_key


def create_eln_client(
    server: str | None = None, api_key: str | None = None, **kwargs: Any
) -> eln.ELNClient:
    """
    Returns an ELNClient for ``server`` and ``api_key``. Either one, if not
    given, is read from the RSPACE_URL or RSPACE_API_KEY environment variable.
    Other keyword arguments, such as ``timeout``, go to ELNClient.

    :raises ValueError: if the server URL or API key is neither passed nor set
        in the environment
    """
    return eln.ELNClient(*_server_and_key(server, api_key), **kwargs)


def create_inventory_client(
    server: str | None = None, api_key: str | None = None, **kwargs: Any
) -> inv.InventoryClient:
    """
    Returns an InventoryClient for ``server`` and ``api_key``. Either one, if
    not given, is read from the RSPACE_URL or RSPACE_API_KEY environment
    variable. Other keyword arguments, such as ``timeout``, go to
    InventoryClient.

    :raises ValueError: if the server URL or API key is neither passed nor set
        in the environment
    """
    return inv.InventoryClient(*_server_and_key(server, api_key), **kwargs)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "server",
        help="RSpace server URL (for example, https://community.researchspace.com)",
        type=str,
    )
    parser.add_argument(
        "apiKey", help="RSpace API key can be found on 'My Profile'", type=str
    )
    args = parser.parse_args()
    return args


def createELNClient() -> eln.ELNClient:
    """
    Deprecated: use create_eln_client(), which takes the server and API key as
    arguments or from the environment instead of parsing sys.argv. Will be
    removed in 3.0.

    Parses command line arguments: server, apiKey
    """
    warnings.warn(
        "createELNClient() parses sys.argv and is deprecated; use "
        "create_eln_client(server, api_key) or set RSPACE_URL and RSPACE_API_KEY. "
        "It will be removed in rspace-client 3.0",
        DeprecationWarning,
        stacklevel=2,
    )
    args = _parse_args()
    client = eln.ELNClient(args.server, args.apiKey)
    return client


def createInventoryClient() -> inv.InventoryClient:
    """
    Deprecated: use create_inventory_client(), which takes the server and API
    key as arguments or from the environment instead of parsing sys.argv. Will
    be removed in 3.0.

    Parses command line arguments: server, apiKey
    """
    warnings.warn(
        "createInventoryClient() parses sys.argv and is deprecated; use "
        "create_inventory_client(server, api_key) or set RSPACE_URL and "
        "RSPACE_API_KEY. It will be removed in rspace-client 3.0",
        DeprecationWarning,
        stacklevel=2,
    )
    args = _parse_args()
    client = inv.InventoryClient(args.server, args.apiKey)
    return client
