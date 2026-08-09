from fastapi import APIRouter, HTTPException

router = APIRouter()

ITEMS = [
    {"id": 1, "name": "FastAPI", "description": "A modern Python web framework"},
    {"id": 2, "name": "Vercel", "description": "A platform for deploying web apps"},
]


@router.get("/")
def list_items() -> list[dict[str, int | str]]:
    return ITEMS


@router.get("/{item_id}")
def get_item(item_id: int) -> dict[str, int | str]:
    item = next((item for item in ITEMS if item["id"] == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item
