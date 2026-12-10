"""Local / offline launcher for OATMS.

Usage:
    python run.py            # http://127.0.0.1:5000
    python run.py --port 8080
"""

import argparse

from waitress import serve

from app import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run OATMS locally")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    application = create_app()
    print("OATMS educational simulation running at http://%s:%s" % (args.host, args.port))
    serve(application, host=args.host, port=args.port, threads=8)
