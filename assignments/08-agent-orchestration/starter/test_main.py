import pytest
from fastapi.testclient import TestClient

import main
from main import app

client = TestClient(app)


def test_create_and_get_recipe():
    r = client.post(
        "/recipes",
        json={"title": "Pancakes", "ingredients": ["flour", "milk"], "tags": ["breakfast"]},
    )
    assert r.status_code == 200
    rid = r.json()["id"]
    r2 = client.get(f"/recipes/{rid}")
    assert r2.status_code == 200
    assert r2.json()["title"] == "Pancakes"
    assert r2.json()["tags"] == ["breakfast"]


def test_list_recipes():
    client.post("/recipes", json={"title": "Toast"})
    r = client.get("/recipes")
    assert r.status_code == 200
    assert any(rec["title"] == "Toast" for rec in r.json())


def test_unknown_recipe_404():
    r = client.get("/recipes/99999")
    assert r.status_code == 404


def test_shopping_list_merges_and_deduplicates_preserving_order():
    r1 = client.post(
        "/recipes",
        json={"title": "Crepes", "ingredients": ["Flour", "milk", " eggs ", ""]},
    )
    r2 = client.post(
        "/recipes",
        json={"title": "Waffles", "ingredients": [" flour ", "sugar", "MILK", "butter"]},
    )
    r3 = client.post(
        "/recipes",
        json={"title": "Syrup Drizzle", "ingredients": ["Butter", "maple syrup"]},
    )
    id1, id2, id3 = r1.json()["id"], r2.json()["id"], r3.json()["id"]

    res = client.get(f"/shopping-list?ids={id1},{id2},{id3}")
    assert res.status_code == 200
    assert res.json() == {
        "recipe_ids": [id1, id2, id3],
        "ingredients": ["Flour", "milk", "eggs", "sugar", "butter", "maple syrup"],
    }

    # Ordering follows the requested ids order, not database insertion order
    res_reversed = client.get(f"/shopping-list?ids={id2},{id1}")
    assert res_reversed.status_code == 200
    assert res_reversed.json() == {
        "recipe_ids": [id2, id1],
        "ingredients": ["flour", "sugar", "MILK", "butter", "eggs"],
    }


def test_shopping_list_single_and_duplicate_ids():
    r1 = client.post(
        "/recipes",
        json={"title": "Omelette", "ingredients": ["eggs", "Cheese", "eggs", "   "]},
    )
    r2 = client.post(
        "/recipes",
        json={"title": "Plain Water", "ingredients": []},
    )
    id1, id2 = r1.json()["id"], r2.json()["id"]

    single = client.get(f"/shopping-list?ids={id1}")
    assert single.status_code == 200
    assert single.json() == {
        "recipe_ids": [id1],
        "ingredients": ["eggs", "Cheese"],
    }

    duplicate = client.get(f"/shopping-list?ids={id1}, {id1}")
    assert duplicate.status_code == 200
    assert duplicate.json() == {
        "recipe_ids": [id1],
        "ingredients": ["eggs", "Cheese"],
    }

    empty_ingredients = client.get(f"/shopping-list?ids={id2}")
    assert empty_ingredients.status_code == 200
    assert empty_ingredients.json() == {
        "recipe_ids": [id2],
        "ingredients": [],
    }


def test_shopping_list_unknown_recipe_404():
    r1 = client.post("/recipes", json={"title": "Soup", "ingredients": ["water"]})
    id1 = r1.json()["id"]

    res_single_missing = client.get("/shopping-list?ids=999999")
    assert res_single_missing.status_code == 404
    assert "999999" in res_single_missing.json()["detail"]

    res_partial_missing = client.get(f"/shopping-list?ids={id1},888888,999999")
    assert res_partial_missing.status_code == 404
    detail = res_partial_missing.json()["detail"]
    assert "888888" in detail and "999999" in detail


def test_shopping_list_invalid_or_empty_ids_400():
    bad_urls = [
        "/shopping-list",
        "/shopping-list?ids=",
        "/shopping-list?ids=   ",
        "/shopping-list?ids=abc",
        "/shopping-list?ids=1,abc",
        "/shopping-list?ids=1,,2",
        "/shopping-list?ids=1,",
        "/shopping-list?ids=1.5",
    ]
    for url in bad_urls:
        res = client.get(url)
        assert res.status_code == 400, f"Expected 400 for {url}, got {res.status_code}"


@pytest.fixture
def seeded_db(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test_recipes.db")
    main.init_db()
    recipes = [
        {"title": "Pancakes", "ingredients": ["flour", "milk"], "tags": ["breakfast", "sweet"]},
        {"title": "Omelette", "ingredients": ["eggs", "cheese"], "tags": ["Breakfast", "savory"]},
        {"title": "Pasta", "ingredients": ["pasta", "tomato"], "tags": ["dinner"]},
        {"title": "Plain Toast", "ingredients": ["bread"], "tags": []},
        {"title": "Salad", "ingredients": ["lettuce"], "tags": ["  vegan  "]},
    ]
    created = []
    for recipe in recipes:
        resp = client.post("/recipes", json=recipe)
        assert resp.status_code == 200
        created.append(resp.json())
    return created


def test_filter_recipes_by_existing_tag(seeded_db):
    r = client.get("/recipes", params={"tag": "dinner"})
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0] == seeded_db[2]

    r_breakfast = client.get("/recipes", params={"tag": "breakfast"})
    assert r_breakfast.status_code == 200
    breakfast_data = r_breakfast.json()
    assert [rec["title"] for rec in breakfast_data] == ["Pancakes", "Omelette"]
    assert [rec["id"] for rec in breakfast_data] == sorted(rec["id"] for rec in breakfast_data)


