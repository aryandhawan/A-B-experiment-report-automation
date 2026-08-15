"""
Run this once from your project root to scaffold the A/B Test Report project.
Usage: python setup_structure.py
"""

import os

STARTER_CONTENT = {
    ".gitignore": (
        "venv/\n"
        "__pycache__/\n"
        "*.pyc\n"
        ".env\n"
        "*.log\n"
    ),
    ".env": (
        "# API keys go here — never commit this file\n"
        "GEMINI_API_KEY=\n"
        "CONVERT_API_KEY=\n"
        "GROWTHBOOK_API_KEY=\n"
        "MAKE_WEBHOOK_URL=\n"
    ),
    "config.yaml": (
        "llm:\n"
        "  model_name: \"gemini-2.5-flash\"\n"
        "  temperature: 0.2\n\n"
        "cookbook:\n"
        "  path: \"cookbook.pdf\"\n"
    ),
    "README.md": "# A/B Test Report Agent\n\nFetches experiment data from Convert.com or "
                 "GrowthBook, generates client-grounded insights using a cookbook loaded "
                 "as full context, produces charts, and hands off to Make.com for a "
                 "templated Slides report.\n",
    "requirements.txt": (
        "fastapi\n"
        "uvicorn\n"
        "langchain\n"
        "langchain-google-genai\n"
        "pydantic\n"
        "python-dotenv\n"
        "pyyaml\n"
        "requests\n"
        "pymupdf\n"
        "matplotlib\n"
        "google-cloud-storage\n"
    ),
}

FILES = [
    "main.py",              # FastAPI app — /generate-report and /chat endpoints
    "convert_client.py",     # fetches + normalizes Convert.com experiment data
    "growthbook_client.py",  # fetches + normalizes GrowthBook experiment data
    "cookbook.py",           # loads the client's cookbook PDF as plain text, once
    "insight_gen.py",        # the one real LLM judgment step — cookbook-grounded insights
    "chart_gen.py",          # deterministic chart generation from normalized stats
    "publisher.py",          # webhook handoff to Make.com (Slides template fill)
    "chat_service.py",       # chat over a generated report, with persisted session memory
    "config.yaml",
    ".env",
    ".gitignore",
    "requirements.txt",
    "README.md",
]


def create_file(path: str):
    if os.path.exists(path):
        print(f"  skip (exists): {path}")
        return
    content = STARTER_CONTENT.get(path, "")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"  created: {path}")


def main():
    print("Scaffolding A/B Test Report Agent...\n")
    for fname in FILES:
        create_file(fname)
    print("\nDone.")


if __name__ == "__main__":
    main()