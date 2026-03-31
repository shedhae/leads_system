import chromadb
from chromadb.types import Collection
from config.config import settings


class VectorStore:
    """
    Manages vector storage and retrieval using ChromaDB.
    """

    def __init__(self):
        """
        Initializes the ChromaDB client and gets or creates the collection.
        """
        try:
            self.client = chromadb.PersistentClient(path=settings.CHROMA_DB_PATH)
            self.collection: Collection = self.client.get_or_create_collection("lead_patterns")
            print("✅ ChromaDB initialized")
        except Exception as e:
            print(f"❌ Error initializing ChromaDB: {e}")
            self.client = None
            self.collection = None

    def add_lead_profile(self, lead_id: str, document: str, metadata: dict):
        """
        Adds a lead's profile document to the collection.
        """
        if not self.collection:
            return
        
        doc_id = f"profile_{lead_id}"
        self.collection.add(
            ids=[doc_id],
            documents=[document],
            metadatas=[metadata]
        )
        print(f"✅ Lead profile stored: {lead_id}")

    

    def find_similar_leads(self, query: str, n_results: int = 3) -> dict:
        """
        Finds similar lead profiles based on a query string.
        """
        if not self.collection:
            return {}
            
        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
                where={"type": "profile"} # Assuming profiles have a type metadata
            )
            return results
        except Exception as e:
            print(f"❌ Error querying similar leads: {e}")
            return {}

    def find_best_patterns(self, query: str, n_results: int = 3) -> dict:
        """
        Finds the best engagement patterns based on a query, filtered for positive sentiment.
        """
        if not self.collection:
            return {}
            
        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
                where={"sentiment": "POSITIF"}
            )
            return results
        except Exception as e:
            print(f"❌ Error querying best patterns: {e}")
            return {}

    def count(self) -> int:
        """
        Returns the total number of documents in the collection.
        """
        if not self.collection:
            return 0
        return self.collection.count()

    def is_empty(self) -> bool:
        """
        Returns True if the collection has no documents.
        """
        return self.count() == 0


# --- Singleton Instance ---
vector_store = VectorStore()


# --- Main Execution ---
if __name__ == "__main__":
    if vector_store.client:
        print(f"Total vectors: {vector_store.count()}")
        print(f"Is empty: {vector_store.is_empty()}")
        
        # Example usage (optional)
        if vector_store.is_empty():
            print("Adding sample data...")
            vector_store.add_lead_profile("lead123", "Loves python and AI.", {"type": "profile"})
            vector_store.add_successful_pattern("lead456", "Sent a technical article about vector databases.", {"sentiment": "POSITIF"})
            print(f"New total vectors: {vector_store.count()}")

        print("✅ VectorStore working !")
    else:
        print("Could not run tests as VectorStore initialization failed.")