def test_filter_recipes_by_tag_case_insensitive_and_whitespace(seeded_db):
    r_upper = client.get("/recipes", params={"tag": "BREAKFAST"})
    assert r_upper.status_code == 200
    assert [rec["title"] for rec in r_upper.json()] == ["Pancakes", "Omelette"]

    r_padded = client.get("/recipes", params={"tag": "  Breakfast  "})
    assert r_padded.status_code == 200
    assert [rec["title"] for rec in r_padded.json()] == ["Pancakes", "Omelette"]

    r_stored_padded = client.get("/recipes", params={"tag": "VEGAN"})
    assert r_stored_padded.status_code == 200
    assert [rec["title"] for rec in r_stored_padded.json()] == ["Salad"]

    # Partial tag string must not match full tag
    r_partial = client.get("/recipes", params={"tag": "break"})
    assert r_partial.status_code == 200
    assert r_partial.json() == []


def test_filter_recipes_by_unmatched_tag_returns_empty_list(seeded_db):
    r = client.get("/recipes", params={"tag": "nonexistent"})
    assert r.status_code == 200
    assert r.json() == []


def test_list_recipes_omitted_or_blank_tag_returns_all(seeded_db):
    expected_ids = [rec["id"] for rec in seeded_db]

    for params in (None, {"tag": ""}, {"tag": "   "}):
        r = client.get("/recipes", params=params)
        assert r.status_code == 200
        data = r.json()
        assert len(data) == len(seeded_db)
        assert [rec["id"] for rec in data] == expected_ids


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_path = tmp_path / "isolated_recipes.db"
    monkeypatch.setattr(main, "DB_PATH", db_path)
    main.init_db()
    return db_path


def test_scale_recipe_quantities_and_fractions(isolated_db):
    created = client.post(
        "/recipes",
        json={
            "title": "Bread",
            "ingredients": [
                "200 g flour",
                "1.5 tsp yeast",
                "1/2 cup sugar",
                "1 1/2 cups milk",
                "1/3 cup oil",
                "pinch of salt",
            ],
            "tags": ["baking"],
        },
    ).json()
    rid = created["id"]

    res_double = client.get(f"/recipes/{rid}/scaled", params={"factor": "2"})
    assert res_double.status_code == 200
    assert res_double.json() == {
        "id": rid,
        "title": "Bread",
        "ingredients": [
            "400 g flour",
            "3 tsp yeast",
            "1 cup sugar",
            "3 cups milk",
            "0.6667 cup oil",
            "pinch of salt",
        ],
        "tags": ["baking"],
    }

    res_triple = client.get(f"/recipes/{rid}/scaled", params={"factor": "3"})
    assert res_triple.status_code == 200
    assert res_triple.json()["ingredients"] == [
        "600 g flour",
        "4.5 tsp yeast",
        "1.5 cup sugar",
        "4.5 cups milk",
        "1 cup oil",
        "pinch of salt",
    ]

    res_half = client.get(f"/recipes/{rid}/scaled", params={"factor": "0.5"})
    assert res_half.status_code == 200
    assert res_half.json()["ingredients"] == [
        "100 g flour",
        "0.75 tsp yeast",
        "0.25 cup sugar",
        "0.75 cups milk",
        "0.1667 cup oil",
        "pinch of salt",
    ]


def test_scale_recipe_ingredient_edge_cases(isolated_db):
    created = client.post(
        "/recipes",
        json={
            "title": "Edge Soup",
            "ingredients": [
                "200g flour",
                "1/2tsp salt",
                "1 1/2tbsp butter",
                ".5 tsp vanilla",
                "  2 cups milk  ",
                "200 g flour\nsifted",
                "1/0 cup water",
                "1 1/0 cup broth",
                "2 cans (400g) tomatoes",
                "2-inch ginger",
                "",
            ],
            "tags": ["soup"],
        },
    ).json()
    rid = created["id"]

    res = client.get(f"/recipes/{rid}/scaled", params={"factor": "2"})
    assert res.status_code == 200
    assert res.json()["ingredients"] == [
        "400g flour",
        "1tsp salt",
        "3tbsp butter",
        "1 tsp vanilla",
        "  4 cups milk  ",
        "400 g flour\nsifted",
        "1/0 cup water",
        "1 1/0 cup broth",
        "4 cans (400g) tomatoes",
        "4-inch ginger",
        "",
    ]

    empty_recipe = client.post(
        "/recipes",
        json={"title": "Empty", "ingredients": [], "tags": []},
    ).json()
    res_empty = client.get(f"/recipes/{empty_recipe['id']}/scaled", params={"factor": "2"})
    assert res_empty.status_code == 200
    assert res_empty.json()["ingredients"] == []


