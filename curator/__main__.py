"""`python -m curator`: see cli.py."""

import sys

try:
    from .cli import main
except ImportError as error:
    sys.exit(f'Photo Curator is missing the library "{error.name}". '
             f'Install what it needs with: {sys.executable} -m pip install -r requirements.txt')
except KeyboardInterrupt:
    sys.exit(130)

if __name__ == '__main__':
    sys.exit(main())
