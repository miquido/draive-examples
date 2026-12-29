from asyncio import run

from draive import ctx, getenv_bool, setup_logging
from draive.postgres import Postgres, PostgresConnectionPool


async def migrate_databases() -> None:
    async with ctx.scope("migrations", disposables=(PostgresConnectionPool(),)):
        ctx.log_info("Running postgres migrations...")
        # applied once, under a lock, and recorded in the database
        await Postgres.execute_migrations(f"{__package__}.postgres")
        ctx.log_info("...postgres migrations completed")


def main() -> None:
    # given explicitly, the default is read before `.env` is loaded
    setup_logging("migrations", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
    run(migrate_databases())


main()
