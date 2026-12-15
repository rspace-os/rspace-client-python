#!/usr/bin/env python3
"""
Created on Sat Oct  2 22:09:40 2021

@author: richard
"""

import datetime as dt
import io
import os
import unittest

import pytest

import rspace_client.tests.base_test as base
from rspace_client.inv import inv, sample_builder2, template_builder
from rspace_client.inv import quantity_unit as qu

# The settings the DataCite integration tests write to a server, as
# (username, server URL, repository prefix). Settings matching one of these
# exactly were left by an earlier run, perhaps one interrupted before it could
# disable DataCite again, so they are ours to reuse.
_DATACITE_TEST_SETTINGS = (
    ("test_user", "https://api.test.datacite.org", "10.12345"),
    (
        "definitely_invalid_user",
        "https://invalid-nonexistent-datacite-server-12345.com",
        "99.99999",
    ),
)


def datacite_settings_conflict(settings: dict) -> str | None:
    """
    Returns why the DataCite integration tests must not run against a server
    holding these IGSN_DATACITE settings, or None if they are safe to run.

    The server never returns a stored password: ``password`` is None when a
    secret is stored and "" when there is none. Anything that is not blank and
    does not exactly match what the tests write is treated as real.
    """
    ours = (
        settings.get("username"),
        settings.get("serverUrl"),
        settings.get("repositoryPrefix"),
    ) in _DATACITE_TEST_SETTINGS
    if ours:
        return None
    blank = (
        settings.get("enabled") != "true"
        and not settings.get("username")
        and not settings.get("repositoryPrefix")
        and settings.get("password") == ""
    )
    if blank:
        return None
    return (
        "DataCite is configured on this server; these tests would "
        "overwrite its settings and cannot restore the password"
    )


