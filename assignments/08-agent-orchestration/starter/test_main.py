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
