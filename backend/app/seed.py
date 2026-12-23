from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from .catalogue import load_catalogue, normalize_allergens, public_restaurant
from .database import engine
from .models import Dish, Restaurant


def seed():
    restaurants, dishes, _ = load_catalogue()
    rows = {
        Restaurant: [public_restaurant(r) for r in restaurants],
        Dish: [dict(d, allergens=normalize_allergens(d["allergens"])) for d in dishes],
    }
    with engine().begin() as db:
        for model, values in rows.items():
            statement = insert(model)
            changes = {c.name: statement.excluded[c.name] for c in model.__table__.columns
                       if not c.primary_key}
            db.execute(statement.on_conflict_do_update(index_elements=["id"], set_=changes), values)
            count = db.scalar(select(func.count()).select_from(model))
            if count != len(values):
                raise RuntimeError(f"Unexpected {model.__tablename__} count. Rolling back import.")
    print("Catalogue committed: 120 restaurants and 3000 dishes")


if __name__ == "__main__":
    seed()
