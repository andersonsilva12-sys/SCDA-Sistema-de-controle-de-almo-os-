"""Conexão centralizada com MongoDB."""

import os
from functools import lru_cache

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.database import Database

load_dotenv()


@lru_cache(maxsize=1)
def get_database() -> Database:
    """Retorna a instância compartilhada do banco MongoDB."""
    uri = os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    database_name = os.getenv("MONGO_DATABASE", "controle_almocos")
    client = MongoClient(uri, serverSelectionTimeoutMS=4000)
    return client[database_name]
