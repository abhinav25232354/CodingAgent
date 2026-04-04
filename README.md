# Offline Ollama Assistant

`offline-ollama-assistant` is a fully offline Python project that turns your local Ollama models into a configurable personal coding assistant and general-purpose AI.

## Highlights

- Discovers installed Ollama models automatically at runtime.
- Routes each request to one model or multiple model roles based on JSON settings.
- Safely views, modifies, summarizes, and extracts content from local files.
- Extracts PDF text offline when `pypdf` is installed.
- Supports document and text editing workflows with guardrails.
- Keeps model names, prompts, routing rules, and permissions in JSON.

## Quick Start

1. Make sure Ollama is installed and your local models are already pulled.
2. Optionally install extras for PDFs and DOCX:

```bash
pip install -e .[docs]
```

3. Run the assistant:

```bash
python main.py
```

Or:

```bash
offline-assistant
```

## Directory Layout

```text
.
|-- pyproject.toml
|-- README.md
|-- settings/
|   |-- settings.json
|   `-- system_prompts.json
|-- src/
|   `-- offline_assistant/
|       |-- __init__.py
|       |-- cli.py
|       |-- config.py
|       |-- models.py
|       |-- prompting.py
|       |-- routing.py
|       |-- assistant.py
|       |-- utils.py
|       |-- ollama_client.py
|       `-- tools/
|           |-- __init__.py
|           |-- base.py
|           |-- registry.py
|           |-- files.py
|           |-- documents.py
|           `-- textops.py
`-- examples/
    |-- tasks.md
    `-- sample_session.txt
```

## Configuration

The main config file is `settings/settings.json`.

Important sections:

- `ollama`: how to reach Ollama and whether to discover models automatically.
- `model_selection`: choose `single`, `router`, or `fallback`.
- `models`: define preferred coding, reasoning, summary, vision, and general models.
- `routing_rules`: keyword-driven model selection.
- `permissions`: control where files may be read or written.
- `tool_policy`: turn tools on or off.

If you only have one local model, the project still works.
