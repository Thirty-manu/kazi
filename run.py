import os

from waitress import serve

from kazi import create_app

if __name__ == "__main__":
    host = os.environ.get("KAZI_HOST", "127.0.0.1")
    port = int(os.environ.get("KAZI_PORT", 5050))
    print(f"Kazi is running at http://{host}:{port}", flush=True)
    serve(create_app(), host=host, port=port)
