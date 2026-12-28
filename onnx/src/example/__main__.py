from asyncio import run

from draive import TextEmbedding, ctx, getenv_bool, setup_logging

from integrations.onnx import onnx_embedding


async def embed() -> None:
    async with ctx.scope(
        "embedding",
        disposables=(onnx_embedding("./models/embedding/model.onnx"),),
    ):
        # nothing here knows about onnx - any other provider of `TextEmbedding` would do as well
        embedded = await TextEmbedding.embed_many(
            (
                "Lorem ipsum dolor sit amet",
                "More things to embed",
                "Using locally running model",
            )
        )

        print(embedded)


# given explicitly, the default is read before `.env` is loaded
setup_logging("embedding", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
run(embed())
