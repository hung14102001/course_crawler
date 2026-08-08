"""Storage for the materialized medallion layers (Silver/Gold)."""


class LayerStorage:
    """One MongoDB collection holding the whole of one layer, replaced atomically."""

    def __init__(self, db, collection_name: str):
        self.coll = db[collection_name]

    def replace_all(self, records: list):
        self.coll.delete_many({})
        if records:
            self.coll.insert_many(records)

    def fetch_all(self) -> list:
        return list(self.coll.find({}, {"_id": 0}))
