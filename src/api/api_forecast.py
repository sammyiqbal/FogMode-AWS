"""AWS Lambda handler: GET /forecast, GET /stations, GET /health (API Gateway HTTP API)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key


def _decimal_default(obj: Any):
    if isinstance(obj, Decimal):
        f = float(obj)
        return int(f) if f.is_integer() else f
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _response(status: int, body: dict[str, Any], cors_origin: str = "*") -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": cors_origin,
            "Access-Control-Allow-Methods": "GET,OPTIONS",
        },
        "body": json.dumps(body, default=_decimal_default),
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    region = os.environ.get("AWS_REGION", "ap-south-1")
    cors_origin = os.environ.get("CORS_ORIGIN", "*")
    ddb = boto3.resource("dynamodb", region_name=region)

    path = event.get("rawPath") or event.get("path") or "/health"
    params = event.get("queryStringParameters") or {}

    if path.endswith("/health"):
        return _response(200, {"status": "ok", "ts_utc": datetime.now(timezone.utc).isoformat()}, cors_origin)

    if path.endswith("/stations"):
        table = ddb.Table(os.environ.get("STATIONS_TABLE", "caw_stations"))
        items = table.scan().get("Items", [])
        return _response(200, {"stations": items}, cors_origin)

    if path.endswith("/forecast"):
        ground_id = str(params.get("ground", "A")).upper()
        try:
            hours = int(params.get("hours", 2))
            if hours not in (1, 2, 3):
                hours = 2
        except ValueError:
            hours = 2

        rec_table = ddb.Table(os.environ.get("RECOMMENDATIONS_TABLE", "caw_recommendations"))
        resp = rec_table.query(
            KeyConditionExpression=Key("ground_id").eq(ground_id),
            ScanIndexForward=False,
            Limit=1,
        )
        items = resp.get("Items", [])
        if not items:
            return _response(
                404,
                {"error": f"No recommendations available yet for ground {ground_id}"},
                cors_origin,
            )
        rec = items[0]
        # Attach requested slot duration metadata
        rec["requested_hours"] = hours
        return _response(200, rec, cors_origin)

    return _response(404, {"error": f"Unknown route: {path}"}, cors_origin)
