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
