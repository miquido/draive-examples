from draive.openai import OpenAIResponsesConfig
from draive.postgres import PostgresConfigurationRepository, PostgresConnection


async def migration(connection: PostgresConnection) -> None:
    # the model defined initially was retired by OpenAI, databases which still use it need another
    # one. A model chosen by anyone else stays as it is
    repository = PostgresConfigurationRepository.prepare()
    config: OpenAIResponsesConfig | None = await repository.load(
        OpenAIResponsesConfig,
        identifier="conversation-response",
    )
    if config is not None and config.model == "gpt-5-mini":
        await repository.define(
            "conversation-response",
            config.updating(model="gpt-6.1-terra"),
        )
