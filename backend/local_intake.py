"""Compatibility entry point for the configured API. Never override MongoDB settings."""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, proxy_headers=False)
