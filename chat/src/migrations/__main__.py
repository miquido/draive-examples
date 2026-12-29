from asyncio import run

from draive import ctx, getenv_bool, setup_logging
from draive.postgres import Postgres, PostgresConnectionPool, PostgresConversationMemory


async def migrate_databases() -> None:
    async with ctx.scope("migrations", disposables=(PostgresConnectionPool(),)):
        ctx.log_info("Running postgres migrations...")
        # conversation memory brings its own schema - no application tables are needed
        # and it is safe to run again. Use `Postgres.execute_migrations` for tables of your own
        async with Postgres.acquire_connection() as connection:
            with ctx.updating(connection):
                await PostgresConversationMemory.migrate()

        ctx.log_info("...postgres migrations completed")


def main() -> None:
    # given explicitly, the default is read before `.env` is loaded
    setup_logging("migrations", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
    run(migrate_databases())


main()