def test_scale_recipe_ranges_and_malformed_prefixes(isolated_db):
    created = client.post(
        "/recipes",
        json={
            "title": "Ranges And Malformed",
            "ingredients": [
                "1-2 cups flour",
                "1\u20132 cups sugar",
                "1/2-1 cup cream",
                "1 1/2-2 cups broth",
                "2-inch ginger",
                "1/2/3 cup",
                "1 1/2/3 cup",
                "1 1/2.5 cup",
                "1.2.3 cup",
                "-1 cup",
                "1-2-3 cups",
                "1-1/0 cups",
                "\u0662\u0660\u0660 g flour",
            ],
            "tags": [],
        },
    ).json()
    rid = created["id"]

    res = client.get(f"/recipes/{rid}/scaled", params={"factor": "3"})
    assert res.status_code == 200
    assert res.json()["ingredients"] == [
        "3-6 cups flour",
        "3\u20136 cups sugar",
        "1.5-3 cup cream",
        "4.5-6 cups broth",
        "6-inch ginger",
        "1/2/3 cup",
        "1 1/2/3 cup",
        "1 1/2.5 cup",
        "1.2.3 cup",
        "-1 cup",
        "1-2-3 cups",
        "1-1/0 cups",
        "\u0662\u0660\u0660 g flour",
    ]


def test_scale_recipe_precision_and_fixed_point_formatting(isolated_db):
    created = client.post(
        "/recipes",
        json={
            "title": "Precision Test",
            "ingredients": [
                "0.1 g saffron",
                "200 g flour",
                "1 g spice",
                "123456.75 g grain",
                "10000000000000000000000000/3 cup oil",
                "1/3 cup oil",
                "0.0001 g extract",
            ],
            "tags": [],
        },
    ).json()
    rid = created["id"]

    res_drift = client.get(f"/recipes/{rid}/scaled", params={"factor": "3"})
    assert res_drift.status_code == 200
    assert res_drift.json()["ingredients"][0] == "0.3 g saffron"

    res_large = client.get(f"/recipes/{rid}/scaled", params={"factor": "5000"})
    assert res_large.status_code == 200
    assert res_large.json()["ingredients"][1] == "1000000 g flour"

    res_small = client.get(f"/recipes/{rid}/scaled", params={"factor": "0.00005"})
    assert res_small.status_code == 200
    assert res_small.json()["ingredients"][2] == "0.00005 g spice"

    res_exact = client.get(f"/recipes/{rid}/scaled", params={"factor": "1"})
    assert res_exact.status_code == 200
    assert res_exact.json()["ingredients"][3] == "123456.75 g grain"
    assert res_exact.json()["ingredients"][4] == "3333333333333333333333333.3333 cup oil"

    res_max_factor = client.get(f"/recipes/{rid}/scaled", params={"factor": "1e9"})
    assert res_max_factor.status_code == 200
    assert res_max_factor.json()["ingredients"][5] == "333333333.3333 cup oil"

    res_min_factor = client.get(f"/recipes/{rid}/scaled", params={"factor": "1e-9"})
    assert res_min_factor.status_code == 200
    assert res_min_factor.json()["ingredients"][6] == "0 g extract"


def test_scale_recipe_does_not_mutate_db(isolated_db):
    original_ingredients = ["200 g flour", "1/2 cup milk"]
    created = client.post(
        "/recipes",
        json={"title": "Pancakes", "ingredients": original_ingredients, "tags": ["breakfast"]},
    ).json()
    rid = created["id"]

    res_scaled = client.get(f"/recipes/{rid}/scaled", params={"factor": "2"})
    assert res_scaled.status_code == 200
    assert res_scaled.json()["ingredients"] == ["400 g flour", "1 cup milk"]

    res_stored = client.get(f"/recipes/{rid}")
    assert res_stored.status_code == 200
    assert res_stored.json()["ingredients"] == original_ingredients


def test_scale_recipe_unknown_id_404(isolated_db):
    res = client.get("/recipes/99999/scaled", params={"factor": "2"})
    assert res.status_code == 404


def test_scale_recipe_invalid_or_missing_factor_400(isolated_db):
    created = client.post(
        "/recipes",
        json={"title": "Cake", "ingredients": ["200 g flour"], "tags": []},
    ).json()
    rid = created["id"]

    res_missing = client.get(f"/recipes/{rid}/scaled")
    assert res_missing.status_code == 400

    bad_factors = [
        "",
        "   ",
        "abc",
        "0",
        "0.0",
        "-2",
        "-0.5",
        "nan",
        "NaN",
        "inf",
        "+inf",
        "-inf",
        "Infinity",
        "-Infinity",
        "1_000",
        "1e10",
        "1e100",
        "1e10000",
        "1e-10",
        "1e-10000",
        "1." + "0" * 1005,
    ]
    for bad in bad_factors:
        res = client.get(f"/recipes/{rid}/scaled", params={"factor": bad})
        assert res.status_code == 400, f"Expected 400 for factor={bad!r}, got {res.status_code}"
