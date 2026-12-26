"""Start file for MCP clients that run a program: py -3 <this file>"""
import sys
from pathlib import Path

if __name__ == "__main__":
    # The Python of an installed copy does not look beside the file that it runs.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from thisiswarm.mcp import serve_stdio

    sys.exit(serve_stdio())
