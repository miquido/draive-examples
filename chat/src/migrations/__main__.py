from asyncio import run

from draive import ctx, setup_logging
from draive.postgres import Postgres, PostgresConnectionPool, PostgresConversationMemory


async def migrate_databases() -> None:
    async with ctx.scope("migrations", disposables=(PostgresConnectionPool(),)):
        ctx.log_warning("Running postgres migrations...")
        # conversation memory brings its own schema - no application tables are needed
        async with Postgres.acquire_connection() as connection:
            with ctx.updating(connection):
                await PostgresConversationMemory.migrate()

        ctx.log_info("...postgres migrations completed")


def main() -> None:
    setup_logging("migrations")
    run(migrate_databases())


main()
