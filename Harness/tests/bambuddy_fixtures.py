from test_workflow import ready


class InMemoryDevice:
    """GET-only fake Bambuddy client for native/official dispatch guards."""

    def __init__(self):
        self.writes = []

    def get(self, path):
        if path == 'queue/':
            return []
        if path.startswith('printers/'):
            return ready()
        raise AssertionError(path)

    def close(self):
        pass
