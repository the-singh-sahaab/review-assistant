# Roadmap

1. **Run the hosted edition for real.** Verify Supabase sign-in, storage rules, pgvector queries and quotas, then build and run the Docker image.
2. **Edit flowcharts.** Change direction, rename steps and fix connections before exporting.
3. **Measure answer quality.** A small set of questions with known source pages, so retrieval changes can be compared by accuracy as well as speed.
4. **Faster single-paper search in very large libraries.** Chroma's filtered search grows with the whole library (104 ms at 22,500 passages).
5. **Optional OCR** for scanned papers and text inside bitmap figures.
6. **Shared state** for more than one server process: quotas, provisioning locks and browser-model connections.
