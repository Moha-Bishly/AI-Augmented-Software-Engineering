"""Recipe Box — starter app for Week 8.

A tiny FastAPI service for recipes and tags, with a static frontend. Use it as the
playground for concurrent multi-agent work and a generator-critic loop.

Run:
    pip install -r requirements.txt
    uvicorn main:app --reload
    # open http://localhost:8000/
Test:
    pytest
"""
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

BASE = Path(__file__).parent
DB_PATH = BASE / "recipes.db"

app = FastAPI(title="Recipe Box")


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(get_db()) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS recipes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT NOT NULL,
                ingredients TEXT NOT NULL,  -- JSON list of strings
                tags        TEXT NOT NULL   -- JSON list of strings
            )"""
        )
        conn.commit()


init_db()


class RecipeIn(BaseModel):
    title: str
    ingredients: list[str] = []
    tags: list[str] = []


class RecipeOut(BaseModel):
    id: int
    title: str
    ingredients: list[str]
    tags: list[str]


def _row_to_recipe(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "ingredients": json.loads(row["ingredients"]),
        "tags": json.loads(row["tags"]),
    }


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/recipes")
def create_recipe(recipe: RecipeIn):
    with closing(get_db()) as conn:
        cur = conn.execute(
            "INSERT INTO recipes (title, ingredients, tags) VALUES (?, ?, ?)",
            (recipe.title, json.dumps(recipe.ingredients), json.dumps(recipe.tags)),
        )
        conn.commit()
        rid = cur.lastrowid
    return {"id": rid, **recipe.model_dump()}


@app.get("/recipes")
def list_recipes(tag: str | None = None):
    with closing(get_db()) as conn:
        rows = conn.execute("SELECT * FROM recipes ORDER BY id").fetchall()
    recipes = [_row_to_recipe(r) for r in rows]
    if tag is not None:
        normalized_tag = tag.strip().lower()
        if normalized_tag:
            recipes = [
                recipe
                for recipe in recipes
                if any(t.strip().lower() == normalized_tag for t in recipe["tags"])
            ]
    return recipes


@app.get("/recipes/{recipe_id}")
def get_recipe(recipe_id: int):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    return _row_to_recipe(row)


_MIN_FACTOR = Decimal("1e-9")
_MAX_FACTOR = Decimal("1e9")
_MAX_EXACT_DECIMAL_PLACES = 12
_ROUNDED_DECIMAL_PLACES = 4
_MAX_NUMBER_STR_LEN = 1000

_LEADING_WS_RE = re.compile(r"^\s*", re.DOTALL)
_NUM_TOKEN_RE = re.compile(r"^(?:[0-9][0-9./]*|\.[0-9][0-9./]*)", re.ASCII)
_MIXED_FRAC_TAIL_RE = re.compile(r"^([ \t]+)([0-9./]+)", re.ASCII)
_RANGE_SEP_RE = re.compile(r"^([ \t]*[-–][ \t]*)(?=[0-9]|\.[0-9])", re.ASCII)
_VALID_INT_OR_DEC_RE = re.compile(r"^(?:\d+(?:\.\d+)?|\.\d+)$", re.ASCII)
_VALID_FRAC_RE = re.compile(r"^(\d+)/(\d+)$", re.ASCII)


def _parse_factor(factor: str | None) -> Fraction:
    """Validate and parse the required positive finite scale factor into an exact Fraction."""
    if factor is None or not factor.strip():
        raise HTTPException(
            status_code=400,
            detail="factor query parameter is required and must be a positive finite number",
        )
    token = factor.strip()
    if "_" in token or len(token) > _MAX_NUMBER_STR_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"invalid scale factor: {token!r}",
        )
    try:
        dec = Decimal(token)
    except InvalidOperation:
        raise HTTPException(
            status_code=400,
            detail=f"invalid scale factor: {token!r}",
        )
    if not dec.is_finite():
        raise HTTPException(
            status_code=400,
            detail="factor must be a finite number",
        )
    if dec <= 0:
        raise HTTPException(
            status_code=400,
            detail="factor must be greater than 0",
        )
    if dec < _MIN_FACTOR or dec > _MAX_FACTOR:
        raise HTTPException(
            status_code=400,
            detail="factor must be between 1e-9 and 1e9",
        )
    return Fraction(dec)


def _parse_fraction_token(token: str) -> Fraction | None:
    if len(token) > _MAX_NUMBER_STR_LEN:
        return None
    match = _VALID_FRAC_RE.match(token)
    if not match:
        return None
    numerator, denominator = int(match.group(1)), int(match.group(2))
    if denominator == 0:
        return None
    return Fraction(numerator, denominator)


def _parse_simple_quantity(token: str) -> Fraction | None:
    if len(token) > _MAX_NUMBER_STR_LEN:
        return None
    if "/" in token:
        return _parse_fraction_token(token)
    if not _VALID_INT_OR_DEC_RE.match(token):
        return None
    return Fraction(token)


def _extract_quantity(text: str) -> tuple[Fraction | None, str] | None:
    """Extract a leading quantity (integer, decimal, fraction, or mixed number).

    Returns None when text does not begin with a numeric token, (None, rest) when
    the leading numeric token is malformed (e.g., '1/0', '1/2/3', '1 1/2.5'), or
    (Fraction, rest) on success.
    """
    match = _NUM_TOKEN_RE.match(text)
    if not match:
        return None

    first = match.group(0)
    rest = text[match.end() :]

    if first.isdigit():
        tail_match = _MIXED_FRAC_TAIL_RE.match(rest)
        if tail_match and "/" in tail_match.group(2):
            frac_token = tail_match.group(2)
            new_rest = rest[tail_match.end() :]
            if len(first) > _MAX_NUMBER_STR_LEN:
                return None, new_rest
            frac_val = _parse_fraction_token(frac_token)
            if frac_val is None:
                return None, new_rest
            return Fraction(int(first)) + frac_val, new_rest

    return _parse_simple_quantity(first), rest


def _terminating_decimal_places(
    denominator: int, max_places: int = _MAX_EXACT_DECIMAL_PLACES
) -> int | None:
    twos = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
        if twos > max_places:
            return None
    fives = 0
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
        if fives > max_places:
            return None
    if denominator != 1:
        return None
    return max(twos, fives)


def _format_quantity(value: Fraction) -> str:
    """Format a non-negative Fraction as fixed-point decimal without trailing zeros.

    Integers and terminating decimals up to 12 fractional digits are rendered
    exactly; non-terminating or higher-precision fractions use arbitrary-precision
    integer half-up rounding to 4 decimal places.
    """
    if value.denominator == 1:
        return str(value.numerator)

    places = _terminating_decimal_places(value.denominator)
    if places is not None:
        scale = 10**places
        scaled_int = value.numerator * (scale // value.denominator)
        quot, rem = divmod(scaled_int, scale)
        if rem == 0:
            return str(quot)
        frac_str = f"{rem:0{places}d}".rstrip("0")
        return f"{quot}.{frac_str}"

    scale = 10**_ROUNDED_DECIMAL_PLACES
    quot, rem = divmod(value.numerator * scale, value.denominator)
    if rem * 2 >= value.denominator:
        quot += 1
    whole, frac = divmod(quot, scale)
    if frac == 0:
        return str(whole)
    return f"{whole}.{frac:0{_ROUNDED_DECIMAL_PLACES}d}".rstrip("0")


def _scale_ingredient(ingredient: str, factor: Fraction) -> str:
    """Scale a leading quantity or numeric range (e.g., '1-2 cups', '1–2 cups').

    Hyphenated units such as '2-inch ginger' scale only the leading quantity,
    while malformed numeric prefixes are returned unchanged.
    """
    ws_match = _LEADING_WS_RE.match(ingredient)
    prefix = ws_match.group(0) if ws_match else ""
    body = ingredient[len(prefix) :]

    first_parsed = _extract_quantity(body)
    if first_parsed is None:
        return ingredient
    qty1, rest = first_parsed
    if qty1 is None:
        return ingredient

    sep_match = _RANGE_SEP_RE.match(rest)
    if sep_match:
        sep = sep_match.group(1)
        after_sep = rest[sep_match.end() :]
        second_parsed = _extract_quantity(after_sep)
        if second_parsed is None:
            return ingredient
        qty2, tail = second_parsed
        if qty2 is None or _RANGE_SEP_RE.match(tail):
            return ingredient
        return (
            f"{prefix}{_format_quantity(qty1 * factor)}"
            f"{sep}{_format_quantity(qty2 * factor)}{tail}"
        )

    return f"{prefix}{_format_quantity(qty1 * factor)}{rest}"


@app.get("/recipes/{recipe_id}/scaled", response_model=RecipeOut)
def get_scaled_recipe(recipe_id: int, factor: str | None = None) -> RecipeOut:
    """Return a recipe with leading ingredient quantities scaled by factor."""
    scale_factor = _parse_factor(factor)
    recipe = get_recipe(recipe_id)
    return RecipeOut(
        **{
            **recipe,
            "ingredients": [_scale_ingredient(item, scale_factor) for item in recipe["ingredients"]],
        }
    )


def _parse_recipe_ids(ids: str | None) -> list[int]:
    if ids is None or not ids.strip():
        raise HTTPException(
            status_code=400,
            detail="ids query parameter is required and must be a comma-separated list of integers",
        )
    parsed: list[int] = []
    seen: set[int] = set()
    for part in ids.split(","):
        token = part.strip()
        if not token:
            raise HTTPException(
                status_code=400,
                detail="ids must be a comma-separated list of integers without empty values",
            )
        try:
            rid = int(token)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"invalid recipe id: {token!r}",
            )
        if rid not in seen:
            seen.add(rid)
            parsed.append(rid)
    return parsed


@app.get("/shopping-list")
def get_shopping_list(ids: str | None = None):
    recipe_ids = _parse_recipe_ids(ids)
    placeholders = ",".join("?" for _ in recipe_ids)
    with closing(get_db()) as conn:
        rows = conn.execute(
            f"SELECT id, ingredients FROM recipes WHERE id IN ({placeholders})",
            recipe_ids,
        ).fetchall()

    recipes_by_id = {row["id"]: json.loads(row["ingredients"]) for row in rows}
    missing = [rid for rid in recipe_ids if rid not in recipes_by_id]
    if missing:
        missing_str = ", ".join(str(rid) for rid in missing)
        raise HTTPException(status_code=404, detail=f"unknown recipe id(s): {missing_str}")

    ingredients: list[str] = []
    seen_ingredients: set[str] = set()
    for rid in recipe_ids:
        for raw_item in recipes_by_id[rid]:
            cleaned = raw_item.strip()
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key not in seen_ingredients:
                seen_ingredients.add(key)
                ingredients.append(cleaned)

    return {"recipe_ids": recipe_ids, "ingredients": ingredients}
