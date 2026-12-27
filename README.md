# DexCode

DexCode is a local coding assistant powered by Ollama. Its Python package and
installers keep the agent separate from the project workspace where you run it.

## What It Can Do

- Find all your Ollama models automatically.
- Use different models for different tasks through simple settings files.
- Read, summarize, and edit files safely on your computer.
- Pull text from PDF and DOCX files (if you install extra packages).
- Save all your settings in easy-to-edit config files.

## Prerequisites

Before you start, make sure you have:

- Python `3.10` or newer
- [Ollama](https://ollama.com/) installed and running locally
- At least one Ollama model pulled on your machine

Example - Get a model:

```bash
ollama pull llama3.2:1b
```

Check that Ollama is running:

```bash
ollama list
```

## Setup

Follow these steps to set up the project on your machine.

### 1. Clone the project

```bash
git clone https://github.com/abhinav25232354/CodingAgent.git
cd CodingAgent
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install the project

Basic install:

```bash
pip install -e .
```

Install with document support for PDF and DOCX:

```bash
pip install -e .[docs]
```

### 4. Check that your model is downloaded

If you don't have a model yet, get one now:

```bash
ollama pull llama3.2:1b
```

Then verify:

```bash
ollama list
```

### 5. Check your settings

Open `settings/settings.json` and look at these:

- `ollama.base_url`: usually stays as `http://127.0.0.1:11434`
- `model_selection.active_model`: use a model you already have
- `permissions.read_roots`: paths inside the active workspace the assistant can read
- `permissions.write_roots`: paths inside the active workspace the assistant can edit

Default example:

```json
"model_selection": {
  "mode": "fixed",
  "active_model": "llama3.2:1b",
  "allow_multi_model_fallback": false,
  "default_role": "general"
}
```

## Run The Assistant

You can start the assistant in either of these ways:

```bash
python main.py
```

or:

```bash
dexcode
```

## Windows 10/11 installer

From a DexCode release bundle or repository checkout, double-click
`installers/windows/install.bat`. It installs for the current user, adds a
user-level PATH entry, and does not require administrator privileges. Existing
user settings are retained on reinstall.

If `dist/dexcode.exe` is included, the installer uses that standalone build and
does not require Python. Otherwise, it detects Python 3.10+ and installs
DexCode and its dependencies into a private virtual environment. If neither is
available, install Python 3.10+ or use a release bundle containing the
standalone executable.

Open a new terminal after installation, change to a project directory, and run
`dexcode`. To remove DexCode, double-click `installers/windows/uninstall.bat`;
the installer removes its PATH entry and app files, then asks whether to delete
the separately stored settings in `%APPDATA%\DexCode`.

## Ubuntu, Debian, and WSL installer

From a repository checkout or release bundle, run:

```bash
./installers/linux/install.sh
```

The installer uses `dist/dexcode` when a standalone build is included.
Otherwise it creates a private Python virtual environment and installs
dependencies there, without changing system Python packages. Python 3.10+ and
the `venv` module are required for this fallback. If needed, install them with:

```bash
sudo apt update
sudo apt install -y python3 python3-venv
```

The installer adds `~/.local/bin` to `~/.profile` once. Open a new terminal,
then run `dexcode` from any project directory. To uninstall:

```bash
./installers/linux/uninstall.sh
```

The uninstaller removes DexCode's app files, launcher, and its own PATH block.
It asks before deleting settings under `${XDG_CONFIG_HOME:-~/.config}/dexcode`.
DexCode keeps conversation history only in memory, so there is no history file.

## Building standalone executables

Build the Windows executable on Windows using PowerShell and Python 3.10+:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

Build the Linux executable on Linux or WSL using Python 3.10+:

```bash
bash scripts/build_linux.sh
```

Both scripts produce a one-file executable under `dist/`; include the
platform-matched executable with the corresponding installer in a release
bundle. Builds are platform-specific: Windows executables must be built on
Windows, and Linux executables on Linux. PyInstaller bundles Python and the
Python dependencies, but Ollama and an Ollama model remain separate
prerequisites.

After installation, `dexcode --check` reports whether Ollama is reachable and
the configured model is installed. DexCode never downloads a model
automatically. Install Ollama separately, start it, and use `ollama pull
<model-name>` to download the model named in the installed settings.

### Install a global CLI on Ubuntu/WSL

`pipx` installs Dexcode's dependencies into its own Python virtual environment
and exposes the `dexcode` command on your `PATH`; you do not need to activate
that environment. The editable install keeps the agent source in this checkout.
Install `pipx` and make its command directory available:

```bash
sudo apt update
sudo apt install -y python3-full pipx
pipx ensurepath
```

Restart your terminal after `pipx ensurepath`, then install Dexcode from its
repository checkout:

```bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/abhinav25232354/CodingAgent.git
cd CodingAgent
pipx install --editable '.[docs]'
```

The `[docs]` extra enables PDF and DOCX extraction. Use
`pipx install --editable .` instead if you do not need those document tools.

Run it from any project directory. The current directory becomes the workspace;
the agent's source, settings, and prompts remain in its installation checkout:

```bash
cd ~/projects/my-website
dexcode
```

Dexcode displays the active workspace at startup. Its local file and document
tools resolve relative paths from that directory and reject paths outside it.
To uninstall the CLI while leaving the source checkout and your projects intact:

```bash
pipx uninstall dexcode
```

## Make Your Own Coding Helper

If you want to use this tool as your personal coding assistant, follow these steps:

### 1. Make a workspace folder

Create a folder where you keep your coding projects.

Example:

```text
DevWorkspace/
|-- CodingAgent/
|-- my-project-1/
|-- my-project-2/
```

### 2. Choose what the assistant can see and edit

In `settings/settings.json`, update:

- `read_roots` - folders the assistant can read
- `write_roots` - folders the assistant can edit

Use `"."` for both to allow access throughout the active workspace. These
settings cannot grant access outside that workspace.

To work on another project, start `dexcode` from that project's directory.

### 3. Pick a model

Good choices to start:

- For basic tasks: `llama3.2:1b`
- For better coding: use a larger model if you have one

Set it in:

```text
settings/settings.json -> model_selection.active_model
```

### 4. Change prompts and behavior

You can edit:

- `settings/system_prompts.json` to change how the assistant talks
- `settings/settings.json` to change what it can do

Use this to:

- Explain code
- Improve code
- Edit files
- Summarize documents
- Get help offline

### 5. Start the assistant

Turn on your virtual environment, start Ollama, and run the assistant.

## First-Time Setup Checklist

Follow this if you're new to the project:

1. Install Python `3.10+`
2. Install Ollama
3. Pull at least one model with `ollama pull <model-name>`
4. Create and activate a virtual environment
5. Run `pip install -e .`
6. Optionally run `pip install -e .[docs]`
7. Update `settings/settings.json`
8. Run `python main.py`

## Project Structure

```text
.
|-- pyproject.toml
|-- README.md
|-- LICENSE
|-- main.py
|-- installers/
|   |-- windows/
|   |   |-- install.bat
|   |   |-- path.ps1
|   |   `-- uninstall.bat
|   `-- linux/
|       |-- install.sh
|       `-- uninstall.sh
|-- scripts/
|   |-- build_linux.sh
|   `-- build_windows.ps1
|-- settings/
|   |-- settings.json
|   `-- system_prompts.json
|-- src/
|   `-- offline_assistant/
|       |-- assistant.py
|       |-- cli.py
|       |-- config.py
|       |-- models.py
|       |-- ollama_client.py
|       |-- prompting.py
|       |-- routing.py
|       |-- utils.py
|       |-- resources/
|       |   |-- settings.json
|       |   `-- system_prompts.json
|       `-- tools/
|           |-- __init__.py
|           |-- base.py
|           |-- documents.py
|           |-- files.py
|           |-- registry.py
|           |-- textops.py
|           `-- web.py
|-- tests/
|   |-- __init__.py
|   |-- test_ollama_client.py
|   `-- test_workspace.py
`-- examples/
    |-- sample_session.txt
    `-- tasks.md
```

## Important Settings Files

### `settings/settings.json`

Sets:

- How to connect to Ollama
- Which model to use
- Which folders to read and edit
- What tools are on or off
- How the model works

### `settings/system_prompts.json`

Sets how the assistant acts and what it says.

## Quick Notes

- Works great with just one model.
- To read PDFs and Word files, run `pip install -e .[docs]`.
- Everything runs on your computer - no internet needed.
