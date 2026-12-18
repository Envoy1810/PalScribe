def main() -> None:
    """`uv run palscribe` starts the local API on http://127.0.0.1:8000."""
    import uvicorn

    uvicorn.run("palscribe.api.app:app", host="127.0.0.1", port=8000)
