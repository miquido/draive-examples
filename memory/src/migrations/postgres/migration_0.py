from draive.postgres import PostgresAgentMemory, PostgresConnection


async def migration(connection: PostgresConnection) -> None:
    # agent memory brings its own schema - no application tables are needed
    await PostgresAgentMemory.migrate()
