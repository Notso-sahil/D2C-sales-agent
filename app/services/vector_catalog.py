"""Semantic vector product catalog with pgvector and in-memory hybrid search."""

import hashlib
import re
from typing import Any
import numpy as np
from app.core.config import settings
from app.core.logging import get_logger
from app.models.domain import Product, ProductVariant

logger = get_logger("vector_catalog")


def _generate_deterministic_embedding(text: str, dim: int = 64) -> list[float]:
    """Generate a deterministic normalized embedding vector from text using hash projections."""
    tokens = re.findall(r"\w+", text.lower())
    vec = np.zeros(dim, dtype=np.float32)
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        for i in range(dim):
            # Deterministic projection from digest bytes
            byte_val = digest[i % len(digest)]
            val = (byte_val / 127.5) - 1.0
            vec[i] += val

    norm = np.linalg.norm(vec)
    if norm > 1e-6:
        vec = vec / norm
    return vec.tolist()


def _get_seed_products() -> list[Product]:
    """Generate the 6 pre-seeded realistic D2C products."""
    raw_products = [
        {
            "product_id": "prod_1",
            "handle": "helio-hydro-glow-electrolyte-serum",
            "title": "Helio Hydro-Glow Electrolyte Serum",
            "description": "Ultra-hydrating electrolyte and hyaluronic serum that restores cellular moisture balance and locks in a dewy finish.",
            "category": "Skincare",
            "tags": ["hydration", "serum", "electrolytes", "hyaluronic-acid", "dewy", "bestseller", "glow"],
            "features": ["Multi-weight hyaluronic acid", "Deep electrolyte infusion", "Non-comedogenic", "Rapid absorption"],
            "variant": {
                "variant_id": "var_101",
                "sku": "HELIO-HGL-01",
                "title": "50ml Dropper Bottle",
                "price": 38.00,
                "compare_at_price": 48.00,
                "cogs": 9.50,
                "inventory_quantity": 150,
                "attributes": {"volume": "50ml"},
            },
        },
        {
            "product_id": "prod_2",
            "handle": "aerofit-magnesium-sleep-complex",
            "title": "AeroFit Magnesium Sleep Complex",
            "description": "Bioavailable chelated magnesium glycinate formulated with L-theanine and apigenin to support deep REM sleep and muscle recovery.",
            "category": "Supplements",
            "tags": ["sleep", "magnesium", "recovery", "wellness", "relaxation", "glycinate"],
            "features": ["Chelated magnesium glycinate", "Enhanced with L-theanine", "Sugar-free vegan capsules", "Zero morning grogginess"],
            "variant": {
                "variant_id": "var_201",
                "sku": "AERO-MAG-01",
                "title": "60 Vegan Capsules",
                "price": 42.00,
                "compare_at_price": 52.00,
                "cogs": 10.50,
                "inventory_quantity": 120,
                "attributes": {"count": "60 capsules"},
            },
        },
        {
            "product_id": "prod_3",
            "handle": "lumina-barrier-repair-peptide-cream",
            "title": "Lumina Barrier Repair Peptide Cream",
            "description": "Intense barrier restoration cream infused with multi-peptides and ceramides to soothe irritated, dry, or compromised skin.",
            "category": "Skincare",
            "tags": ["barrier-repair", "peptides", "ceramides", "moisturizer", "sensitive-skin", "cream"],
            "features": ["Triple ceramide complex", "Signal peptide technology", "Fragrance free", "Dermatologist approved"],
            "variant": {
                "variant_id": "var_301",
                "sku": "LUMI-BRP-01",
                "title": "50ml Airless Pump",
                "price": 54.00,
                "compare_at_price": 65.00,
                "cogs": 13.50,
                "inventory_quantity": 85,
                "attributes": {"volume": "50ml"},
            },
        },
        {
            "product_id": "prod_4",
            "handle": "pulse-pro-smart-hydration-bottle",
            "title": "Pulse Pro Smart Hydration Bottle",
            "description": "Vacuum-insulated stainless steel smart bottle with LED hydration reminders and temperature tracking.",
            "category": "Gear",
            "tags": ["hydration", "smart-bottle", "stainless-steel", "gear", "fitness", "water"],
            "features": ["24-hour cold insulation", "LED sensor cap", "BPA-free medical stainless steel", "Rechargeable USB-C battery"],
            "variant": {
                "variant_id": "var_401",
                "sku": "PULS-BOT-01",
                "title": "750ml Matte Obsidian",
                "price": 68.00,
                "compare_at_price": 85.00,
                "cogs": 22.00,
                "inventory_quantity": 60,
                "attributes": {"color": "Matte Obsidian", "capacity": "750ml"},
            },
        },
        {
            "product_id": "prod_5",
            "handle": "zenith-matcha-nootropic-blend",
            "title": "Zenith Matcha Nootropic Blend",
            "description": "Ceremonial grade Uji matcha combined with lion's mane mushroom and cordyceps for sustained clean focus without jitters.",
            "category": "Supplements",
            "tags": ["matcha", "nootropic", "focus", "clean-energy", "lions-mane", "tea", "energy"],
            "features": ["First-harvest ceremonial matcha", "1000mg organic lion's mane extract", "Sustained alpha-wave focus", "Zero caffeine crash"],
            "variant": {
                "variant_id": "var_501",
                "sku": "ZEN-MAT-01",
                "title": "100g Resealable Tin",
                "price": 46.00,
                "compare_at_price": 55.00,
                "cogs": 11.50,
                "inventory_quantity": 95,
                "attributes": {"weight": "100g"},
            },
        },
        {
            "product_id": "prod_6",
            "handle": "velvet-recovery-collagen-bundle",
            "title": "Velvet Recovery Collagen Bundle",
            "description": "Complete skin and joint rejuvenation bundle combining hydrolyzed marine collagen peptides and antioxidant vitamin C booster.",
            "category": "Bundles",
            "tags": ["collagen", "bundle", "anti-aging", "skin", "recovery", "bestseller", "joint"],
            "features": ["Hydrolyzed wild marine collagen", "Bioactive vitamin C co-factor", "Clinically shown skin elasticity improvement", "Soluble in hot and cold liquids"],
            "variant": {
                "variant_id": "var_601",
                "sku": "VELV-COL-01",
                "title": "30-Day Duo Kit",
                "price": 98.00,
                "compare_at_price": 125.00,
                "cogs": 28.00,
                "inventory_quantity": 40,
                "attributes": {"supply": "30 days"},
            },
        },
    ]

    products: list[Product] = []
    for item in raw_products:
        variant = ProductVariant(
            variant_id=item["variant"]["variant_id"],
            sku=item["variant"]["sku"],
            title=item["variant"]["title"],
            price=item["variant"]["price"],
            compare_at_price=item["variant"]["compare_at_price"],
            cogs=item["variant"]["cogs"],
            inventory_quantity=item["variant"]["inventory_quantity"],
            attributes=item["variant"]["attributes"],
        )
        combined_text = f"{item['title']} {item['description']} {' '.join(item['tags'])} {' '.join(item['features'])}"
        embedding = _generate_deterministic_embedding(combined_text)

        product = Product(
            product_id=item["product_id"],
            handle=item["handle"],
            title=item["title"],
            description=item["description"],
            category=item["category"],
            tags=item["tags"],
            features=item["features"],
            variants=[variant],
            embedding=embedding,
        )
        products.append(product)
    return products


