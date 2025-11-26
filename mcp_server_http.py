
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from mcp_server import mcp

if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000)
