#!/usr/bin/env python3
"""Entry point: python3 backend/run.py [--port 8787] [--db data/ascm.db] [--reset]"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from ascm.api import serve  # noqa: E402
from ascm.service import SupplyChainService  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="ASCM — AI Supply Chain Management System backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", default=os.path.join(HERE, "data", "ascm.db"))
    parser.add_argument("--static", default=os.path.join(os.path.dirname(HERE), "frontend"))
    parser.add_argument("--reset", action="store_true", help="Re-seed the database before serving")
    args = parser.parse_args()

    service = SupplyChainService(args.db, reset=args.reset)
    httpd = serve(service, args.host, args.port, args.static)
    print(f"ASCM backend running at http://{args.host}:{args.port}")
    print(f"Frontend: http://{args.host}:{args.port}/  (static dir: {args.static})")
    print(f"Database: {args.db}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        httpd.server_close()
        service.close()


if __name__ == "__main__":
    main()
