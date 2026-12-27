import os

# Tests never call real services, even when a local .env exists.
for name in ("GEMINI_API_KEY_1", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "TMS_API_KEY"):
    os.environ[name] = ""
os.environ["POLL_SECONDS"] = "0"
