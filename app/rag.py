from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer
from langchain_text_splitters import RecursiveCharacterTextSplitter


# ==========================================
# PATHS
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data"

VECTORSTORE_DIR = BASE_DIR / "vectorstore"


# ==========================================
# EMBEDDING MODEL
# ==========================================

print("Loading embedding model...")

embedding_model = SentenceTransformer(
    "all-MiniLM-L6-v2"
)

print("Embedding model loaded.")


# ==========================================
# CHROMADB
# ==========================================

client = chromadb.PersistentClient(
    path=str(VECTORSTORE_DIR)
)


COLLECTION_NAME = "social_media_knowledge"


# ==========================================
# TEXT SPLITTER
# ==========================================

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=800,
    chunk_overlap=100,
    separators=[
        "\n\n",
        "\n",
        ". ",
        " ",
        ""
    ]
)


# ==========================================
# LOAD ALL DOCUMENTS
# ==========================================

def load_documents():

    documents = []

    txt_files = list(
        DATA_DIR.rglob("*.txt")
    )

    print(
        f"\nFound {len(txt_files)} text files."
    )

    for file_path in txt_files:

        try:

            text = file_path.read_text(
                encoding="utf-8"
            )

            if not text.strip():
                continue

            relative_path = file_path.relative_to(
                DATA_DIR
            )

            category = (
                relative_path.parts[0]
                if len(relative_path.parts) > 1
                else "general"
            )

            documents.append({
                "text": text,
                "source": str(relative_path),
                "category": category
            })

            print(
                f"Loaded: {relative_path}"
            )

        except Exception as e:

            print(
                f"Error loading {file_path}: {e}"
            )

    return documents


# ==========================================
# CREATE CHUNKS
# ==========================================

def create_chunks(documents):

    chunks = []

    for document in documents:

        split_texts = text_splitter.split_text(
            document["text"]
        )

        for index, chunk in enumerate(
            split_texts
        ):

            chunks.append({
                "text": chunk,
                "source": document["source"],
                "category": document["category"],
                "chunk": index
            })

    return chunks


# ==========================================
# INGEST
# ==========================================

def ingest():

    print("\n")
    print("=" * 50)
    print("SOCIAL MEDIA AI AGENT - RAG INGESTION")
    print("=" * 50)

    # --------------------------------------
    # Load documents
    # --------------------------------------

    documents = load_documents()

    if not documents:

        raise ValueError(
            "No .txt files found inside data/"
        )

    # --------------------------------------
    # Create chunks
    # --------------------------------------

    chunks = create_chunks(
        documents
    )

    print(
        f"\nCreated {len(chunks)} chunks."
    )

    # --------------------------------------
    # Reset collection
    # --------------------------------------

    try:

        client.delete_collection(
            name=COLLECTION_NAME
        )

        print(
            "Old collection deleted."
        )

    except Exception:

        pass

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME
    )

    # --------------------------------------
    # Generate embeddings
    # --------------------------------------

    texts = [
        chunk["text"]
        for chunk in chunks
    ]

    print(
        "\nCreating embeddings..."
    )

    embeddings = embedding_model.encode(
        texts,
        show_progress_bar=True
    ).tolist()

    # --------------------------------------
    # IDs
    # --------------------------------------

    ids = [
        f"chunk_{index}"
        for index in range(
            len(chunks)
        )
    ]

    # --------------------------------------
    # Metadata
    # --------------------------------------

    metadatas = [
        {
            "source": chunk["source"],
            "category": chunk["category"],
            "chunk": chunk["chunk"]
        }
        for chunk in chunks
    ]

    # --------------------------------------
    # Store in ChromaDB
    # --------------------------------------

    print(
        "\nStoring documents in ChromaDB..."
    )

    collection.add(
        ids=ids,
        documents=texts,
        embeddings=embeddings,
        metadatas=metadatas
    )

    print(
        "\nChromaDB vector store created successfully."
    )

    print(
        f"Total chunks stored: {len(chunks)}"
    )

    print("\n")
    print("=" * 50)
    print("RAG KNOWLEDGE BASE READY")
    print("=" * 50)
    print()


# ==========================================
# SEARCH
# ==========================================

def search_knowledge(
    query: str,
    top_k: int = 4
):

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME
    )

    # --------------------------------------
    # Create query embedding
    # --------------------------------------

    query_embedding = embedding_model.encode(
        [query]
    ).tolist()

    # --------------------------------------
    # Search ChromaDB
    # --------------------------------------

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k
    )

    documents = results.get(
        "documents",
        [[]]
    )[0]

    metadatas = results.get(
        "metadatas",
        [[]]
    )[0]

    if not documents:

        return (
            "No relevant information was found "
            "in the knowledge base."
        )

    # --------------------------------------
    # Build context
    # --------------------------------------

    output = []

    for document, metadata in zip(
        documents,
        metadatas
    ):

        source = metadata.get(
            "source",
            "unknown"
        )

        output.append(
            f"Source: {source}\n"
            f"{document}"
        )

    return "\n\n---\n\n".join(
        output
    )


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":

    ingest()