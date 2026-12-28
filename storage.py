import os
from functools import lru_cache


class NotFound(Exception):
    pass


class MemoryStore:
    """For laptop testing only. Data disappears when the app stops."""

    def __init__(self):
        self.items = {}

    def list(self, user):
        return [dict(v) for (owner, _), v in self.items.items() if owner == user]

    def get(self, user, expense_id):
        if (user, expense_id) not in self.items:
            raise NotFound()
        return dict(self.items[(user, expense_id)])

    def create(self, item):
        self.items[(item["userId"], item["id"])] = dict(item)

    replace = create

    def delete(self, user, expense_id):
        if self.items.pop((user, expense_id), None) is None:
            raise NotFound()


class CosmosStore:
    def __init__(self):
        from azure.cosmos import CosmosClient

        connection = os.getenv("COSMOS_CONNECTION_STRING")
        if connection:
            client = CosmosClient.from_connection_string(connection)
        else:
            # Passwordless login using the Function App's managed identity
            from azure.identity import DefaultAzureCredential
            client = CosmosClient(os.environ["COSMOS_ENDPOINT"], DefaultAzureCredential())

        database = client.get_database_client(os.getenv("COSMOS_DATABASE", "expensedb"))
        self.container = database.get_container_client(os.getenv("COSMOS_CONTAINER", "expenses"))

    def list(self, user):
        return [self._clean(i) for i in self.container.query_items(
            query="SELECT * FROM c", partition_key=user)]

    def get(self, user, expense_id):
        from azure.cosmos.exceptions import CosmosResourceNotFoundError
        try:
            return self._clean(self.container.read_item(expense_id, partition_key=user))
        except CosmosResourceNotFoundError:
            raise NotFound()

    def create(self, item):
        self.container.create_item(item)

    def replace(self, item):
        self.container.replace_item(item["id"], item)

    def delete(self, user, expense_id):
        from azure.cosmos.exceptions import CosmosResourceNotFoundError
        try:
            self.container.delete_item(expense_id, partition_key=user)
        except CosmosResourceNotFoundError:
            raise NotFound()

    @staticmethod
    def _clean(item):
        # Remove Cosmos DB's internal fields, which start with "_"
        return {k: v for k, v in item.items() if not k.startswith("_")}


@lru_cache(maxsize=1)
def get_store():
    if os.getenv("STORAGE") == "memory":
        return MemoryStore()
    return CosmosStore()
