"""Simple one-command launcher for RecallOps."""

import os
import uvicorn
from dotenv import load_dotenv

# Load environment variables from .env if present
load_dotenv()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"\n  RecallOps starting on http://localhost:{port}\n")
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)
