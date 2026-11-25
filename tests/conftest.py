"""Keep test training runs separate from the user's live experiment files."""
import os
import tempfile

_checkpoint_directory = tempfile.TemporaryDirectory(prefix='blockmed-tests-')
os.environ.setdefault('BLOCKMED_CHECKPOINT_DIR', _checkpoint_directory.name)

os.environ.setdefault('BLOCKMED_DB_PATH', os.path.join(_checkpoint_directory.name, 'blockmed.sqlite3'))
os.environ.setdefault('BLOCKMED_AUTH_DB_PATH', os.path.join(_checkpoint_directory.name, 'auth.sqlite3'))
# Unit suites exercise domain behavior without accounts. Dedicated auth tests
# explicitly install required-mode middleware and isolated temporary databases.
os.environ.setdefault('BLOCKMED_AUTH_MODE', 'disabled')
