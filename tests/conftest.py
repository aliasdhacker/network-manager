import os
import tempfile

# app.py builds an app on import, so point it at a throwaway database first.
os.environ['DATABASE_PATH'] = os.path.join(tempfile.mkdtemp(), 'import.db')
