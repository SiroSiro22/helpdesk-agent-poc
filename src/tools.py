import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ORDERS_FILE = DATA_DIR / "orders.json"
INVENTORY_FILE = DATA_DIR / "inventory.json"


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _norm_text(text: str) -> str:
    text = text.strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _norm_phone(phone: str) -> str:
    digits = re.sub(r"[\s.\-()]", "", phone.strip())
    if digits.startswith("+84"):
        digits = "0" + digits[3:]
    elif digits.startswith("84") and len(digits) in (11, 12):
        digits = "0" + digits[2:]
    return digits


class LookupOrderInput(BaseModel):
    order_id: str | None = Field(default=None, description="Mã đơn hàng (vd: DH-2026-001)")
    phone: str | None = Field(default=None, description="Số điện thoại đặt hàng (vd: 0901234567)")


class LookupInventoryInput(BaseModel):
    query: str = Field(..., min_length=1, description="Mã SKU hoặc tên sản phẩm cần kiểm tra tồn kho")


def lookup_order(order_id: str | None = None, phone: str | None = None) -> dict[str, Any]:
    oid = order_id.strip().upper() if order_id and order_id.strip() else None
    p = _norm_phone(phone) if phone and phone.strip() else None

    if not oid and not p:
        return {
            "found": False,
            "count": 0,
            "orders": [],
            "message": "Cần cung cấp ít nhất mã đơn hàng (order_id) hoặc số điện thoại (phone).",
        }

    orders = _load_json(ORDERS_FILE)
    matched: list[dict[str, Any]] = []
    for order in orders:
        id_ok = oid is not None and order["order_id"].upper() == oid
        phone_ok = p is not None and _norm_phone(order["phone"]) == p
        if oid and p:
            if id_ok and phone_ok:
                matched.append(order)
        elif id_ok or phone_ok:
            matched.append(order)

    if not matched:
        return {
            "found": False,
            "count": 0,
            "orders": [],
            "message": f"Không tìm thấy đơn hàng với order_id={oid}, phone={p}.",
        }

    return {
        "found": True,
        "count": len(matched),
        "orders": matched,
        "message": f"Tìm thấy {len(matched)} đơn hàng.",
    }


def lookup_inventory(query: str) -> dict[str, Any]:
    q = query.strip()
    if not q:
        return {"found": False, "count": 0, "items": [], "message": "Từ khoá tìm kiếm trống."}

    inventory = _load_json(INVENTORY_FILE)
    norm_q = _norm_text(q)
    tokens = norm_q.split()

    matched: list[dict[str, Any]] = []
    for item in inventory:
        sku = _norm_text(item["sku"])
        haystack = f"{sku} {_norm_text(item['product_name'])} {_norm_text(item['category'])}"
        if norm_q == sku or norm_q in haystack or all(t in haystack for t in tokens):
            matched.append(item)

    if not matched:
        return {
            "found": False,
            "count": 0,
            "items": [],
            "message": f"Không tìm thấy sản phẩm khớp với '{q}'.",
        }

    return {
        "found": True,
        "count": len(matched),
        "items": matched,
        "message": f"Tìm thấy {len(matched)} sản phẩm.",
    }


TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": "Tra trạng thái, mã vận đơn và ngày giao dự kiến của đơn hàng theo order_id hoặc phone.",
            "parameters": LookupOrderInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_inventory",
            "description": "Kiểm tra số lượng tồn kho, giá bán và kho còn hàng theo mã SKU hoặc tên sản phẩm.",
            "parameters": LookupInventoryInput.model_json_schema(),
        },
    },
]

TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "lookup_order": lookup_order,
    "lookup_inventory": lookup_inventory,
}


def execute_tool(tool_name: str, arguments: dict[str, Any] | str) -> str:
    if tool_name not in TOOL_HANDLERS:
        return json.dumps({"error": f"Tool không tồn tại: {tool_name}"}, ensure_ascii=False)

    parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
    if tool_name == "lookup_order":
        data = LookupOrderInput.model_validate(parsed)
        res = lookup_order(order_id=data.order_id, phone=data.phone)
    else:
        data = LookupInventoryInput.model_validate(parsed)
        res = lookup_inventory(query=data.query)
    return json.dumps(res, ensure_ascii=False)
