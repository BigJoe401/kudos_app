"""
Test settings — uses SQLite in-memory so tests run without a PostgreSQL server.
Inherits everything from the main settings and overrides only the database.
"""
from kudos_project.settings import *  # noqa: F401, F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# Silence migration warnings in tests
MIGRATION_MODULES = {}
