
import os

# Offline model execution
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import re
import hashlib
from pathlib import Path

import pymupdf

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma


# ==================================================
# CONFIGURATION
# ==================================================

RAG_DIR = Path(__file__).resolve().parent

DOCS_DIR = RAG_DIR / "documents"
VECTOR_DIR = RAG_DIR / "vectorstore"

COLLECTION_NAME = "disaster_guidelines_advanced"

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

BATCH_SIZE = 64

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

DOCS_DIR.mkdir(parents=True, exist_ok=True)
VECTOR_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# INITIALIZE EMBEDDINGS
# ==================================================

embeddings = HuggingFaceEmbeddings(
    model_name=EMBEDDING_MODEL,
    model_kwargs={
        "device": os.getenv("EMBED_DEVICE", "cpu")
    },
    encode_kwargs={
        "normalize_embeddings": True,
        "batch_size": 32
    },
    show_progress=False
)


# ==================================================
# INITIALIZE VECTOR DATABASE
# ==================================================

vector_store = Chroma(
    collection_name=COLLECTION_NAME,
    embedding_function=embeddings,
    persist_directory=str(VECTOR_DIR)
)


# ==================================================
# TEXT SPLITTER
# ==================================================

splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    add_start_index=True,
    separators=[
        "\n\n",
        "\n",
        ". ",
        " ",
        ""
    ]
)


# ==================================================
# FILE HASH
# ==================================================

def calculate_file_hash(file_path):

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:

        for block in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):
            sha256.update(block)

    return sha256.hexdigest()


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    if not text:
        return ""

    text = text.replace("\x00", "")

    text = re.sub(
        r"[ \t]+",
        " ",
        text
    )

    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text
    )

    return text.strip()


# ==================================================
# PDF EXTRACTION
# ==================================================

def extract_pdf_documents(pdf_path, file_hash):

    documents = []
    empty_pages = []

    with pymupdf.open(str(pdf_path)) as pdf:

        for page_number, page in enumerate(pdf, start=1):

            text = clean_text(
                page.get_text("text", sort=True)
            )

            if len(text) < 20:

                empty_pages.append(page_number)
                continue

            documents.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": pdf_path.name,
                        "page": page_number,
                        "file_hash": file_hash,
                        "source_type": "pdf"
                    }
                )
            )

    return documents, empty_pages


# ==================================================
# CREATE CHUNKS AND STABLE IDS
# ==================================================

def create_chunks(pdf_path):

    file_hash = calculate_file_hash(pdf_path)

    page_documents, empty_pages = extract_pdf_documents(
        pdf_path,
        file_hash
    )

    if not page_documents:

        print(
            f"No extractable text found: {pdf_path.name}"
        )

        if empty_pages:
            print(
                "Possible scanned PDF. OCR may be required."
            )

        return [], [], file_hash

    chunks = splitter.split_documents(page_documents)

    ids = []

    for chunk in chunks:

        page = chunk.metadata["page"]

        start = chunk.metadata.get(
            "start_index",
            0
        )

        identity = (
            f"{pdf_path.name}|"
            f"{file_hash}|"
            f"{page}|"
            f"{start}|"
            f"{chunk.page_content}"
        )

        chunk_id = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()

        chunk.metadata["chunk_id"] = chunk_id

        chunk.metadata["chunk_start"] = int(start)

        ids.append(chunk_id)

    return chunks, ids, file_hash


# ==================================================
# INGEST PDF WITH INCREMENTAL UPDATES
# ==================================================

def ingest_pdf(pdf_path):

    print(f"\nProcessing: {pdf_path.name}")

    chunks, ids, file_hash = create_chunks(pdf_path)

    if not chunks:
        return

    # Add only chunks that are not already indexed.
    for start in range(0, len(chunks), BATCH_SIZE):

        batch_docs = chunks[start:start + BATCH_SIZE]

        batch_ids = ids[start:start + BATCH_SIZE]

        existing = vector_store.get(
            ids=batch_ids,
            include=["metadatas"]
        )

        existing_ids = set(existing["ids"])

        new_items = [
            (doc, chunk_id)
            for doc, chunk_id in zip(batch_docs, batch_ids)
            if chunk_id not in existing_ids
        ]

        if new_items:

            new_docs, new_ids = zip(*new_items)

            vector_store.add_documents(
                documents=list(new_docs),
                ids=list(new_ids)
            )

    # Remove outdated chunks only after new indexing succeeds.
    old_records = vector_store.get(
        where={
            "source": pdf_path.name
        },
        include=["metadatas"]
    )

    stale_ids = [
        chunk_id
        for chunk_id, metadata in zip(
            old_records["ids"],
            old_records["metadatas"]
        )
        if metadata.get("file_hash") != file_hash
    ]

    if stale_ids:

        vector_store.delete(
            ids=stale_ids
        )

    print(
        f"Pages processed: "
        f"{len(set(d.metadata['page'] for d in chunks))}"
    )

    print(f"Chunks created: {len(chunks)}")

    print(f"Old chunks replaced: {len(stale_ids)}")


# ==================================================
# INGEST ALL PDFS
# ==================================================

def ingest_all():

    pdf_files = sorted(
        DOCS_DIR.glob("*.pdf")
    )

    if not pdf_files:

        print("No PDF documents found.")
        return

    print(
        f"Found {len(pdf_files)} PDF files."
    )

    for pdf_path in pdf_files:

        try:

            ingest_pdf(pdf_path)

        except Exception as error:

            print(
                f"Failed to process {pdf_path.name}: {error}"
            )

    print("\nPDF ingestion completed.")


# ==================================================
# MAIN
# ==================================================

if __name__ == "__main__":

    ingest_all()
