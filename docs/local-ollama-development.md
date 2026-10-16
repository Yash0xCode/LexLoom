# Local Ollama development

LexLoom reads provider settings when the backend process starts. PowerShell
environment variables override values in `backend/.env`; these commands leave
that ignored file unchanged.

First make sure the Ollama service is running and the selected models are
installed. Pull either model only if it is missing:

```powershell
ollama pull qwen2.5:3b
ollama pull qwen3:1.7b
```

Start the backend in one PowerShell window:

```powershell
Set-Location 'G:\Lexloom\LexLoom\backend'
$env:LLM_PROVIDER = 'ollama'
$env:OLLAMA_BASE_URL = 'http://localhost:11434'
$env:OLLAMA_PRIMARY_MODEL = 'qwen2.5:3b'
$env:PRIMARY_LLM_MODEL = $env:OLLAMA_PRIMARY_MODEL
$env:OLLAMA_FALLBACK_MODEL = 'qwen3:1.7b'
$env:FALLBACK_LLM_MODEL = $env:OLLAMA_FALLBACK_MODEL
$env:OLLAMA_TIMEOUT_SECONDS = '180'
# Optional: warm BGE embeddings and the configured Ollama model after startup.
# The API becomes ready immediately; warm-up runs in the background.
$env:RAG_STARTUP_WARMUP = 'true'
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Start the frontend in a second PowerShell window:

```powershell
Set-Location 'G:\Lexloom\LexLoom\frontend'
$env:NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1'
npm run dev
```

If a model is unavailable, LexLoom reports the model name and an `ollama pull`
command. The configured fallback is still tried when the primary model is
missing. Legal RAG answer generation uses LexLoom's dedicated Ollama client;
the shared `LLM_PROVIDER` setting controls calls made through `LLMClient`,
including structured classification and query-rewrite operations.

The embedding model, BM25 index, Qdrant store, and optional cross-encoder are
cached as process singletons after first use. Ollama itself keeps the model
loaded for its configured keep-alive period. A first inference can therefore
take substantially longer than later inferences on CPU. Startup warm-up is
disabled by default; enable it with `RAG_STARTUP_WARMUP=true` to move local
model-loading work into a non-blocking background task.
