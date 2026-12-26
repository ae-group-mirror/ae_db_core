# THIS FILE IS EXCLUSIVELY MAINTAINED by the project aedev.project_tpls v0.4.110
""" setup of ae namespace module portion db_core: database connection and data manipulation base class API. """
import pathlib
import sys
from typing import Any
import setuptools


print("SetUp " + __name__ + ": " + sys.executable + str(sys.argv) + f" {sys.path=}")

setup_kwargs: dict[str, Any] = {
    'author': 'AndiEcker',
    'author_email': 'aecker2@gmail.com',
    'classifiers': [
        'Development Status :: 4 - Beta',
        'Natural Language :: English',
        'Operating System :: OS Independent',
        'Programming Language :: Python',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.12',
        'Topic :: Software Development :: Libraries :: Python Modules',
        'Typing :: Typed',
    ],
    'description': 'ae namespace module portion db_core: database connection and data manipulation base class API',
    'extras_require': {
        'dev': [
            'ae_ae',
            'aedev_project_tpls',
            'anybadge',
            'flake8',
            'mypy',
            'pylint',
            'pytest',
            'pytest-cov',
            'types-setuptools',
            'typing',
        ],
        'docs': [],
        'tests': [
            'anybadge',
            'flake8',
            'mypy',
            'pylint',
            'pytest',
            'pytest-cov',
            'typing',
            'types-setuptools',
        ],
    },
    'install_requires': [
        'ae_app_log',
        'ae_dynamicod',
        'ae_lockname',
    ],
    'keywords': [
        'configuration',
        'development',
        'environment',
        'productivity',
    ],
    'license': 'GPL-3.0-or-later',
    'long_description': (pathlib.Path(__file__).parent / 'README.md').read_text(encoding='utf-8'),
    'long_description_content_type': 'text/markdown',
    'name': 'ae_db_core',
    'package_data': {
        '': [],
    },
    'packages': [
        'ae',
    ],
    'project_urls': {
        'Bug Tracker': 'https://gitlab.com/ae-group/ae_db_core/-/issues',
        'Documentation': 'https://ae.readthedocs.io/en/latest/_autosummary/ae.db_core.html',
        'Repository': 'https://gitlab.com/ae-group/ae_db_core',
        'Source': 'https://ae.readthedocs.io/en/latest/_modules/ae/db_core.html',
    },
    'python_requires': '>=3.12',
    'url': 'https://gitlab.com/ae-group/ae_db_core',
    'version': '0.4.18',
    'zip_safe': True,
}

if __name__ == '__main__':
    setuptools.setup(**setup_kwargs)
    ...
