import json
from pathlib import Path

memory_file_path = Path(__file__).parent / "memory.json"

def load_memory():
    """Load memory from the JSON file."""
    if not memory_file_path.exists():
        return []
    else:
        with open(memory_file_path, "r") as f:
            return json.load(f)


def append_to_memory(entry: dict):
    """Append a key-value pair to the memory."""
    memory = load_memory()
    memory.append(entry)
    with open(memory_file_path, "w") as f:
        json.dump(memory, f, indent=4)


def format_memory(history: list[dict])-> str:
    """Format the memory file for the LLM prompt"""
    if not history:
        return "No past experiments on record yet."
    lines = []
    for entry in history:
        lines.append(f"- {entry.get('date', 'unknown date')}: {entry.get('summary', 'no summary')}")
    return "\n".join(lines)