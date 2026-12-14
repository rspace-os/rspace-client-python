import unittest

from rspace_client.inv.inv import DeletedItemFilter, SearchFilter


class SearchFilterTest(unittest.TestCase):
    def test_equal_filters_are_equal(self):
        self.assertEqual(SearchFilter(), SearchFilter())
        self.assertEqual(
            SearchFilter(owned_by="user1a"), SearchFilter(owned_by="user1a")
        )
        self.assertEqual(
            SearchFilter(deleted_item_filter=None),
            SearchFilter(deleted_item_filter=None),
        )

    def test_different_filters_are_not_equal(self):
        self.assertNotEqual(
            SearchFilter(), SearchFilter(deleted_item_filter=DeletedItemFilter.INCLUDE)
        )
        self.assertNotEqual(SearchFilter(), SearchFilter(owned_by="user1a"))
        self.assertNotEqual(
            SearchFilter(owned_by="user1a"), SearchFilter(owned_by="user2b")
        )
        self.assertNotEqual(SearchFilter(), {"deletedItems": "EXCLUDE"})

    def test_repr_shows_the_constructor_arguments(self):
        self.assertEqual(
            "SearchFilter(deleted_item_filter=DeletedItemFilter.EXCLUDE)",
            repr(SearchFilter()),
        )
        self.assertEqual(
            "SearchFilter(deleted_item_filter=DeletedItemFilter.DELETED_ONLY, owned_by='user1a')",
            repr(
                SearchFilter(
                    deleted_item_filter=DeletedItemFilter.DELETED_ONLY,
                    owned_by="user1a",
                )
            ),
        )
        self.assertEqual(
            "SearchFilter(deleted_item_filter=None)",
            repr(SearchFilter(deleted_item_filter=None)),
        )

    def test_repr_round_trips(self):
        for f in [
            SearchFilter(),
            SearchFilter(owned_by="user1a"),
            SearchFilter(deleted_item_filter=None, owned_by="o'brien"),
        ]:
            self.assertEqual(f, eval(repr(f)))