@pytest.mark.integration
class InventoryApiTest(base.BaseApiTest):
    def setUp(self):
        """
        Skips tests if aPI client credentials are missing
        """
        self.assertClientCredentials()
        self.invapi = inv.InventoryClient(self.rspace_url, self.rspace_apikey)

    def test_create_sample(self):
        sample_name = base.random_string(5)
        sample_tags = inv.gen_tags([base.random_string(4)])
        ef1 = inv.ExtraField("f1", inv.ExtraFieldType.TEXT, "hello")
        ef2 = inv.ExtraField("f2", inv.ExtraFieldType.NUMBER, 123)

        minTemp = inv.StorageTemperature(1, inv.TemperatureUnit.KELVIN)
        maxTemp = inv.StorageTemperature(4, inv.TemperatureUnit.KELVIN)
        expiry_date = dt.date(2024, 12, 25)
        amount = inv.Quantity(5, qu.QuantityUnit.of("ml"))
        sample = self.invapi.create_sample(
            name=sample_name,
            tags=sample_tags,
            extra_fields=[ef1, ef2],
            storage_temperature_min=minTemp,
            storage_temperature_max=maxTemp,
            expiry_date=expiry_date,
            total_quantity=amount,
            subsample_count=12,
            attachments=[open(base.get_any_datafile(), "rb")],  # noqa: SIM115
        )
        self.assertEqual(sample_name, sample["name"])
        self.assertEqual(2, len(sample["extraFields"]))
        self.assertEqual(4, sample["storageTempMax"]["numericValue"])
        self.assertEqual(1, sample["storageTempMin"]["numericValue"])
        self.assertEqual(12, sample["subSamplesCount"])
        self.assertEqual(expiry_date.isoformat(), sample["expiryDate"])
        self.assertEqual(1, len(sample["attachments"]))
        inv.Sample(sample)

    def test_set_image_sample(self):
        sample = self.invapi.create_sample(base.random_string(5))
        file = base.get_datafile("antibodySample150.png")
        with open(file, "rb") as f:
            updated_sample = self.invapi.set_image(sample, f)

        links = updated_sample["_links"]
        for link in links:
            if link["rel"] == "image":
                self.assertFalse(link["link"].endswith("-1"))

    def test_set_image_container(self):
        sample = self.invapi.create_list_container(base.random_string(5))
        file = base.get_datafile("freezer.jpg")
        with open(file, "rb") as f:
            updated_c = self.invapi.set_image(sample, f)

        links = updated_c["_links"]
        for link in links:
            if link["rel"] == "image":
                self.assertFalse(link["link"].endswith("-1"))

    def test_create_sample_name_only(self):
        sample = self.invapi.create_sample(base.random_string(5))
        self.assertIsNotNone(sample)

    def test_create_bulk_sample(self):
        s1 = inv.SamplePost("a")
        s2 = inv.SamplePost("b")
        result = self.invapi.bulk_create_sample(s1, s2)
        self.assertTrue(result.is_ok())
        self.assertEqual(2, len(result.data["results"]))

    def test_get_single_sample(self):
        sample = self.invapi.create_sample(base.random_string(5))
        sample2 = self.invapi.get_sample_by_id(sample["id"])
        sample3 = self.invapi.get_sample_by_id(sample["globalId"])
        self.assertEqual(sample["name"], sample2["name"])
        self.assertEqual(sample["name"], sample3["name"])

    def test_upload_file(self):
        sample = self.invapi.create_sample(base.random_string())
        data_file = base.get_any_datafile()
        with open(data_file, "rb") as f:
            resp = self.invapi.upload_attachment(sample["globalId"], f)
            self.assertIsNotNone(resp["id"])
            self.assertTrue(resp["globalId"][0:2] == "IF")

    def test_rename_item(self):
        sample = self.invapi.create_sample(base.random_string(5))
        new_name = base.random_string()
        updated = self.invapi.rename(sample["globalId"], new_name)
        self.assertEqual(new_name, updated["name"])

    def test_list_samples(self):
        self.invapi.create_sample(base.random_string(5))
        samples = self.invapi.list_samples(inv.Pagination(sort_order="desc"))

        self.assertEqual(0, samples["pageNumber"])
        self.assertGreaterEqual(len(samples["samples"]), 1)

    def test_add_note_to_subsample(self):
        note = " a note about a subsample " + base.random_string()
        sample = self.invapi.create_sample("with_note", subsample_count=1)
        ss = sample["subSamples"][0]
        updated = self.invapi.add_note_to_subsample(ss, note)
        self.assertEqual(1, len(updated["notes"]))
        self.assertEqual(note, updated["notes"][0]["content"])

    def test_paginated_samples(self):
        # Create 2 samples so page 1 (0-indexed) has results
        self.invapi.create_sample(base.random_string(5))
        self.invapi.create_sample(base.random_string(5))
        pag = inv.Pagination(page_number=1, page_size=1, sort_order="desc")
        samples = self.invapi.list_samples(pag)
        self.assertEqual(1, samples["pageNumber"])
        self.assertEqual(1, len(samples["samples"]))

    def test_paginated_containers(self):
        pag = inv.Pagination(page_number=0, page_size=1)
        name = base.random_string()
        c = self.invapi.create_list_container(name)
        c = self.invapi.set_as_top_level_container(c)
        containers = self.invapi.list_top_level_containers(pag)
        self.assertEqual(0, containers["pageNumber"])
        self.assertGreaterEqual(len(containers["containers"]), 1)

    def test_paginated_subsamples(self):
        self.invapi.create_sample(base.random_string(5), subsample_count=1)
        pag = inv.Pagination(page_number=0, page_size=1)
        ss = self.invapi.list_subsamples(pag)
        self.assertEqual(0, ss["pageNumber"])
        self.assertEqual(1, len(ss["subSamples"]))

    def test_stream_containers(self):
        pag = inv.Pagination(
            page_number=0, page_size=1, order_by="creationDate", sort_order="desc"
        )
        name_gen = base.random_string_gen()
        c1 = self.invapi.create_list_container(next(name_gen))
        c2 = self.invapi.create_list_container(next(name_gen))
        self.invapi.set_as_top_level_container(c1)
        self.invapi.set_as_top_level_container(c2)

        gen = self.invapi.stream_top_level_containers(pag)
        # get 2 items
        c2_l = next(gen)
        c1_l = next(gen)
        self.assertEqual(c1["id"], c1_l["id"])
        self.assertEqual(c2["id"], c2_l["id"])

    def test_stream_samples(self):
        # Ensure at least 2 samples exist
        self.invapi.create_sample(base.random_string(5))
        self.invapi.create_sample(base.random_string(5))
        onePerPage = inv.Pagination(page_size=1)
        gen = self.invapi.stream_samples(onePerPage)
        # get 2 items
        s1 = next(gen)
        s2 = next(gen)
        self.assertNotEqual(s1["id"], s2["id"])

        unknown_user = base.random_string(15)
        sample_filter = inv.SearchFilter(owned_by=unknown_user)
        gen = self.invapi.stream_samples(onePerPage, sample_filter)
        result_count = 0
        for _sample in gen:
            result_count += 1
        self.assertEqual(0, result_count)

    def test_create_sample_withextra_fields(self):
        ef1 = inv.ExtraField(name="ef1", content="createdf1 content")
        sample = self.invapi.create_sample(base.random_string(), extra_fields=[ef1])
        updatedS = self.invapi.get_sample_by_id(sample["globalId"])
        self.assertEqual(1, len(updatedS["extraFields"]))

    def test_bulkcreate_sample_withextra_fields(self):
        ## TODO Fix
        ef1 = inv.ExtraField(
            name="ef1", fieldType=inv.ExtraFieldType.TEXT, content="createdf1 content"
        )
        sample_post = inv.SamplePost(base.random_string(), extra_fields=[ef1])
        sample = self.invapi.bulk_create_sample(sample_post).success_results()[0][
            "record"
        ]
        self.assertEqual(1, len(sample["extraFields"]))
        ## this works: {

    def test_add_extra_fields(self):
        sample = self.invapi.create_sample(base.random_string())
        ef1 = inv.ExtraField(name="ef1", content="ef1 content")
        ef2 = inv.ExtraField(name="ef2", content="ef2 content")
        self.assertEqual("ExtraField ('ef2', 'text','ef2 content')", repr(ef2))
        updatedS = self.invapi.add_extra_fields(sample["globalId"], ef1, ef2)
        self.assertEqual(2, len(updatedS["extraFields"]))

        container = self.invapi.create_list_container("any list container")
        updatedC = self.invapi.add_extra_fields(container, ef2)
        self.assertEqual(1, len(updatedC["extraFields"]))

    def test_search_sample(self):
        name = base.random_string()
        tag = base.random_string()
        self.invapi.create_sample(name, tags=inv.gen_tags([tag]))
        results = self.invapi.search(query=name)
        ## sample and its subsample
        self.assertEqual(2, results["totalHits"])
        results_from_tag = self.invapi.search(query=tag)
        self.assertEqual(1, results_from_tag["totalHits"])

        results2 = self.invapi.search(query=name, result_type=inv.ResultType.SAMPLE)
        self.assertEqual(1, results2["totalHits"])
        results3 = self.invapi.search(query=name, result_type=inv.ResultType.SUBSAMPLE)
        self.assertEqual(1, results3["totalHits"])
        results4 = self.invapi.search(query=name, result_type=inv.ResultType.CONTAINER)
        self.assertEqual(0, results4["totalHits"])

    def test_equal_split(self):
        name = base.random_string()
        sample = self.invapi.create_sample(name)
        ss = sample["subSamples"][0]
        splits = self.invapi.split_subsample(ss, num_new_subsamples=3)
        self.assertEqual(3, len(splits))
        self.assertAlmostEqual(
            750, sum([x["quantity"]["numericValue"] for x in splits])
        )

    def test_partial_split(self):
        name = base.random_string()
        sample_total = inv.Quantity(5, qu.QuantityUnit.of("ml"))
        ## create 1 sample with 1 ss of 5ml
        sample = self.invapi.create_sample(name, total_quantity=sample_total)
        ss = sample["subSamples"][0]
        bulk_result = self.invapi.split_subsample(
            ss, num_new_subsamples=3, quantity_per_subsample=1.2
        )

        self.assertTrue(bulk_result.is_ok())
        results = bulk_result.data["results"]

        ## should result in original with (5 - (3 *1.2) = 1.4, new ones with 1.2
        ss_to_amount = {}
        for updated_ss in results:
            ss_to_amount[updated_ss["record"]["id"]] = updated_ss["record"]["quantity"][
                "numericValue"
            ]

        self.assertAlmostEqual(1.4, ss_to_amount[ss["id"]])
        ss_to_amount.pop(ss["id"])
        for v in ss_to_amount.values():
            self.assertAlmostEqual(1.2, v)

    def test_partial_split_rejects_impossible_quantity(self):
        ## create 1 sample with 1 ss of 5ml
        ss = {
            "id": 1234,
            "globalId": "SS1234",
            "quantity": {"unitId": 3, "numericValue": 5.0},
        }
        self.assertRaises(ValueError, self.invapi.split_subsample, ss, 10, 0.51)

    def test_duplicate(self):
        name = base.random_string()

        container = self.invapi.create_list_container("c_to_dup")
        container_dup = self.invapi.duplicate(container, f"{name}-newfromtest")
        self.assertNotEqual(container["id"], container_dup["id"])
        self.assertEqual(f"{name}-newfromtest", container_dup["name"])

        sample = self.invapi.create_sample(name)
        sample_dup = self.invapi.duplicate(sample)
        self.assertNotEqual(sample["id"], sample_dup["id"])

        ss = sample["subSamples"][0]
        ss_dup = self.invapi.duplicate(ss)
        self.assertNotEqual(ss["id"], ss_dup["id"])

    def test_get_benches(self):
        benches = self.invapi.get_workbenches()
        self.assertGreaterEqual(len(benches), 1)
        bench_ob = inv.Container.of(benches[0])
        self.assertTrue(bench_ob.is_workbench())

    def test_bulk_create_top_level_containers(self):
        list_post = inv.ListContainerPost("list1", description="xxx")
        grid_post = inv.GridContainerPost("grid1", 2, 4, description="xxx")
        results = self.invapi.bulk_create_container(list_post, grid_post)
        self.assertTrue(results.is_ok())
        self.assertEqual(2, len(results.data["results"]))

    def test_bulk_create_containers_in_bench(self):
        list_post = inv.ListContainerPost(
            "list1", description="xxx", location=inv.BenchTargetLocation()
        )
        grid_post = inv.GridContainerPost(
            "grid1", 2, 4, description="xxx", location=inv.BenchTargetLocation()
        )
        results = self.invapi.bulk_create_container(list_post, grid_post)
        self.assertTrue(results.is_ok())
        self.assertEqual(2, len(results.data["results"]))

        ids = [
            x["record"]["parentContainers"][0]["globalId"]
            for x in results.success_results()
        ]
        self.assertTrue(all(inv.Id(x).is_bench() for x in ids))

    def test_bulk_create_containers_in_list(self):
        target_c = self.invapi.create_list_container("top-level")

        grid_posts = [
            inv.GridContainerPost(
                f"grid-{i}",
                2,
                4,
                description="grid",
                location=inv.ListContainerTargetLocation(target_c["id"]),
            )
            for i in range(3)
        ]
        list_posts = [
            inv.ListContainerPost(
                f"list-{i}",
                description="list",
                location=inv.ListContainerTargetLocation(target_c["id"]),
            )
            for i in range(3)
        ]
        list_posts.extend(grid_posts)
        results = self.invapi.bulk_create_container(*list_posts)
        self.assertTrue(results.is_ok())
        self.assertEqual(6, len(results.data["results"]))
        ids = [
            x["record"]["parentContainers"][0]["globalId"]
            for x in results.success_results()
        ]
        self.assertTrue(all(parent_id == target_c["globalId"] for parent_id in ids))

    def test_bulk_create_containers_in_grid(self):
        num_items = 5
        grid = self.invapi.create_grid_container(
            "grid1", 1, num_items, description="xxx"
        )
        ## Create 5 list containers and add them to cells in the grid.
        list_posts = [
            inv.ListContainerPost(
                f"c-{i}", location=inv.GridContainerTargetLocation(grid["id"], i + 1, 1)
            )
            for i in range(num_items)
        ]

        results = self.invapi.bulk_create_container(*list_posts)
        self.assertTrue(results.is_ok())
        self.assertEqual(5, len(results.data["results"]))
        for list_c in results.data["results"]:
            self.assertEqual(grid["id"], list_c["record"]["parentContainers"][0]["id"])

    def test_container_must_store_samples_or_containers(self):
        self.assertRaises(
            ValueError,
            self.invapi.create_list_container,
            "n",
            "",
            "",
            [],
            False,
            False,
            "t",
        )

    def test_grid_container_must_store_samples_or_containers(self):
        self.assertRaises(
            ValueError,
            self.invapi.create_grid_container,
            "n",
            1,
            2,
            "",
            "",
            [],
            False,
            False,
            "t",
        )

    def test_create_list_container(self):
        name = base.random_string()
        ct = self.invapi.create_list_container(
            name, tags=inv.gen_tags(["ab", "cd", "ef"]), can_store_samples=False
        )
        ## default is top-level
        self.assertTrue(ct["cType"] == "LIST")
        self.assertEqual(0, len(ct["parentContainers"]))
        self.assertFalse(ct["canStoreSamples"])

        ## create in Bench
        ct_in_wb = self.invapi.create_list_container(
            name,
            tags=inv.gen_tags(["ab", "cd", "ef"]),
            location=inv.BenchTargetLocation(),
        )
        self.assertEqual("BE", ct_in_wb["parentContainers"][0]["globalId"][0:2])

        ## create in parent list container
        ct_sub_container = self.invapi.create_list_container(
            name,
            tags=inv.gen_tags(["ab", "cd", "ef"]),
            location=inv.TargetLocation(ct["id"]),
        )
        self.assertEqual(
            ct["globalId"], ct_sub_container["parentContainers"][0]["globalId"]
        )

    def _createImageContainerPost(self):
        image_file = base.get_datafile("freezer.jpg")
        loci = [(180, 300), (740, 350), (520, 300)]
        image_post = inv.ImageContainerPost("freezer", image_file, loci)
        return image_post

    def test_create_image_container_from_reader(self):
        image_file = base.get_datafile("freezer.jpg")
        loci = [(180, 300), (740, 350), (520, 300)]
        with open(image_file, "rb") as b:
            image_post = inv.ImageContainerPost("freezer", b, loci)
        c = self.invapi.create_image_container(image_post)
        self.assertIsNotNone(c["id"])
        self.assertEqual(3, len(c["locations"]))

    def test_create_image_container(self):
        image_post = self._createImageContainerPost()
        c = self.invapi.create_image_container(image_post)
        self.assertIsNotNone(c["id"])
        self.assertEqual(3, len(c["locations"]))

        image_c_object = inv.ImageContainer(c)
        self.assertTrue(image_c_object.is_image())
        self.assertEqual(3, image_c_object.capacity())
        self.assertEqual(0, image_c_object.used_locations())
        self.assertEqual(3, image_c_object.free_locations())

    def test_add_new_image_locations_to_image_container(self):
        image_post = self._createImageContainerPost()
        image_c = self.invapi.create_image_container(image_post)
        initial_location_count = len(image_c["locations"])
        loci = [(80, 800), (740, 450), (520, 400)]
        updated = self.invapi.add_locations_to_image_container(image_c, *loci)
        self.assertEqual(initial_location_count + 3, len(updated["locations"]))

    def test_delete_new_image_locations_from_image_container(self):
        image_post = self._createImageContainerPost()
        image_c = self.invapi.create_image_container(image_post)
        image_c_object = inv.ImageContainer(image_c)
        self.assertEqual(3, image_c_object.capacity())
        to_delete = [x["id"] for x in image_c["locations"]]
        updated = self.invapi.delete_locations_from_image_container(image_c, *to_delete)
        image_c_object = inv.ImageContainer(updated)
        self.assertEqual(0, image_c_object.capacity())

    def test_create_container_in_image_container(self):
        image_post = self._createImageContainerPost()
        image_c = self.invapi.create_image_container(image_post)
        first_location = image_c["locations"][0]["id"]
        sub_container = self.invapi.create_list_container(
            "list",
            location=inv.ImageContainerTargetLocation(image_c["id"], first_location),
        )

        self.assertEqual(image_c["id"], sub_container["parentContainers"][0]["id"])

    def test_add_items_to_image_container(self):
        image_post = self._createImageContainerPost()
        image_c = self.invapi.create_image_container(image_post)
        loci = [loc["id"] for loc in image_c["locations"]]
        sample = self.invapi.create_sample("in-image", subsample_count=3)
        result = self.invapi.add_items_to_image_container(
            image_c, sample["subSamples"], loci
        )
        self.assertTrue(result.is_ok())
        self.assertEqual(3, len(result.success_results()))
        ## reload:
        image_c = inv.ImageContainer(
            self.invapi.get_container_by_id(image_c, include_content=True)
        )
        self.assertEqual(0, image_c.free_locations())
        self.assertEqual(3, image_c.capacity())

    def test_move_container_to_list_container(self):
        name = base.random_string() + "_to_move"
        toMove = self.invapi.create_list_container(name)
        name_target = base.random_string() + "_target"
        target = self.invapi.create_list_container(name_target)
        moved = self.invapi.add_items_to_list_container(
            target["id"], toMove["globalId"]
        )
        self.assertTrue(moved.is_ok())

    def test_move_subsamples_to_list_container(self):
        name = base.random_string() + "_to_move"
        toMove = self.invapi.create_sample(name, subsample_count=2)
        name_target = base.random_string() + "_target"
        target = self.invapi.create_list_container(name_target)

        ## get the 2 subsample ids ad move to container
        subsample_ids = [ss["globalId"] for ss in toMove["subSamples"]]
        moved = self.invapi.add_items_to_list_container(target["id"], *subsample_ids)
        self.assertTrue(moved.is_ok())

    def test_move_single_item_to_grid(self):
        grid_c = self.invapi.create_grid_container("gridX", 3, 2)
        sample = self.invapi.create_sample(name="multiS", subsample_count=1)
        self.invapi.add_items_to_grid_container(
            grid_c, inv.ByRow(2, 1, 2, 3, sample["subSamples"][0]["globalId"])
        )

        ## now reload the container, which should show subsamples
        updated_container_json = self.invapi.get_container_by_id(
            grid_c["id"], include_content=True
        )
        container = inv.Container.of(updated_container_json)
        self.assertEqual(6, container.capacity())
        self.assertEqual(5, container.free())
        self.assertEqual(1, container.in_use())
        self.assertTrue((2, 1) in container.used_locations())

    def test_move_container_and_subsample_to_grid(self):
        grid_c = self.invapi.create_grid_container("gridX", 3, 2)
        sample = self.invapi.create_sample(name="multiS", subsample_count=1)
        other_container = self.invapi.create_list_container("toMove")
        ids_to_move = [sample["subSamples"][0]["globalId"], other_container["globalId"]]
        result = self.invapi.add_items_to_grid_container(
            grid_c, inv.ByRow(1, 1, 3, 2, *ids_to_move)
        )
        self.assertTrue(result.is_ok())

    def test_cannot_move_too_many_items_b4_request(self):
        rows = 2
        cols = 2
        grid_c = self.invapi.create_grid_container("gridX", rows, cols)
        sample = self.invapi.create_sample(
            name="toomany", subsample_count=rows * cols + 1
        )

        ss_ids = [x["globalId"] for x in sample["subSamples"]]
        ## using GridContainer object, we can check capacity before requesting
        self.assertRaises(
            ValueError,
            self.invapi.add_items_to_grid_container,
            inv.GridContainer(grid_c),
            inv.ByRow(1, 1, 2, 2, *ss_ids),
        )

    def test_place_by_location(self):
        grid_c = self.invapi.create_grid_container("gridExact", 2, 5)
        sample = self.invapi.create_sample(
            name="placing_in_container", subsample_count=5
        )
        ids_to_move = [x["globalId"] for x in sample["subSamples"]]
        ## place items in the top row
        locations = [inv.GridLocation(x + 1, 1) for x in range(5)]
        result = self.invapi.add_items_to_grid_container(
            grid_c, inv.ByLocation(locations, *ids_to_move)
        )
        self.assertTrue(result.is_ok())
        ## get container
        updated_container_json = self.invapi.get_container_by_id(
            grid_c["id"], include_content=True
        )
        container = inv.Container.of(updated_container_json)
        self.assertEqual(10, container.capacity())
        self.assertEqual(5, container.in_use())

    def test_cannot_move_too_many_items_with_request(self):
        grid_c = self.invapi.create_grid_container("gridX", 1, 2)
        sample = self.invapi.create_sample(name="toomany", subsample_count=4)

        ss_ids = [x["globalId"] for x in sample["subSamples"]]
        ## using just id, we try to make request anyway
        resp = self.invapi.add_items_to_grid_container(
            grid_c["id"], inv.ByRow(1, 1, 2, 1, *ss_ids[0:2])
        )
        self.assertTrue(resp.is_ok())
        ## overwrite, what happens
        resp2 = self.invapi.add_items_to_grid_container(
            grid_c["id"], inv.ByRow(1, 1, 2, 1, *ss_ids[2:4])
        )

        self.assertFalse(resp2.is_ok())
        self.assertTrue(resp2.is_failed())

    def test_bulk_move_to_grid(self):
        grid_c = self.invapi.create_grid_container("gridX", 7, 3)
        sample = self.invapi.create_sample(name="multiS", subsample_count=10)
        ss_ids = [x["globalId"] for x in sample["subSamples"]]
        rc = self.invapi.add_items_to_grid_container(
            grid_c, inv.ByColumn(2, 1, 3, 7, *ss_ids)
        )
        ## get list of updated subsamples
        self.assertEqual(10, len(rc.data["results"]))

        ## now reload the container, which should show subsamples
        updated_container_json = self.invapi.get_container_by_id(
            grid_c["id"], include_content=True
        )
        container = inv.Container.of(updated_container_json)
        self.assertEqual(21, container.capacity())
        self.assertEqual(11, container.free())
        self.assertEqual(10, container.in_use())

    def test_calculate_grid_start(self):
        total_cols = 5
        total_rows = 4
        self.assertEqual(
            7,
            inv._calculate_start_index(
                3, 2, total_cols, total_rows, inv.FillingStrategy.BY_ROW
            ),
        )
        self.assertEqual(
            9,
            inv._calculate_start_index(
                3, 2, total_cols, total_rows, inv.FillingStrategy.BY_COLUMN
            ),
        )
        self.assertEqual(
            0,
            inv._calculate_start_index(
                1, 1, total_cols, total_rows, inv.FillingStrategy.BY_COLUMN
            ),
        )
        self.assertEqual(
            19,
            inv._calculate_start_index(
                5, 4, total_cols, total_rows, inv.FillingStrategy.BY_COLUMN
            ),
        )
        self.assertEqual(
            19,
            inv._calculate_start_index(
                5, 4, total_cols, total_rows, inv.FillingStrategy.BY_ROW
            ),
        )

    def test_calculate_grid_start_validation(self):
        self.assertRaises(
            ValueError,
            inv._calculate_start_index,
            -1,
            2,
            5,
            4,
            inv.FillingStrategy.BY_ROW,
        )
        self.assertRaises(
            ValueError,
            inv._calculate_start_index,
            -2,
            -1,
            5,
            4,
            inv.FillingStrategy.BY_ROW,
        )

        self.assertRaises(
            ValueError,
            inv._calculate_start_index,
            6,
            2,
            5,
            4,
            inv.FillingStrategy.BY_ROW,
        )

        self.assertRaises(
            ValueError,
            inv._calculate_start_index,
            5,
            5,
            5,
            4,
            inv.FillingStrategy.BY_ROW,
        )

    def test_barcode(self):
        barcode_bytes = self.invapi.barcode("SA14567")
        self.assertTrue(len(barcode_bytes) > 0)
        self.assertTrue(barcode_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

        outfile = "out10.png"
        try:
            qr_bytes = self.invapi.barcode(
                "SA12345", outfile=outfile, barcode_type=inv.BarcodeFormat.QR
            )
            self.assertTrue(len(qr_bytes) > 0)
            self.assertTrue(qr_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(os.path.exists(outfile))
            self.assertTrue(os.path.getsize(outfile) > 0)
        finally:
            if os.path.exists(outfile):
                os.remove(outfile)

    def test_delete_samples(self):
        new_sample = self.invapi.create_sample("to_delete")

        total_deleted = self.invapi.list_samples(
            sample_filter=inv.SearchFilter(
                deleted_item_filter=inv.DeletedItemFilter.DELETED_ONLY
            )
        )["totalHits"]
        self.invapi.delete_sample(new_sample["id"])
        total_deleted2 = self.invapi.list_samples(
            sample_filter=inv.SearchFilter(
                deleted_item_filter=inv.DeletedItemFilter.DELETED_ONLY
            )
        )["totalHits"]
        self.assertEqual(total_deleted2, total_deleted + 1)

    def test_create_sample_template(self):
        tb = template_builder.TemplateBuilder("toTest", "ml")
        t_json = tb.text("Notes").number("pH", 7).build()
        st = self.invapi.create_sample_template(t_json)
        self.assertTrue("id" in st)
        self.assertEqual("toTest", st["name"])
        self.assertEqual(2, len(st["fields"]))

    def test_delete_restore_sample_template(self):
        t_json = (
            template_builder.TemplateBuilder("toTest", "ml")
            .text("Notes")
            .number("pH", 7)
            .build()
        )
        st = self.invapi.create_sample_template(t_json)

        self.invapi.delete_sample_template(st["id"])
        restored = self.invapi.restore_sample_template(st["id"])
        self.assertTrue("id" in restored)
        self.assertEqual(2, len(restored["fields"]))

    def test_post_retrieve_sample_template_icon(self):
        t_json = (
            template_builder.TemplateBuilder("WithIcon", "ml")
            .text("Notes")
            .number("pH", 7)
            .build()
        )
        st = self.invapi.create_sample_template(t_json)
        icon_file = base.get_datafile("antibodySample150.png")
        with open(icon_file, "rb") as icon:
            updated_template = self.invapi.set_sample_template_icon(st["id"], icon)
            self.assertTrue(updated_template["iconId"] > 0)
        outfile = "downloaded.png"
        try:
            self.invapi.get_sample_template_icon(
                st["id"], updated_template["iconId"], outfile
            )
            self.assertEqual(1600, os.path.getsize(outfile))
        finally:
            os.remove(os.path.join(os.getcwd(), outfile))

    def test_list_sample_templates(self):
        results = self.invapi.list_sample_templates()
        self.assertTrue(results["totalHits"] > 0)
        self.assertTrue(all([a["template"] for a in results["templates"]]))

    def test_create_sample_from_template(self):

        ## create a new template with different fields
        builder = template_builder.TemplateBuilder("MyEnzyme", "ml")
        st_json = (
            builder.string("comment")
            .number("pH")
            .radio("type", ["Commercial", "Academic"], "Commercial")
            .choice("supplier", ["NEB", "BM", "Sigma"])
            .date("manufacture date")
            .time("manufacture time")
            .uri("website")
            .attachment("Safety Data", "Cosh form pdf")
            .build()
        )
        st = self.invapi.create_sample_template(st_json)

        ## create a template specific object to validate and store field information
        ForSampleCreation = sample_builder2.FieldBuilderGenerator().generate_class(st)
        sample = ForSampleCreation()

        website = "https://mysample.supplier.com"
        ## can set in any order
        sample.supplier = ["NEB"]
        sample.comment = "Some comment"
        sample.ph = 4.7
        sample.manufacture_time = dt.time(11, 20)
        sample.type = "Commercial"
        sample.website = website
        sample.manufacture_date = dt.date(2022, 1, 21)
        sample.safety_data = "A description of this specific PDF"

        fields_to_post = sample.to_field_post()

        created_sample = self.invapi.create_sample(
            name="From MyEnzyme", sample_template_id=st["id"], fields=fields_to_post
        )

        self.assertIsNotNone(created_sample["id"])
        self.assertEqual("Some comment", created_sample["fields"][0]["content"])
        self.assertEqual(4.7, float(created_sample["fields"][1]["content"]))
        self.assertEqual(
            "Commercial", created_sample["fields"][2]["selectedOptions"][0]
        )
        self.assertEqual("NEB", created_sample["fields"][3]["selectedOptions"][0])
        self.assertEqual("2022-01-21", created_sample["fields"][4]["content"])
        self.assertEqual("11:20", created_sample["fields"][5]["content"])
        self.assertEqual(website, created_sample["fields"][6]["content"])

    @pytest.mark.skip(reason="requires test user to be in a group with another user")
    def test_transfer_sample_owner(self):
        sample = self.invapi.create_sample(base.random_string(5))
        updated = self.invapi.transfer_sample_owner(sample["id"], "user2b")
        self.assertEqual("user2b", updated["owner"]["username"])

    @pytest.mark.skip(reason="requires test user to be in a group with another user")
    def test_transfer_sample_template_owner(self):
        st_json = template_builder.TemplateBuilder("MyEnzyme", "ml").build()
        st = self.invapi.create_sample_template(st_json)
        updated = self.invapi.transfer_sample_owner(st["id"], "user2b")
        self.assertEqual("user2b", updated["owner"]["username"])

    def test_rename_template(self):
        st_json = template_builder.TemplateBuilder("MyEnzyme", "ml").build()
        st = self.invapi.create_sample_template(st_json)
        new_name = "MyEnzyme2"
        updated = self.invapi.rename(st["globalId"], new_name)
        self.assertEqual(new_name, updated["name"])

    def test_attach_file_to_attachment_field(self):
        st_json = (
            template_builder.TemplateBuilder("MyEnzyme", "ml")
            .attachment("Safety Data", "Coshh")
            .build()
        )
        st = self.invapi.create_sample_template(st_json)
        created_sample = self.invapi.create_sample(
            name="FromAttachment", sample_template_id=st["id"]
        )
        ## upload a file separately, using the field ID.
        data_file = base.get_any_datafile()
        with open(data_file, "rb") as f:
            self.invapi.upload_attachment(created_sample["fields"][0]["globalId"], f)

    def test_create_instrument_template(self):
        it_json = (
            template_builder.InstrumentTemplateBuilder("toTest")
            .text("Notes")
            .number("Calibration", 7)
            .build()
        )
        it = self.invapi.create_instrument_template(it_json)
        self.assertTrue("id" in it)
        self.assertEqual("toTest", it["name"])
        self.assertEqual(2, len(it["fields"]))

    def test_delete_restore_instrument_template(self):
        it_json = (
            template_builder.InstrumentTemplateBuilder("toTest").text("Notes").build()
        )
        it = self.invapi.create_instrument_template(it_json)

        self.invapi.delete_instrument_template(it["id"])
        restored = self.invapi.restore_instrument_template(it["id"])
        self.assertTrue("id" in restored)
        self.assertEqual(1, len(restored["fields"]))

    def test_list_instrument_templates(self):
        template_builder_json = template_builder.InstrumentTemplateBuilder(
            base.random_string(5)
        ).build()
        self.invapi.create_instrument_template(template_builder_json)
        results = self.invapi.list_instrument_templates()
        self.assertTrue(results["totalHits"] > 0)

    def test_create_instrument(self):
        instrument_name = base.random_string(5)
        instrument_tags = inv.gen_tags([base.random_string(4)])
        ef1 = inv.ExtraField("f1", inv.ExtraFieldType.TEXT, "hello")
        instrument = self.invapi.create_instrument(
            name=instrument_name,
            tags=instrument_tags,
            extra_fields=[ef1],
        )
        self.assertEqual(instrument_name, instrument["name"])
        self.assertEqual(1, len(instrument["extraFields"]))

    def test_get_single_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        by_id = self.invapi.get_instrument_by_id(instrument["id"])
        self.assertEqual(instrument["globalId"], by_id["globalId"])
        by_global_id = self.invapi.get_instrument_by_id(instrument["globalId"])
        self.assertEqual(instrument["globalId"], by_global_id["globalId"])

    def test_list_instruments(self):
        self.invapi.create_instrument(base.random_string(5))
        results = self.invapi.list_instruments()
        self.assertTrue(results["totalHits"] > 0)

    def test_delete_restore_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        self.invapi.delete_instrument(instrument["id"])
        restored = self.invapi.restore_instrument(instrument["id"])
        self.assertEqual(instrument["globalId"], restored["globalId"])

    def test_rename_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        new_name = "renamed_" + instrument["name"]
        updated = self.invapi.rename(instrument["globalId"], new_name)
        self.assertEqual(new_name, updated["name"])

    def test_set_image_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        file = base.get_datafile("antibodySample150.png")
        with open(file, "rb") as f:
            updated_instrument = self.invapi.set_image(instrument, f)

        links = updated_instrument["_links"]
        for link in links:
            if link["rel"] == "image":
                self.assertFalse(link["link"].endswith("-1"))

    def test_duplicate_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        duplicated = self.invapi.duplicate(instrument["globalId"], "duplicated name")
        self.assertEqual("duplicated name", duplicated["name"])
        self.assertNotEqual(instrument["id"], duplicated["id"])

    def test_create_instrument_from_template(self):
        builder = template_builder.InstrumentTemplateBuilder("MyMicroscope")
        it_json = (
            builder.string("Serial Number").number("Calibration").uri("Manual").build()
        )
        it = self.invapi.create_instrument_template(it_json)

        ForInstrumentCreation = sample_builder2.FieldBuilderGenerator().generate_class(
            it
        )
        instrument_fields = ForInstrumentCreation()
        instrument_fields.serial_number = "SN-1234"
        instrument_fields.calibration = 4.7
        instrument_fields.manual = "https://myinstrument.supplier.com"

        created_instrument = self.invapi.create_instrument(
            name="From MyMicroscope",
            instrument_template_id=it["id"],
            fields=instrument_fields.to_field_post(),
        )

        self.assertIsNotNone(created_instrument["id"])
        self.assertEqual("SN-1234", created_instrument["fields"][0]["content"])
        self.assertEqual(4.7, float(created_instrument["fields"][1]["content"]))
        self.assertEqual(
            "https://myinstrument.supplier.com",
            created_instrument["fields"][2]["content"],
        )

    def test_add_extra_fields_instrument(self):
        instrument = self.invapi.create_instrument(base.random_string(5))
        ef1 = inv.ExtraField("f1", inv.ExtraFieldType.TEXT, "hello")
        updated = self.invapi.add_extra_fields(instrument["globalId"], ef1)
        self.assertEqual(1, len(updated["extraFields"]))

    def _skip_if_datacite_configured(self):
        """
        The DataCite tests overwrite the server's DataCite settings. The API
        never returns the stored password, so real settings could not be put
        back afterwards: skip rather than clobber them.
        """
        reason = datacite_settings_conflict(self.invapi.get_datacite_settings())
        if reason:
            self.skipTest(reason)

    def test_update_datacite_settings_enabled(self):
        """
        Test updating DataCite settings when enabling DataCite
        """
        self._skip_if_datacite_configured()

        try:
            # Test with enabled DataCite settings
            server_url = "https://api.test.datacite.org"
            username = "test_user"
            password = "test_password"
            repository_prefix = "10.12345"

            result = self.invapi.update_datacite_settings(
                enabled=True,
                server_url=server_url,
                username=username,
                password=password,
                repository_prefix=repository_prefix,
            )

            # Verify the response structure
            self.assertIsInstance(result, dict)
            self.assertEqual(result["serverUrl"], server_url)
            self.assertEqual(result["username"], username)
            # No assertion on "password": newer RSpace servers treat it as
            # write-only and return null instead of echoing it back.
            self.assertEqual(result["repositoryPrefix"], repository_prefix)
            self.assertEqual(result["enabled"], "true")

        finally:
            self.invapi.update_datacite_settings(enabled=False)

    def test_update_datacite_settings_disabled(self):
        """
        Test updating DataCite settings when disabling DataCite
        """
        self._skip_if_datacite_configured()

        try:
            # Test with disabled DataCite settings - only enabled parameter needed
            result = self.invapi.update_datacite_settings(enabled=False)

            self.assertIsInstance(result, dict)
            self.assertEqual(result["enabled"], "false")

        finally:
            self.invapi.update_datacite_settings(enabled=False)

    def test_datacite_connection_with_valid_settings(self):
        """
        Test the DataCite connection test functionality with properly configured settings
        """
        self._skip_if_datacite_configured()

        try:
            # Configure DataCite with valid test settings
            self.invapi.update_datacite_settings(
                enabled=True,
                server_url="https://api.test.datacite.org",
                username="test_user",
                password="test_password",
                repository_prefix="10.12345",
            )

            # Test the connection - this should return a boolean
            result = self.invapi.test_datacite_connection()

            # Verify the result is a boolean
            self.assertIsInstance(result, bool)
            # Note: The actual result (True/False) depends on the server configuration
            # and whether the test credentials are valid, so we can't assert a specific value

        finally:
            self.invapi.update_datacite_settings(enabled=False)

    def test_datacite_connection_with_invalid_settings(self):
        """
        Test that DataCite connection test returns False with obviously wrong settings
        """
        self._skip_if_datacite_configured()

        try:
            # Configure DataCite with obviously invalid settings
            self.invapi.update_datacite_settings(
                enabled=True,
                server_url="https://invalid-nonexistent-datacite-server-12345.com",
                username="definitely_invalid_user",
                password="definitely_invalid_password",
                repository_prefix="99.99999",
            )

            # Test the connection with invalid settings
            result = self.invapi.test_datacite_connection()

            # Should return False when connection fails due to invalid settings
            self.assertFalse(result)

        finally:
            self.invapi.update_datacite_settings(enabled=False)

    def test_get_datacite_settings(self):
        """
        Test that get_datacite_settings returns a valid response
        """
        result = self.invapi.get_datacite_settings()

        # Should return a dictionary
        self.assertIsInstance(result, dict)
        # Should contain the provider's settings fields
        self.assertIn("provider", result)
        self.assertIn("enabled", result)
        self.assertIn("serverUrl", result)
        self.assertIn("repositoryPrefix", result)
        # datacite_settings_conflict() relies on the password never being
        # returned: None when a secret is stored, "" when there is none.
        self.assertIn("password", result)
        self.assertTrue(
            result["password"] is None or result["password"] == "",
            "the server must not return a stored DataCite password",
        )

    def test_add_link_extra_field(self):
        target = self.invapi.create_sample(base.random_string())
        source = self.invapi.create_sample(base.random_string())
        link_ef = inv.ExtraField.link(
            "related", inv.RelationType.IS_DERIVED_FROM, target["globalId"]
        )
        updated = self.invapi.add_extra_fields(source["globalId"], link_ef)
        link_fields = [
            f
            for f in updated["extraFields"]
            if f["type"] == inv.ExtraFieldType.LINK.value
        ]
        self.assertEqual(1, len(link_fields))
        self.assertEqual(target["globalId"], link_fields[0]["link"]["targetGlobalId"])

    def test_create_sample_with_link_extra_field(self):
        target = self.invapi.create_sample(base.random_string())
        link_ef = inv.ExtraField.link(
            "cites", inv.RelationType.CITES, target["globalId"]
        )
        sample = self.invapi.create_sample(
            name=base.random_string(), extra_fields=[link_ef]
        )
        link_fields = [
            f
            for f in sample["extraFields"]
            if f["type"] == inv.ExtraFieldType.LINK.value
        ]
        self.assertEqual(1, len(link_fields))

    def test_get_referencing_items(self):
        target = self.invapi.create_sample(base.random_string())
        source = self.invapi.create_sample(base.random_string())
        link_ef = inv.ExtraField.link(
            "ref", inv.RelationType.REFERENCES, target["globalId"]
        )
        self.invapi.add_extra_fields(source["globalId"], link_ef)
        referencing = self.invapi.get_referencing_items(target["globalId"])
        self.assertIsInstance(referencing, dict)

    def test_get_link_target_summary(self):
        target = self.invapi.create_sample(base.random_string())
        summary = self.invapi.get_link_target_summary(target["globalId"])
        self.assertEqual(target["globalId"], summary["globalId"])

    def test_create_sample_template_with_link_field(self):
        template_post = (
            template_builder.TemplateBuilder(base.random_string(), "ml")
            .link(
                "related items",
                allowed_relation_types=[inv.RelationType.IS_DERIVED_FROM],
                mandatory=False,
            )
            .build()
        )
        template = self.invapi.create_sample_template(template_post)
        link_fields = [
            f for f in template["fields"] if f["type"] == inv.ExtraFieldType.LINK.value
        ]
        self.assertEqual(1, len(link_fields))

    @staticmethod
    def _csv(content: str) -> io.BytesIO:
        f = io.BytesIO(content.encode("utf-8"))
        f.name = "test.csv"
        return f

    def test_parse_samples_csv(self):
        parse_result = self.invapi.parse_csv_import_file(
            self._csv("Name,Comment\nSample1,hello\nSample2,world"),
            inv.ImportRecordType.SAMPLES,
        )
        self.assertEqual(["Name", "Comment"], parse_result["columnNames"])
        self.assertEqual(2, parse_result["rowsCount"])
        # samples parse returns a suggested template
        self.assertIsNotNone(parse_result["templateInfo"])

    def test_import_samples_csv_creates_template(self):
        # Every CSV column must either map to a built-in field or correspond to
        # a template field; here both columns map to built-in fields, so a
        # zero-field template is compatible.
        template_name = base.random_string(8)
        result = self.invapi.import_samples_csv(
            self._csv("Name,Comment\nSample1,hello\nSample2,world"),
            field_mappings={"Name": "name", "Comment": "description"},
            template_info={"name": template_name},
        )
        self.assertEqual("COMPLETED", result["status"])
        sample_result = result["sampleResults"]
        self.assertTrue(sample_result["templateCreated"])
        self.assertEqual(2, sample_result["successCount"])
        self.assertEqual(0, sample_result["errorCount"])

    def test_import_samples_csv_requires_name_mapping(self):
        with self.assertRaises(ValueError):
            self.invapi.import_samples_csv(
                self._csv("Name\nSample1"),
                field_mappings={"Name": "description"},
                template_info={"name": base.random_string(8)},
            )

    def test_import_samples_csv_requires_template(self):
        with self.assertRaises(ValueError):
            self.invapi.import_samples_csv(
                self._csv("Name\nSample1"), field_mappings={"Name": "name"}
            )

    def test_import_samples_csv_rejects_duplicate_name_mapping(self):
        with self.assertRaises(ValueError):
            self.invapi.import_samples_csv(
                self._csv("Name,Alias\nSample1,S1"),
                field_mappings={"Name": "name", "Alias": "name"},
                template_info={"name": base.random_string(8)},
            )

    def test_import_containers_csv(self):
        result = self.invapi.import_containers_csv(
            self._csv("Name\nContainer1\nContainer2"),
            field_mappings={"Name": "name"},
        )
        self.assertEqual("COMPLETED", result["status"])
        container_result = result["containerResults"]
        self.assertEqual(2, container_result["successCount"])
        self.assertEqual(0, container_result["errorCount"])

    def test_import_subsamples_into_existing_sample(self):
        sample = self.invapi.create_sample(base.random_string(8))
        global_id = sample["globalId"]
        result = self.invapi.import_subsamples_csv(
            self._csv(
                f"Name,Parent sample\nSubSample1,{global_id}\nSubSample2,{global_id}"
            ),
            field_mappings={
                "Name": "name",
                "Parent sample": "parent sample global id",
            },
        )
        self.assertEqual("COMPLETED", result["status"])
        subsample_result = result["subSampleResults"]
        self.assertEqual(2, subsample_result["successCount"])
        self.assertEqual(0, subsample_result["errorCount"])

    def test_import_subsamples_csv_requires_parent_sample(self):
        with self.assertRaises(ValueError):
            self.invapi.import_subsamples_csv(
                self._csv("Name\nSubSample1"),
                field_mappings={"Name": "name"},
            )

    def test_import_subsamples_csv_rejects_duplicate_parent_mapping(self):
        with self.assertRaises(ValueError):
            self.invapi.import_subsamples_csv(
                self._csv("Name,P1,P2\nSubSample1,SA1,SA2"),
                field_mappings={
                    "Name": "name",
                    "P1": "parent sample global id",
                    "P2": "parent sample global id",
                },
            )


class LinkFieldUnitTest(unittest.TestCase):
    """
    Pure unit tests for Inventory Link field value objects and builders that
    do not require a live RSpace server.
    """

    def test_inventory_link_to_dict_with_enum(self):
        link = inv.InventoryLink(
            inv.RelationType.IS_CALIBRATED_BY, "IT42", version_pin=3
        )
        self.assertEqual(
            {
                "relationType": "IsCalibratedBy",
                "targetGlobalId": "IT42",
                "versionPin": 3,
            },
            link._toDict(),
        )

    def test_inventory_link_accepts_raw_string_relation_type(self):
        link = inv.InventoryLink("References", "GL9")
        self.assertEqual("References", link._toDict()["relationType"])
        # version pin omitted when not set
        self.assertNotIn("versionPin", link._toDict())

    def test_inventory_link_rejects_disallowed_target_prefix(self):
        with self.assertRaises(ValueError):
            inv.InventoryLink(inv.RelationType.CITES, "ZZ1")

    def test_inventory_link_rejects_empty_target(self):
        with self.assertRaises(ValueError):
            inv.InventoryLink(inv.RelationType.CITES, "")

    def test_extra_field_link_serialization(self):
        ef = inv.ExtraField.link("f", inv.RelationType.IS_DERIVED_FROM, "SA1")
        self.assertEqual("link", ef.data["type"])
        self.assertEqual("SA1", ef.data["link"]["targetGlobalId"])
        self.assertNotIn("content", ef.data)

    def test_link_extra_field_requires_link_argument(self):
        with self.assertRaises(ValueError):
            inv.ExtraField("f", inv.ExtraFieldType.LINK)

    def test_link_extra_field_rejects_content(self):
        with self.assertRaises(ValueError):
            inv.ExtraField(
                "f",
                inv.ExtraFieldType.LINK,
                content="x",
                link=inv.InventoryLink(inv.RelationType.CITES, "SA1"),
            )

    def test_non_link_field_rejects_link_argument(self):
        with self.assertRaises(ValueError):
            inv.ExtraField(
                "f",
                inv.ExtraFieldType.TEXT,
                link=inv.InventoryLink(inv.RelationType.CITES, "SA1"),
            )

    def test_relation_type_is_valid(self):
        self.assertTrue(inv.RelationType.is_valid("IsCalibratedBy"))
        self.assertFalse(inv.RelationType.is_valid("NotARelation"))

    def test_relation_type_vocabulary_size(self):
        # 38 DataCite 4.7 values plus the PIDINST IsCalibratedBy/Calibrates pair
        self.assertEqual(40, len(list(inv.RelationType)))

    def test_template_builder_link_field(self):
        fields = (
            template_builder.TemplateBuilder("t", "ml")
            .link(
                "links",
                allowed_relation_types=[inv.RelationType.CITES, "References"],
                mandatory=True,
            )
            ._fields()
        )
        self.assertEqual(1, len(fields))
        self.assertEqual("Link", fields[0]["type"])
        self.assertEqual(["Cites", "References"], fields[0]["allowedRelationTypes"])
        self.assertTrue(fields[0]["mandatory"])

    def test_template_builder_link_field_rejects_bad_relation_type(self):
        with self.assertRaises(ValueError):
            template_builder.TemplateBuilder("t", "ml").link(
                "links", allowed_relation_types=["NotARelation"]
            )


class DataCiteGuardUnitTest(unittest.TestCase):
    """Offline checks for the guard that protects a server's DataCite settings."""

    @staticmethod
    def _settings(**overrides):
        base_settings = {
            "provider": "IGSN_DATACITE",
            "serverUrl": "https://api.datacite.org",
            "username": "",
            "password": "",
            "repositoryPrefix": "",
            "enabled": "false",
        }
        return {**base_settings, **overrides}

    def test_blank_settings_are_safe(self):
        self.assertIsNone(datacite_settings_conflict(self._settings()))

    def test_leftover_from_interrupted_run_is_reused(self):
        leftover = self._settings(
            enabled="true",
            username="test_user",
            password=None,
            serverUrl="https://api.test.datacite.org",
            repositoryPrefix="10.12345",
        )
        self.assertIsNone(datacite_settings_conflict(leftover))

    def test_test_username_on_a_real_server_is_not_reused(self):
        real = self._settings(
            enabled="true",
            username="test_user",
            password=None,
            repositoryPrefix="10.99999",
        )
        self.assertIsNotNone(datacite_settings_conflict(real))

    def test_other_username_is_not_reused(self):
        real = self._settings(enabled="true", username="acme", password=None)
        self.assertIsNotNone(datacite_settings_conflict(real))

    def test_stored_secret_without_username_is_not_reused(self):
        self.assertIsNotNone(datacite_settings_conflict(self._settings(password=None)))

    def test_disabled_but_saved_credentials_are_not_reused(self):
        saved = self._settings(username="acme", password=None, repositoryPrefix="10.1")
        self.assertIsNotNone(datacite_settings_conflict(saved))
