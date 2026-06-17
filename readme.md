# VK Parser & Multimodal Embedding Pipeline

A high-performance, production-ready Python toolset for scraping data from VКонтакте (VK), storing it in a PostgreSQL database (or local CSV), generating multimodal embeddings (text, image, video), and analyzing clusters using state-of-the-art ML models.

---

## 📌 Project Overview

This repository bridges the gap between raw social media scraping and advanced multimodal NLP/Computer Vision analysis. It consists of a robust CLI parser, auxiliary utility scripts, and two core Jupyter Notebooks designed for execution in Google Colab (with GPU support) or local environments.

### 1. Data Collection & Management (CLI Parser)
*   **Token Rotation & Resiliency**: Automatically rotates API tokens, handles VK API limits (`Flood Control`, limit errors), and persists state to resume interrupted jobs.
*   **Structured Storage**: Works natively with PostgreSQL schemas (supporting production and isolated testing schemas) or falls back to local CSV files.
*   **Wide Scrape Targets**: Collects community metadata, group members, group posts, user wall posts, and enriches detailed user profiles.
*   **Maintenance & Search Tools**: Automatic verification and discovery of relevant groups using Gemini LLM verification, database vacuuming, and duplicate checkers.

### 2. Embedded Utility Scripts
*   [extract_video_duration.py](file:///c:/data/vk_posts/extract_video_duration.py): Parses video durations from the VK attachments JSON array and saves them to the database/CSV. Essential for stratified sampling.
*   [analize_cost.py](file:///c:/data/vk_posts/analize_cost.py): Simulates a multimodal API request to `gemini-embedding-2` using text, image, and video, calculating token counts and estimated API pricing.
*   [test_transaction.py](file:///c:/data/vk_posts/test_transaction.py): Verifies multimodal embedding generation and implements a Proxy Token Counter pattern using `gemini-3.5-flash` to bypass embedding model limitations.

---

## 📓 Jupyter Notebooks (Core Analysis)

The project includes two primary notebooks located in the root directory. They are pre-configured to read from either Google Colab userdata/secrets or local environment variables.

### 1. Multimodal Embeddings Generation
📄 **File:** [Qwen3_VL_Embedding_Colab_Process_(1).ipynb](file:///c:/data/vk_posts/Qwen3_VL_Embedding_Colab_Process_%281%29.ipynb)

This notebook samples the parsed VK posts and runs sequential multimodal inference to generate embeddings without running out of GPU memory (VRAM OOM).

*   **Stratified Sampling**: Selects a balanced sample of posts based on content type (`video`, `image`, `text`) and duration/length quantiles.
*   **Sequential VRAM Optimization**: Instead of running models concurrently, it loads, infers, and fully unloads models from GPU memory one after another. Memory is aggressively cleaned using `gc.collect()` and `torch.cuda.empty_cache()` after processing each chunk.
*   **CPU Video Preprocessing**: Automatically downloads video attachments and resizes/compresses them on the CPU to a maximum dimension of `768px` using OpenCV and `decord`. This prevents Colab session crashes during heavy inference.
*   **Three Embedding Backends**:
    1.  **Qwen3-VL-Embedding-2B** (Local GPU, 1536-dimensional) — for multimodal posts.
    2.  **Jina v5 Omni-Small** (Local GPU, 768-dimensional) — for text and image combinations.
    3.  **Gemini API** (`gemini-embedding-2` via HTTP, 768-dimensional) — cloud-based multimodal embeddings.

### 2. Clustering Analysis & Semantic Interpretation
📄 **File:** [Clustering_Analysis.ipynb](file:///c:/data/vk_posts/Clustering_Analysis.ipynb)

This notebook evaluates the quality of generated embedding spaces and performs semantic clustering with advanced interpretation.

*   **Vector Space Structure Evaluation**: Conducts pre-clustering assessments of Jina, Gemini, and Qwen vectors using PCA Explained Variance, pairwise cosine similarity distributions, and the **Hopkins Statistic** (Clustering Tendency).
*   **Hyperparameter Tuning**: Grid-searches the best hyperparameters (maximizing Silhouette Score) across four clustering algorithms:
    *   **DBSCAN**
    *   **HDBSCAN**
    *   **Bayesian Gaussian Mixture Model (BGMM)**
    *   **Spectral Clustering**
*   **Interpretation Pipeline**:
    *   *SHAP Attribution*: Employs TF-IDF features and a Logistic Regression classifier trained on cluster targets to isolate key word markers for each cluster.
    *   *LLM-Assisted Annotation*: Automatically sends top-SHAP words and representative post texts to Gemini (via OpenRouter or direct API) to generate semantic titles and 2-3 sentence summaries.
    *   *Contrastive Boundary Analysis*: Computes cluster centroids and queries the LLM to explain the differences between boundary-sharing clusters.
    *   *Interactive Plotly Visualization*: Generates 2D/3D UMAP plots colored by cluster, content type, or length quantiles.

---

## 🚀 Getting Started

### 1. Requirements & Dependencies
*   Python 3.10 or higher.
*   System dependencies: **FFmpeg** (required by `yt-dlp` and `decord` for downloading and reading video streams).

Install python requirements:
```bash
pip install -r requirements.txt
```

### 2. Configuration Setup
1.  Copy the environment variables template:
    ```bash
    cp config/.env.example config/.env
    ```
2.  Open `config/.env` and populate:
    *   `VK_TOKENS`: Comma-separated list of VK API access tokens.
    *   `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `DB_SCHEMA`: PostgreSQL credentials.
    *   `GEMINI_API_KEY`: API key for Google Gemini.
    *   `OPENROUTER_KEY`: Optional key to access OpenRouter models (e.g., `owl-alpha`) for cluster annotations.
3.  Non-secret parameters (timeouts, parsing limits, batch sizes) are defined in [settings.json](file:///c:/data/vk_posts/config/settings.json).

---

## 💻 CLI Command Reference

Execute all commands through the central entry point: `python main.py <command> [options]`.

### Workflow Step-by-Step

| Step | Command | Description |
|---|---|---|
| **1. Init** | `python main.py init-db` | Creates database tables and constraints in the active schema. |
| **2. Target** | `python main.py init-groups --ids 123,456` | Adds VK group IDs to the database for parsing. |
| **3. Discover** | `python main.py search-groups --keywords "news,tech" --limit 500` | Searches for groups and filters them using Gemini verification. |
| **4. Collect** | `python main.py collect-groups` | Scrapes detailed metadata (name, description, members count) of target groups. |
| **5. Members** | `python main.py collect-members` | Scrapes member user IDs from communities. |
| **6. Profiles** | `python main.py enrich-profiles` | Scrapes detailed user profiles for collected member IDs. |
| **7. Posts** | `python main.py collect-posts --days 180` | Scrapes posts from community walls for the last 180 days. |
| **8. User Walls**| `python main.py collect-user-posts --days 30` | Scrapes posts from individual user walls. |
| **9. Metadata** | `python extract_video_duration.py` | Extracts video durations from post attachments. Run this before embedding generation! |

### Utility Commands

*   `python main.py stats [--tables]` — Prints database statistics, row counts, and table sizes on disk.
*   `python main.py check-duplicates` — Checks for duplicate group IDs, duplicate `screen_name`s, or identical group names.
*   `python main.py filter-users --table target_table --hours 48` — Filters highly-active users with complete profiles.
*   `python main.py check-groups [--delete]` — Checks for closed, deleted, or restricted communities (and optionally deletes them).
*   `python main.py cleanup-posts --months 6` — Deletes posts and associated comments older than 6 months.
*   `python main.py vacuum` — Runs `VACUUM ANALYZE` to optimize space and database performance.
*   `python main.py reset-state <parser_name>` — Clears saved pagination state for a specific parser (or `all`).

---

## 🧪 Isolated Testing Environment

The parser supports an isolated testing sandbox using a separate database schema (`test_clustering_article`).

```bash
# 1. Switch active environment to test
python tests/switch_to_test.py test

# 2. Initialize the test schema
python main.py init-db

# 3. Run full end-to-end integration test (uses tiny batch limits & 2 test groups)
python main.py test

# 4. Clean up test data
python tests/clean_test_data.py

# 5. Switch back to production environment
python tests/switch_to_test.py production
```

> [!WARNING]
> The test schema is completely isolated. Running `switch_to_test.py test` updates `config/settings.json`'s schema parameter. Never run production parsing while the test schema is active.