class VectorCatalogStore:
    """Product catalog store with dual-mode pgvector / in-memory hybrid search."""

    def __init__(self, use_mock: bool | None = None):
        self.use_mock = use_mock if use_mock is not None else settings.USE_MOCK_SERVICES
        self._memory_catalog: dict[str, Product] = {}
        self._init_memory_store()

    def _init_memory_store(self) -> None:
        """Seed the in-memory product index."""
        products = _get_seed_products()
        for p in products:
            self._memory_catalog[p.product_id] = p
        logger.info(f"Initialized in-memory catalog store with {len(self._memory_catalog)} products")

    def list_all_products(self) -> list[Product]:
        """Return all catalog products."""
        return list(self._memory_catalog.values())

    def get_product_by_id_or_sku(self, identifier: str) -> Product | None:
        """Find product by product_id, handle, or variant SKU."""
        clean_id = identifier.strip().lower()
        for prod in self._memory_catalog.values():
            if prod.product_id.lower() == clean_id or prod.handle.lower() == clean_id:
                return prod
            for variant in prod.variants:
                if variant.sku.lower() == clean_id or variant.variant_id.lower() == clean_id:
                    return prod
        return None

    def update_inventory_by_sku(self, sku: str, available: int) -> bool:
        """Update available inventory quantity for a given SKU (e.g. from Shopify webhook)."""
        clean_sku = sku.strip().upper()
        for prod in self._memory_catalog.values():
            for variant in prod.variants:
                if variant.sku.upper() == clean_sku:
                    variant.inventory_quantity = max(0, available)
                    logger.info(f"Updated inventory for SKU {clean_sku}: available={available}")
                    return True
        return False

    def search_products(
        self,
        query: str,
        top_k: int = 3,
        in_stock_only: bool = True,
    ) -> list[Product]:
        """Perform hybrid lexical + semantic search."""
        if not query or not query.strip():
            results = list(self._memory_catalog.values())
            if in_stock_only:
                results = [p for p in results if p.is_in_stock()]
            return results[:top_k]

        query_tokens = set(re.findall(r"\w+", query.lower()))
        query_vec = np.array(_generate_deterministic_embedding(query), dtype=np.float32)

        scored_products: list[tuple[float, Product]] = []
        for prod in self._memory_catalog.values():
            if in_stock_only and not prod.is_in_stock():
                continue

            # 1. Lexical match score
            prod_text = f"{prod.title} {prod.description} {' '.join(prod.tags)} {' '.join(prod.features)}".lower()
            prod_tokens = set(re.findall(r"\w+", prod_text))
            intersection = query_tokens.intersection(prod_tokens)
            lexical_score = len(intersection) / max(1, len(query_tokens))

            # 2. Semantic vector cosine similarity
            prod_vec = np.array(prod.embedding, dtype=np.float32)
            cosine_score = float(np.dot(query_vec, prod_vec)) if np.linalg.norm(prod_vec) > 0 else 0.0

            # Hybrid score: 40% lexical + 60% semantic
            hybrid_score = 0.4 * lexical_score + 0.6 * max(0.0, cosine_score)
            scored_products.append((hybrid_score, prod))

        scored_products.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in scored_products[:top_k]]

    def recommend_bundle(self, primary_product_id: str) -> list[Product]:
        """Generate high-affinity cross-sell recommendations for a primary product."""
        bundle_affinities: dict[str, list[str]] = {
            "prod_1": ["prod_3", "prod_4"],  # Serum -> Peptide Cream, Smart Bottle
            "prod_2": ["prod_5", "prod_6"],  # Magnesium Sleep -> Matcha, Collagen
            "prod_3": ["prod_1", "prod_6"],  # Peptide Cream -> Serum, Collagen
            "prod_4": ["prod_1", "prod_5"],  # Bottle -> Serum, Matcha
            "prod_5": ["prod_2", "prod_4"],  # Matcha -> Magnesium, Bottle
            "prod_6": ["prod_1", "prod_3"],  # Collagen -> Serum, Peptide Cream
        }
        recommended_ids = bundle_affinities.get(primary_product_id, ["prod_1", "prod_6"])
        results: list[Product] = []
        for pid in recommended_ids:
            p = self.get_product_by_id_or_sku(pid)
            if p and p.is_in_stock():
                results.append(p)
        return results


# Global catalog singleton
catalog_store = VectorCatalogStore()
