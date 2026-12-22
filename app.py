import ipaddress
import os
import sys
from urllib.parse import urlsplit

from flask import Flask, abort, request
from flask_wtf.csrf import CSRFProtect

from config import Config, BASE_DIR
from db.database import close_db, init_db, migrate_db

csrf = CSRFProtect()


def _get_resource_path(relative):
    """Resolve paths to bundled resources (templates, static, schema).

    When frozen by PyInstaller, resources live inside sys._MEIPASS.
    When running from source, they live next to this file.
    """
    if getattr(sys, 'frozen', False):
        return os.path.join(sys._MEIPASS, relative)
    return os.path.join(os.path.dirname(__file__), relative)


def _host_is_allowed(host_header, allowed_names):
    """Block DNS rebinding: a hostile site has to use a name of its own.

    IP addresses and localhost are always accepted, other names must be listed.
    """
    try:
        name = urlsplit('//' + host_header).hostname
    except ValueError:
        return False
    if not name:
        return False
    if name == 'localhost' or name in allowed_names:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder=_get_resource_path('templates'),
        static_folder=_get_resource_path('static'),
    )
    app.config.from_object(config_class)

    allowed_names = {
        name.strip().lower()
        for name in app.config['ALLOWED_HOSTS'].split(',') if name.strip()
    }

    # Registered before CSRF so it runs first
    @app.before_request
    def check_host():
        if not _host_is_allowed(request.host, allowed_names):
            abort(400, 'Host not allowed. Add the name to ALLOWED_HOSTS.')

    csrf.init_app(app)

    # Ensure data directory exists
    os.makedirs(os.path.dirname(app.config['DATABASE_PATH']), exist_ok=True)

    # Auto-initialize DB if it doesn't exist, and run migrations
    db_path = app.config['DATABASE_PATH']
    if not os.path.exists(db_path):
        with app.app_context():
            init_db()
            print(f'Initialized database at {db_path}')
    else:
        with app.app_context():
            migrate_db()

    # Register teardown
    app.teardown_appcontext(close_db)

    # Register blueprints
    from routes.subnets import subnets_bp
    from routes.devices import devices_bp
    from routes.scanner import scanner_bp
    from routes.integration import integration_bp
    from routes.dashboard import dashboard_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(subnets_bp)
    app.register_blueprint(devices_bp)
    app.register_blueprint(scanner_bp)
    app.register_blueprint(integration_bp)

    # CLI command to reinitialize DB
    @app.cli.command('init-db')
    def init_db_command():
        init_db()
        print('Database initialized.')

    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=app.config['DEBUG_SERVER'], host=app.config['HOST'], port=app.config['PORT'])
