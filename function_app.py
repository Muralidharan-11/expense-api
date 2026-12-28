import json
import logging
import math
import os
import uuid
from datetime import date, datetime, timezone

import azure.functions as func

from storage import NotFound, get_store

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)


def reply(body, status=200):
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json")


def current_user(req):
    # Trust this header only when Azure built-in authentication is switched on,
    # because Azure then sets it. Otherwise a caller could fake it.
    if os.getenv("AUTH_ENABLED", "false").lower() == "true":
        return req.headers.get("X-MS-CLIENT-PRINCIPAL-ID")
    return "demo-user"


def read_expense(req):
    try:
        data = req.get_json()
    except ValueError:
        raise ValueError("Body must be valid JSON")
    if not isinstance(data, dict):
        raise ValueError("Body must be a JSON object")

    amount = data.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) \
            or not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be a number greater than 0")

    category = data.get("category")
    if not isinstance(category, str) or not category.strip():
        raise ValueError("category is required")

    day = data.get("date", date.today().isoformat())
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        raise ValueError("date must look like 2026-12-27")

    note = data.get("note", "")
    if not isinstance(note, str):
        raise ValueError("note must be text")

    return {"amount": round(amount, 2), "category": category.strip(), "date": day, "note": note}


@app.route(route="health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    return reply({"status": "ok"})


@app.route(route="expenses", methods=["GET", "POST"])
def expenses(req: func.HttpRequest) -> func.HttpResponse:
    user = current_user(req)
    if not user:
        return reply({"error": "Login required"}, 401)

    if req.method == "GET":
        return reply(get_store().list(user))

    try:
        expense = read_expense(req)
    except ValueError as error:
        return reply({"error": str(error)}, 400)

    expense.update(id=str(uuid.uuid4()), userId=user,
                   createdAt=datetime.now(timezone.utc).isoformat())
    get_store().create(expense)
    logging.info("Created expense %s", expense["id"])
    return reply(expense, 201)


@app.route(route="expenses/{expense_id}", methods=["GET", "PUT", "DELETE"])
def expense_by_id(req: func.HttpRequest) -> func.HttpResponse:
    user = current_user(req)
    if not user:
        return reply({"error": "Login required"}, 401)
    expense_id = req.route_params["expense_id"]
    store = get_store()

    try:
        if req.method == "DELETE":
            store.delete(user, expense_id)
            return func.HttpResponse(status_code=204)

        current = store.get(user, expense_id)
        if req.method == "PUT":
            try:
                changes = read_expense(req)
            except ValueError as error:
                return reply({"error": str(error)}, 400)
            current.update(changes)
            store.replace(current)
        return reply(current)
    except NotFound:
        return reply({"error": "Expense not found"}, 404)
