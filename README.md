# Rajasthan Law Master Search

This package is a starter master-search index built from the uploaded markdown law files.

## Files
- `rajasthan_law_master_index.sqlite` — SQLite FTS5 full-text index.
- `app.py` — Streamlit search and cited-answer app.
- `legal_search_core.py` — shared search, filter, citation, and reference-answer logic.
- `law_master_search.py` — command-line search over the index.
- `build_master_tables.py` — derives starter master tables from the chunk index.
- `law_master_chunks.csv` — section/chunk level table for review or import into Sheets/Airtable.
- `law_master_chunks.jsonl` — import format for vector databases and LLM pipelines.
- `authority_power_candidates.csv` — chunks likely containing powers, duties, authorities, jurisdiction, or delegation.
- `procedure_candidates.csv` — chunks likely containing procedures, applications, permissions, notices, registration, appeals, etc.
- `rag_answer_prompt.txt` — system prompt for a cited legal-answer assistant.

## Basic use
```bash
cd rajasthan_law_master_search
python law_master_search.py "who can approve building permission" --top 8
python law_master_search.py who can approve building permission --top 8
python law_master_search.py "promoter take advance without agreement for sale" --top 8
python law_master_search.py "Collector powers land acquisition compensation market value" --top 8
python law_master_search.py "occupancy certificate process" --classification procedure/process --answer
python law_master_search.py "promoter take advance without agreement for sale" --top 8 --ai-answer
```

The search CLI validates that the bundled SQLite index exists and has the expected FTS tables before running.
It prints a clear error instead of creating an empty database or showing a Python traceback.

## Search app
```bash
python -m streamlit run app.py
```

The app supports exact search over the SQLite FTS index, filters by Act, classification, and section/rule/article,
and renders the fixed legal-answer blocks: direct answer, legal basis, authority, procedure, documents,
appeal/forum, penalty/risk, and confidence. The answer is intentionally retrieval-bound: missing blocks are
shown as missing instead of being invented.

## Friendly OpenAI answers
The deterministic cited-answer blocks can be hard to read. For a more digestible answer, set an OpenAI API key
and turn on `Friendly OpenAI answer` in the app:
```bash
export OPENAI_API_KEY="your_api_key_here"
export OPENAI_MODEL="gpt-5.4-mini"  # optional
python -m streamlit run app.py
```

This uses OpenAI's Responses API only after retrieval. The prompt sends the top retrieved chunks and requires
bracket citations like `[1]`, missing-detail disclosure, and no legal facts beyond the retrieved text.

## Deploy on Streamlit Community Cloud
1. Push this repository to GitHub.
2. Open Streamlit Community Cloud and create a new app from the repo.
3. Use `app.py` as the main file.
4. Add secrets in the Streamlit app settings:
```toml
OPENAI_API_KEY = "your_api_key_here"
OPENAI_MODEL = "gpt-5.4-mini"
```
5. Deploy.

The bundled SQLite index is committed with the app, so no external database is required for the first deployment.

## Master tables
Build the starter structured legal tables inside the SQLite database:
```bash
python build_master_tables.py
```

This creates `laws`, `sections`, `definitions`, `authorities`, `procedures`, `appeals`, `penalties`,
`checklists`, and `conflicts`. Rows derived from OCR/uploaded chunks should be treated as candidates until
reviewed against official sources and current amendments.

## Verify locally
```bash
python -m unittest
```

## Recommended production setup
Use two search layers:
1. Exact legal search: SQLite FTS/BM25 or Elasticsearch/OpenSearch.
2. Semantic search: embeddings over `law_master_chunks.jsonl` in Qdrant/Pinecone/Weaviate/Chroma.

Then pass the top 8-15 retrieved chunks into an LLM with `rag_answer_prompt.txt` and require citations.

## Important legal-data warning
These uploaded markdown files may contain OCR errors and may not be the latest official versions. For production or legal use, keep a source metadata table with official Gazette/department URL, amendment date, jurisdiction, and whether the text is verified.
