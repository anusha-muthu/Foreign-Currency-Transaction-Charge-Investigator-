import asyncio
from pathlib import Path

from ingestion_pipeline.Card_pipeline import CardPolicyIngestionPipeline

CONFIG_PATH = Path(__file__).resolve().with_name("ingestion_config.yaml")


async def main():
    pipeline = CardPolicyIngestionPipeline(config_path=CONFIG_PATH)

    pipeline = (
        pipeline
        .with_loader(source_name="Card_Policy")  # must match the YAML source key
        .with_parser()
        .with_chunker()
        .with_indexer()
    )

    toolkit = await pipeline.build()
    await toolkit.process_documents_in_batches()

    print("Indexer statistics:", toolkit.indexer.stats)


if __name__ == "__main__":
    asyncio.run(main())