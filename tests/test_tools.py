import json

from src.tools import execute_tool, lookup_inventory, lookup_order


def test_lookup_order_by_id():
    res = lookup_order(order_id="dh-2026-001")
    assert res["found"] is True
    assert res["count"] == 1
    assert res["orders"][0]["order_id"] == "DH-2026-001"
    assert res["orders"][0]["status"] == "in_transit"


def test_lookup_order_by_phone():
    res = lookup_order(phone="+84 901-234-567")
    assert res["found"] is True
    assert {o["order_id"] for o in res["orders"]} == {"DH-2026-001", "DH-2026-004"}


def test_lookup_order_missing():
    res = lookup_order(order_id="DH-9999-999")
    assert res["found"] is False
    assert res["count"] == 0


def test_lookup_inventory_sku_and_name():
    assert lookup_inventory("KB-K2PRO")["items"][0]["stock_qty"] == 14
    res = lookup_inventory("ban phim keychron")
    assert res["found"] is True
    assert res["items"][0]["sku"] == "KB-K2PRO"


def test_lookup_inventory_out_of_stock():
    res = lookup_inventory("Sony WH-1000XM5")
    assert res["found"] is True
    assert res["items"][0]["stock_qty"] == 0


def test_execute_tool_json():
    out = json.loads(execute_tool("lookup_inventory", '{"query": "MX Master 3S"}'))
    assert out["found"] is True
    assert out["items"][0]["sku"] == "MS-MX3S"
