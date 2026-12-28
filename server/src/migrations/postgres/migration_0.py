from draive import TemplateDeclaration
from draive.openai import OpenAIResponsesConfig
from draive.postgres import (
    PostgresConfigurationRepository,
    PostgresConnection,
    PostgresConversationMemory,
    PostgresTemplatesRepository,
)


async def migration(connection: PostgresConnection) -> None:
    # draive brings the schema of what it stores, tables of the application are to be created with
    # `connection.execute`. All of it uses the same connection, within a single transaction
    await PostgresConversationMemory.migrate()
    await PostgresConfigurationRepository.migrate()
    await PostgresTemplatesRepository.migrate()

    # initial contents, the conversation feature loads both by their identifiers
    await PostgresConfigurationRepository.prepare().define(
        "conversation-response",
        OpenAIResponsesConfig(model="gpt-6.1-terra"),
    )
    await PostgresTemplatesRepository.prepare().define(
        TemplateDeclaration.of(
            "conversation-response-instructions",
            description="Default conversation instructions template content",
        ),
        content="You are a helpful assistant.",
    )
