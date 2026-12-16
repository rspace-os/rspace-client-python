import unittest
from unittest import mock

from rspace_client.inv.inv import DeletedItemFilter, ResultType, SearchFilter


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

    def test_an_empty_owner_is_the_same_as_no_owner(self):
        self.assertEqual(SearchFilter(), SearchFilter(owned_by=""))

    def test_other_types_get_to_compare(self):
        # Returning NotImplemented, not False, lets the other operand decide.
        self.assertTrue(SearchFilter() == mock.ANY)
        self.assertFalse(SearchFilter() == {"deletedItems": "EXCLUDE"})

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

    def test_repr_shows_hand_edited_data_rather_than_a_wrong_constructor_call(self):
        f = SearchFilter(owned_by="user1a")
        f.data["extra"] = 1
        self.assertEqual(
            "<SearchFilter data={'deletedItems': 'EXCLUDE', 'ownedBy': 'user1a', 'extra': 1}>",
            repr(f),
        )
        g = SearchFilter()
        g.data["deletedItems"] = "SOMETIMES"
        self.assertEqual("<SearchFilter data={'deletedItems': 'SOMETIMES'}>", repr(g))

    def test_repr_shows_data_the_constructor_cannot_rebuild(self):
        for key, value in [
            ("ownedBy", ""),
            ("ownedBy", None),
            ("ownedBy", 5),
            ("deletedItems", None),
            ("deletedItems", []),
        ]:
            with self.subTest(key=key, value=value):
                f = SearchFilter(owned_by="user1a")
                f.data[key] = value
                self.assertEqual(f"<SearchFilter data={f.data!r}>", repr(f))

    def test_repr_does_not_raise_when_checking_the_owner_does(self):
        class OddOwner(str):
            def __len__(self):
                raise ValueError("no length")

        f = SearchFilter()
        f.data["ownedBy"] = OddOwner("user1a")
        self.assertEqual(f"<SearchFilter data={f.data!r}>", repr(f))

    def test_repr_shows_data_for_a_filter_that_is_not_a_deleted_item_filter(self):
        self.assertEqual(
            "<SearchFilter data={'deletedItems': 'SAMPLE'}>",
            repr(SearchFilter(ResultType.SAMPLE)),
        )

    def test_is_not_hashable(self):
        with self.assertRaises(TypeError):
            hash(SearchFilter())

    def test_repr_round_trips(self):
        for f in [
            SearchFilter(),
            SearchFilter(owned_by="user1a"),
            SearchFilter(deleted_item_filter=None, owned_by="o'brien"),
        ]:
            self.assertEqual(f, eval(repr(f)))
