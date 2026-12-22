"""
NetManager — Portable launcher.

This is the entry point used by the packaged .exe.
It starts the Waitress production server and opens the browser.
"""
import webbrowser
import threading

from app import create_app


def open_browser(host, port):
    """Open the user's default browser after a short delay."""
    import time
    time.sleep(1.5)
    # When bound to 0.0.0.0, open localhost in the browser
    browse_host = '127.0.0.1' if host == '0.0.0.0' else host
    webbrowser.open(f'http://{browse_host}:{port}')


def main():
    app = create_app()
    host = app.config['HOST']
    port = app.config['PORT']

    display_host = '127.0.0.1' if host == '0.0.0.0' else host
    print('=' * 55)
    print('  NetManager — Local Network Management Tool')
    print(f'  Serving on  http://{display_host}:{port}')
    if host == '0.0.0.0':
        print('  (listening on all interfaces)')
    print('  Press Ctrl+C to stop')
    print('=' * 55)

    # Open browser automatically
    threading.Thread(target=open_browser, args=(host, port), daemon=True).start()

    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=4)
    except ImportError:
        print('WARNING: waitress not found, falling back to Flask dev server')
        app.run(host=host, port=port, debug=False)


if __name__ == '__main__':
    main()
