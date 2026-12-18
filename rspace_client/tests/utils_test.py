import os
import sys
import unittest
from unittest import mock

import rspace_client
from rspace_client import utils
from rspace_client.eln.eln import ELNClient
from rspace_client.inv.inv import InventoryClient

URL = "https://rspace.example.com"
KEY = "abc123"


class CreateClientTest(unittest.TestCase):
    def test_explicit_arguments(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            client = utils.create_eln_client(URL, KEY)
        self.assertIsInstance(client, ELNClient)
        self.assertEqual(URL, client.rspace_url)
        self.assertEqual(KEY, client.api_key)

    def test_reads_environment(self):
        env = {"RSPACE_URL": URL, "RSPACE_API_KEY": KEY}
        with mock.patch.dict(os.environ, env, clear=True):
            client = utils.create_inventory_client()
        self.assertIsInstance(client, InventoryClient)
        self.assertEqual(URL, client.rspace_url)
        self.assertEqual(KEY, client.api_key)

    def test_arguments_win_over_environment(self):
        env = {"RSPACE_URL": "https://other.example.com", "RSPACE_API_KEY": "other"}
        with mock.patch.dict(os.environ, env, clear=True):
            client = utils.create_eln_client(URL, KEY)
        self.assertEqual(URL, client.rspace_url)
        self.assertEqual(KEY, client.api_key)

    def test_ignores_sys_argv(self):
        env = {"RSPACE_URL": URL, "RSPACE_API_KEY": KEY}
        argv = ["script.py", "--unrelated-flag"]
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(sys, "argv", argv),
        ):
            client = utils.create_eln_client()
        self.assertEqual(URL, client.rspace_url)

    def test_passes_keyword_arguments_to_client(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            client = utils.create_eln_client(URL, KEY, timeout=5)
        self.assertEqual(5, client.timeout)

    def test_missing_details_name_what_to_set(self):
        with (
            mock.patch.dict(os.environ, {"RSPACE_URL": URL}, clear=True),
            self.assertRaises(ValueError) as ctx,
        ):
            utils.create_eln_client()
        message = str(ctx.exception)
        self.assertIn("RSPACE_API_KEY", message)
        self.assertNotIn("RSPACE_URL", message)

        with (
            mock.patch.dict(os.environ, {}, clear=True),
            self.assertRaises(ValueError) as ctx,
        ):
            utils.create_inventory_client()
        self.assertIn("RSPACE_URL", str(ctx.exception))
        self.assertIn("RSPACE_API_KEY", str(ctx.exception))

    def test_exported_from_package(self):
        self.assertIs(utils.create_eln_client, rspace_client.create_eln_client)
        self.assertIs(
            utils.create_inventory_client, rspace_client.create_inventory_client
        )


class DeprecatedCreateClientTest(unittest.TestCase):
    def test_create_eln_client_from_argv_warns(self):
        with (
            mock.patch.object(sys, "argv", ["script.py", URL, KEY]),
            self.assertWarns(DeprecationWarning),
        ):
            client = utils.createELNClient()
        self.assertIsInstance(client, ELNClient)
        self.assertEqual(URL, client.rspace_url)

    def test_create_inventory_client_from_argv_warns(self):
        with (
            mock.patch.object(sys, "argv", ["script.py", URL, KEY]),
            self.assertWarns(DeprecationWarning),
        ):
            client = utils.createInventoryClient()
        self.assertIsInstance(client, InventoryClient)


if __name__ == "__main__":
    unittest.main()
