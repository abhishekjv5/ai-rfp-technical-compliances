# Manual semantic indexing

Run these commands in PowerShell from the project root. The synthetic demo makes no database changes.

```powershell
$python = ".\AI-RFP-AGENT\Scripts\python.exe"
& $python -m backend.semantic_index --demo
& $python -m backend.semantic_index --demo --live
& $python -m backend.semantic_index --list
$job = Read-Host "Completed job UUID"
& $python -m backend.semantic_index --job $job
& $python -m backend.semantic_index --job $job --live
```

Only --live contacts Google. It explicitly opts this invocation into the two fixed Gemini routes independent of background AI settings. It uses the process GEMINI_API_KEY or asks privately. Never put credentials in the command. Document mode requires typing SEND for the identified file. Use approved public or synthetic inputs only on unpaid services. Check provider billing and quota first. The normal upload worker never runs these requests.

The first call sends all verified entries and locations to gemini-3.5-flash-lite. For PDF it also sends the original bytes. Other formats send parsed content only. The second call sends reconstructed text to gemini-embedding-2 as a batch with one 1536-dimensional vector per AI group. No local text splitting or automated retry occurs. Failed calls may still consume quota. A fresh invocation repeats the planning request if nothing was saved.

Limits are 4000 entries, 400000 bytes of source JSON, 10000000 original PDF bytes, 64 groups and 7000 UTF-8 bytes per group including context. A long paragraph or cell cannot be split by this version. Missing coverage, repeated primary IDs, unsupported content or invalid vectors stop publication. Structural validation cannot establish semantic accuracy.

Apply Alembic revision ea251b932e71 before indexing documents. Results are stored in semantic_chunks by parsing job and profile. Only current complete jobs passing quality checks qualify. Older attempts remain historical. Future retrieval must filter by current job, scope and profile. Existing portal search remains literal.
