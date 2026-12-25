from app.domain.models import Preferences, Restaurant


def make_restaurant(**overrides) -> Restaurant:
    base = {
        "id": 1,
        "name": "Cafe Roma",
        "city": "bengaluru",
        "cuisine": "italian",
        "cuisine_label": "Italian",
        "price_tier": 2,
        "budget_band": "medium",
        "cost_label": "Medium (tier 2)",
        "rating": 4.4,
        "restaurant_type": "Casual Dining",
        "online_order": True,
        "is_chain": False,
        "avg_delivery_minutes": 35,
        "avg_orders_per_day": 40.0,
        "sample_dishes": ["Pasta"],
        "session_count": 10,
    }
    base.update(overrides)
    if "price_tier" in overrides and "budget_band" not in overrides:
        bands = {1: "low", 2: "medium", 3: "high"}
        labels = {1: "Low (tier 1)", 2: "Medium (tier 2)", 3: "High (tier 3)"}
        base["budget_band"] = bands[base["price_tier"]]
        base["cost_label"] = labels[base["price_tier"]]
    if "cuisine" in overrides and "cuisine_label" not in overrides:
        base["cuisine_label"] = " ".join(part.capitalize() for part in str(base["cuisine"]).split("_"))
    return Restaurant(**base)


def tiny_catalog() -> list[Restaurant]:
    return [
        make_restaurant(id=1, name="Gino", city="bengaluru", cuisine="italian", price_tier=2, rating=4.6, avg_delivery_minutes=40, avg_orders_per_day=80),
        make_restaurant(id=2, name="Slice", city="bengaluru", cuisine="italian", price_tier=1, rating=4.2, restaurant_type="Quick Bites", avg_delivery_minutes=22, avg_orders_per_day=90, sample_dishes=["Pizza"]),
        make_restaurant(id=3, name="Dragon", city="bengaluru", cuisine="chinese", price_tier=2, rating=4.5, avg_delivery_minutes=30, avg_orders_per_day=70, sample_dishes=["Noodles"]),
        make_restaurant(id=4, name="Slow Italian", city="bengaluru", cuisine="italian", price_tier=2, rating=3.2, avg_delivery_minutes=50, avg_orders_per_day=20),
        make_restaurant(id=5, name="Delhi Italian", city="delhi", cuisine="italian", price_tier=2, rating=4.4, avg_delivery_minutes=28, avg_orders_per_day=55),
        make_restaurant(id=6, name="Fine Roma", city="bengaluru", cuisine="italian", price_tier=3, rating=4.8, restaurant_type="Fine Dining", avg_delivery_minutes=48, avg_orders_per_day=35, sample_dishes=["Risotto"]),
        make_restaurant(id=7, name="Garden Bowl", city="bengaluru", cuisine="south_indian", price_tier=2, rating=4.3, restaurant_type="Delivery", avg_delivery_minutes=18, avg_orders_per_day=60, sample_dishes=["Masala Dosa", "Idli"]),
    ]


def prefs(**overrides) -> Preferences:
    payload = {"location": "Bengaluru"}
    payload.update(overrides)
    return Preferences(**payload)
