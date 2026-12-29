from draive.postgres import PostgresConnection, PostgresConversationMemory


async def migration(connection: PostgresConnection) -> None:
    # conversation memory brings its own schema - no application tables are needed
    await PostgresConversationMemory.migrate()
