"""Catalog seed script for PostgreSQL pgvector storage."""

import asyncio
import json
import pathlib
import sys
import asyncpg
from pgvector.asyncpg import register_vector

# Ensure workspace root is in sys.path
ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.config import settings
from app.core.logging import get_logger
from app.services.vector_catalog import catalog_store

logger = get_logger("seed_catalog")


async def seed_postgres_catalog() -> None:
    """Seed PostgreSQL with the 6 D2C products and their 64-dim vector embeddings."""
    if settings.USE_MOCK_SERVICES:
        logger.info("Running in mock mode; in-memory catalog is pre-seeded with 6 products.")
        return

    logger.info(f"Connecting to database: {settings.DATABASE_URL}")
    try:
        conn = await asyncpg.connect(settings.DATABASE_URL)
        await register_vector(conn)
    except Exception as e:
        logger.warning(f"Could not connect to live PostgreSQL ({e}). Skipping live pgvector seed.")
        return

    try:
        # Create extension and schema
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                product_id TEXT PRIMARY KEY,
                handle TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                tags TEXT[] NOT NULL,
                features TEXT[] NOT NULL,
                embedding vector(64)
            );
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS product_variants (
                variant_id TEXT PRIMARY KEY,
                product_id TEXT REFERENCES products(product_id) ON DELETE CASCADE,
                sku TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                price NUMERIC(10, 2) NOT NULL,
                compare_at_price NUMERIC(10, 2),
                cogs NUMERIC(10, 2) NOT NULL,
                inventory_quantity INT NOT NULL DEFAULT 0,
                attributes JSONB DEFAULT '{}'::jsonb
            );
            """
        )

        products = catalog_store.list_all_products()
        for prod in products:
            await conn.execute(
                """
                INSERT INTO products (product_id, handle, title, description, category, tags, features, embedding)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                ON CONFLICT (product_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    description = EXCLUDED.description,
                    embedding = EXCLUDED.embedding;
                """,
                prod.product_id,
                prod.handle,
                prod.title,
                prod.description,
                prod.category,
                prod.tags,
                prod.features,
                prod.embedding,
            )

            for v in prod.variants:
                await conn.execute(
                    """
                    INSERT INTO product_variants (
                        variant_id, product_id, sku, title, price, compare_at_price, cogs, inventory_quantity, attributes
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                    ON CONFLICT (variant_id) DO UPDATE SET
                        price = EXCLUDED.price,
                        inventory_quantity = EXCLUDED.inventory_quantity;
                    """,
                    v.variant_id,
                    prod.product_id,
                    v.sku,
                    v.title,
                    v.price,
                    v.compare_at_price,
                    v.cogs,
                    v.inventory_quantity,
                    json.dumps(v.attributes),
                )

        logger.info(f"Successfully seeded {len(products)} products and variants into PostgreSQL pgvector.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(seed_postgres_catalog())
