import unittest

from rspace_client.inv.inv import Sample


def subsample_in(*containers_innermost_first):
    return {"parentContainers": [{"name": n} for n in containers_innermost_first]}


class SampleWherepTest(unittest.TestCase):
    def test_wherep_returns_one_breadcrumb_per_distinct_location(self):
        sample = Sample(
            {
                "subSamples": [
                    subsample_in("box 1", "fridge"),
                    subsample_in("box 1", "fridge"),
                    subsample_in("shelf 2", "freezer"),
                ]
            }
        )

        locations = sample.wherep()

        self.assertIsInstance(locations, list)
        self.assertCountEqual(["fridge -> box 1", "freezer -> shelf 2"], locations)

    def test_wherep_with_no_subsamples_is_empty_list(self):
        self.assertEqual([], Sample({"subSamples": []}).wherep())
