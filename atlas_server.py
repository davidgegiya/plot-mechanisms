"""Serve the local plot atlas and read the published library without modifying it."""
import argparse
import gzip
import hashlib
import json
import logging
import os
import threading
import urllib.error
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault('VECLIB_MAXIMUM_THREADS', '2')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
from atlas_data import AtlasData
from atlas_overview import overview

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'atlas'
FILES = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/index.html': ('index.html', 'text/html; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/directory.css': ('directory.css', 'text/css; charset=utf-8'),
    '/directory.js': ('directory.js', 'text/javascript; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/overview.js': ('overview.js', 'text/javascript; charset=utf-8'),
    '/graph.js': ('graph.js', 'text/javascript; charset=utf-8'),
    '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
}
PORT = 8743
SERVICE = 'plot-atlas'
logger = logging.getLogger(SERVICE)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


class AtlasServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, database):
        self.atlas = AtlasData(database)
        self.catalog_lock = threading.Lock()
        self.catalog_version = self.catalog_cache = None
        self.map_lock = threading.Lock()
        self.map_version = self.map_cache = None
        super().__init__(('127.0.0.1', port), Handler)

    def catalog_response(self):
        with self.catalog_lock:
            catalog = self.atlas.catalog()
            if self.catalog_version != catalog['version']:
                data = encode(catalog)
                self.catalog_cache = (data, gzip.compress(data, compresslevel=4, mtime=0),
                                      '"' + hashlib.sha256(data).hexdigest()[:28] + '"')
                self.catalog_version = catalog['version']
            return self.catalog_cache

    def map_response(self):
        with self.map_lock:
            seed = self.atlas.overview_seed()
            if seed['version'] != self.map_version:
                self.map_cache = encode(overview(seed))
                self.map_version = seed['version']
            return self.map_cache


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body=b'', mime='application/json; charset=utf-8', *, headers=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != 'HEAD' and body:
            self.wfile.write(body)

    def do_GET(self):
        try:
            parts = urlsplit(self.path)
            port = self.server.server_port
            host = self.headers.get('Host', '').casefold()
            if host not in {f'127.0.0.1:{port}', f'localhost:{port}'}:
                return self.respond(HTTPStatus.BAD_REQUEST, encode({'error': 'Недопустимый адрес сервера'}))
            if parts.path in FILES:
                filename, mime = FILES[parts.path]
                return self.respond(HTTPStatus.OK, (STATIC / filename).read_bytes(), mime)
            if parts.path == '/api/health':
                return self.respond(HTTPStatus.OK, encode({'service': SERVICE}))
            if parts.path == '/api/catalog':
                plain, zipped, etag = self.server.catalog_response()
                headers = {'ETag': etag, 'Vary': 'Accept-Encoding'}
                if self.headers.get('If-None-Match') == etag:
                    return self.respond(HTTPStatus.NOT_MODIFIED, headers=headers)
                if 'gzip' in self.headers.get('Accept-Encoding', ''):
                    headers['Content-Encoding'] = 'gzip'
                    return self.respond(HTTPStatus.OK, zipped, headers=headers)
                return self.respond(HTTPStatus.OK, plain, headers=headers)
            if parts.path == '/api/overview':
                return self.respond(HTTPStatus.OK, self.server.map_response())
            if parts.path == '/api/pair':
                query = parse_qs(parts.query, max_num_fields=4)
                left, right = (int(query.get(k,[''])[0]) for k in ('left','right'))
                return self.respond(HTTPStatus.OK, encode(self.server.atlas.pair(left,right)))
            if parts.path == '/api/book':
                query = parse_qs(parts.query, max_num_fields=8)
                def first(key, fallback=None):
                    return query.get(key, [fallback])[0]
                if not first('id'):
                    raise ValueError('Укажите произведение')
                result = self.server.atlas.explore(
                    first('id'), int(first('reading')) if first('reading') else None,
                    int(first('offset', 0)), int(first('limit', 12)), scope=first('scope','all'),
                )
                return self.respond(HTTPStatus.OK, encode(result))
            return self.respond(HTTPStatus.NOT_FOUND, encode({'error': 'Адрес не найден'}))
        except (ConnectionResetError, BrokenPipeError):
            return
        except KeyError:
            self.respond(HTTPStatus.NOT_FOUND, encode({'error': 'Книга или ход отсутствуют в библиотеке'}))
        except ValueError:
            self.respond(HTTPStatus.BAD_REQUEST, encode({'error': 'Некорректная книга, номер хода или страница'}))
        except Exception:
            logger.exception('Atlas request failed')
            self.respond(HTTPStatus.INTERNAL_SERVER_ERROR, encode({'error': 'Не удалось прочитать данные библиотеки'}))

    do_HEAD = do_GET

    def log_message(self, fmt, *args):
        if str(args[1]) not in ('200', '304'):
            logger.info(fmt, *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default=PORT, type=int)
    parser.add_argument('--open', action='store_true', help='Open the running atlas in the default browser')
    from reading_search import serving_database
    parser.add_argument('--db', type=Path, default=serving_database(ROOT/'data'))
    args = parser.parse_args()
    url = f'http://127.0.0.1:{args.port}/'
    if args.open:
        try:
            with urllib.request.urlopen(url + 'api/health', timeout=1) as response:
                if json.load(response).get('service') == SERVICE:
                    webbrowser.open(url)
                    return
        except (OSError, ValueError, AttributeError):
            pass
    with AtlasServer(args.port, args.db) as server:
        print(f'Переплёт · {url}', flush=True)
        if args.open:
            threading.Timer(.25, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.atlas.close()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    main()
